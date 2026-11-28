"""File bridge for the separate SDK client; never talks to the Valve GC."""
import logging
import re
import threading
import time
import tempfile
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from .cli import read_status, ready, event_path
from .keyvalues import parse, dumps
from .lifecycle import stop_server
from .matchmaking import choose_map
from .session import PERFORMANCE, launch, plan, maps, clear_lock
from .setup_runtime import prepare_server, SetupCancelled
from .storage import Save

REQUEST_ID = re.compile(r'[a-f0-9]{16,32}\Z')


def read_request(folder, bridge):
    path = Path(folder)/'request.cfg'
    try:
        if path.stat().st_size > 65536:
            raise ValueError('Queue request is too large')
        data = parse(path.read_text(encoding='utf-8'))['OfflineCasualRequest']
    except FileNotFoundError:
        return None
    if data.get('bridge') != bridge:
        return None  # Requests from a previous client run must never launch a match.
    if not REQUEST_ID.fullmatch(data.get('id', '')) or data.get('action') not in ('queue', 'cancel'):
        raise ValueError('Invalid local queue request')
    selected = data.get('maps', {})
    if not isinstance(selected, dict) or len(selected) > 1024 or any(v != '1' for v in selected.values()):
        raise ValueError('Invalid map selection')
    return data


def read_endpoint_port(server, session):
    """Only accept the actual bound port published by this server session."""
    path = Path(server)/'tf/addons/sourcemod/data/offline_casual/endpoint.cfg'
    try:
        if path.stat().st_size > 4096:
            return None
        data = parse(path.read_text(encoding='utf-8'))['OfflineCasualEndpoint']
        if not isinstance(data, dict) or data.get('session') != session:
            return None
        port = data.get('port', '')
        if not re.fullmatch(r'[0-9]{1,5}', port) or not 1 <= int(port) <= 65535:
            return None
        return int(port)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write_response(folder, bridge, request_id, state, message, port=None):
    folder = Path(folder)
    response = {
        'bridge': bridge, 'id': request_id, 'state': state,
        'message': ' '.join(str(message).split())[:600], 'heartbeat': time.time_ns(),
    }
    if state == 'ready':
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Ready response requires a validated local server port')
        response['port'] = port
    payload = dumps({'OfflineCasualResponse': response})
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=folder, prefix='.response-', delete=False) as stream:
        temp = Path(stream.name)
        stream.write(payload)
    temp.replace(folder/'response.cfg')


def match_servers(server):
    server = Path(server)
    return server, server.with_name(server.name + '-next')


def casual_population(options):
    performance = options.get('performance', 'high')
    if (performance, options.get('minimum'), options.get('maximum')) == ('balanced', 6, 18):
        # Older launchers saved these defaults even when the player did not
        # choose an explicit lobby size.
        options = {key: value for key, value in options.items()
                   if key not in ('performance', 'minimum', 'maximum')}
        performance = 'high'
    cap, _ = PERFORMANCE[performance]
    maximum = options.get('maximum', cap - 1)
    minimum = options.get('minimum', min(maximum, cap - 2))
    return performance, minimum, maximum


@dataclass(eq=False)
class LocalMatch:
    request: dict
    server: Path
    cancel: threading.Event = field(default_factory=threading.Event)
    joined: threading.Event = field(default_factory=threading.Event)
    future: Future | None = None


class QueueService:
    def __init__(self, folder, bridge, server, state, client, options, *, prepare=prepare_server):
        self.folder, self.bridge = Path(folder), bridge
        self.servers = match_servers(server)
        self.state, self.client = Path(state), Path(client)
        self.options = options
        self.prepare = prepare
        self.executor = ThreadPoolExecutor(max_workers=len(self.servers))
        self.matches = []
        self.current = self.candidate = None
        self.pending = None
        self.seen = None
        self._response_lock = threading.Lock()
        self._last_response = None
        self._response_at = 0.0

    def respond(self, request, state, message, port=None):
        with self._response_lock:
            if self.seen != (request['id'], request['action']):
                return
            self._last_response = (request['id'], state, message, port)
            write_response(self.folder, self.bridge, *self._last_response)
            self._response_at = time.monotonic()

    def poll(self):
        # Readiness just offers an address. Wait for the new server to report
        # a signed-on local player before retiring the old match.
        if self.candidate and self.candidate.joined.is_set() and not self.candidate.future.done():
            if self.current:
                self.current.cancel.set()
            self.current, self.candidate = self.candidate, None

        request = read_request(self.folder, self.bridge)
        signature = (request['id'], request['action']) if request else None
        if signature and signature != self.seen:
            with self._response_lock:
                self.seen = signature
            if self.candidate:
                self.candidate.cancel.set()
                self.candidate = None
            self.pending = request if request['action'] == 'queue' else None
            self.respond(request, 'waiting' if self.pending else 'cancelled',
                         'Поиск матча…' if self.pending else 'Поиск отменён')

        for match in self.matches[:]:
            if not match.future.done():
                continue
            try:
                match.future.result()
            except SetupCancelled:
                pass
            except Exception as error:
                logging.exception('Local Casual server failed in %s', match.server)
                if match is self.candidate:
                    self.respond(match.request, 'error', str(error))
            if match is self.candidate:
                self.candidate = None
            if match is self.current:
                self.current = None
            self.matches.remove(match)

        if self.pending and not self.candidate:
            occupied = {match.server for match in self.matches}
            server = next((slot for slot in self.servers if slot not in occupied), None)
            if server is not None:
                match = LocalMatch(self.pending, server)
                self.pending = None
                self.candidate = match
                self.matches.append(match)
                match.future = self.executor.submit(self.run_match, match)

        with self._response_lock:
            if self._last_response and (self.candidate or self.pending) and time.monotonic()-self._response_at >= 1:
                write_response(self.folder, self.bridge, *self._last_response)
                self._response_at = time.monotonic()

    def run_match(self, match):
        request, cancel = match.request, match.cancel
        process = lock = None
        save = Save(self.state/'profile.sqlite3')
        try:
            self.respond(request, 'preparing', 'Подготовка локального матча…')
            server = self.prepare(match.server, self.state, self.client, cancel=cancel,
                                  notify=lambda _: self.respond(request, 'preparing', 'Подготовка локального матча…'))
            selected = choose_map(request.get('maps', {}), [m['name'] for m in maps(server)])
            if cancel.is_set():
                raise SetupCancelled('Cancelled')
            settings = plan(server, selected, *casual_population(self.options))
            settings.update(auto_generate=1, weapons=int(self.options.get('bot_weapons', True)))
            logging.info('Local Casual request=%s map=%s checked=%s', request['id'], selected, list(request.get('maps', {})))
            logs = self.state if match.server == self.servers[0] else self.state/'next-match'
            process, lock = launch(server, settings, logs)
            deadline = time.monotonic()+1800
            ready_at = offered_at = None
            while not cancel.is_set():
                if process.poll() is not None:
                    raise RuntimeError(f'Локальный сервер завершился с кодом {process.returncode}. См. {logs}/server.log.')
                save.ingest(event_path(server))
                status = read_status(server)
                now = time.monotonic()
                if offered_at is not None:
                    if status.get('session') == settings['session'] and status.get('local_connected') == '1':
                        match.joined.set()
                    elif not match.joined.is_set() and now - offered_at > 60:
                        raise RuntimeError('Подключение к новому локальному матчу не подтвердилось.')
                elif ready(status, settings['session']):
                    ready_at = ready_at or now
                    port = read_endpoint_port(server, settings['session'])
                    if port is None:
                        self.respond(request, 'preparing', 'Получение адреса локального сервера…')
                        if now - ready_at > 15:
                            raise RuntimeError('Не удалось получить адрес сервера текущего матча. Перезапустите мод.')
                    elif now - ready_at >= self.options.get('warmup', 0):
                        self.respond(request, 'ready', 'Матч найден. Подключение…', port)
                        offered_at = now
                    else:
                        self.respond(request, 'warming', 'Матч подготавливается…')
                else:
                    self.respond(request, 'preparing', 'Подготовка карты…')
                if offered_at is None and now > deadline:
                    raise RuntimeError(f'Не удалось подготовить карту. См. {logs}/server.log.')
                cancel.wait(0.5)
        finally:
            try:
                if process is not None:
                    stop_server(match.server)
                    process.wait(timeout=5)
                    clear_lock(lock)
                    save.ingest(event_path(match.server))
            finally:
                save.close()

    def close(self):
        for match in self.matches:
            match.cancel.set()
        self.executor.shutdown(wait=True, cancel_futures=True)
