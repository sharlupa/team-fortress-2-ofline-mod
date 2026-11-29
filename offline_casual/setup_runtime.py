"""Managed server provisioning, separate from the original Steam game.

Only preparation uses the network. A complete managed installation is reused
without contacting Steam or download hosts on subsequent launches.
"""
import hashlib
import json
import platform
import queue
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from .keyvalues import parse
from .session import SERVER_FILES, check_server, install, terminate_server
from .storage import Save
from .lifecycle import server_operation, assert_stopped

LOCK_FILE = Path(__file__).parent/'data/runtime-linux.json'
PROJECT = Path(__file__).resolve().parent.parent
MIN_FREE = 20 * 1024**3


class SetupError(RuntimeError):
    pass


class SetupCancelled(SetupError):
    pass


def _check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise SetupCancelled('Подготовка остановлена. Уже скачанные файлы сохранены; повторный запуск продолжит установку.')


def _digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _json_write(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix='.oc-', suffix='.tmp', delete=False) as stream:
        temp = Path(stream.name)
        json.dump(value, stream, indent=2, ensure_ascii=False)
    temp.replace(path)


def default_server(state):
    return Path(state).expanduser().resolve()/'runtime/server'


def validate_target(server, client=None):
    server = Path(server).expanduser().resolve()
    if (server.is_file() and server.name in SERVER_FILES) or (server.name == 'tf' and server.is_dir()):
        server = check_server(server, client)
    if client is not None:
        client = Path(client).expanduser().resolve()
        if client.name == 'tf': client = client.parent
        if server == client or server.is_relative_to(client) or client.is_relative_to(server):
            raise SetupError('Сервер должен находиться отдельно от обычной TF2.')
    if any((server/name).exists() for name in ('tf_linux64', 'tf_win64.exe', 'tf.exe', 'Steam.exe', 'steam.sh', 'userdata')):
        raise SetupError('Установщик не будет записывать файлы в каталог клиента TF2 или Steam.')
    if server.exists() and any(p.name != '.offline-casual-setup.lock' for p in server.iterdir()) and not (server/'.offline-casual-runtime.json').exists():
        try:
            check_server(server, client)
        except ValueError:
            partial = (server/'steamapps/appmanifest_232250.acf').exists() or (server/'steamapps/downloading/232250').exists()
            if not partial:
                raise SetupError('Выбрана непустая папка, которая не является отдельным сервером TF2. Оставьте автоматический путь сервера.') from None
    return server


def download_asset(asset, cache, notify, cancel=None):
    cache = Path(cache); cache.mkdir(parents=True, exist_ok=True)
    digest = asset['sha256']
    if not re.fullmatch(r'[a-f0-9]{64}', digest) or not asset['url'].startswith('https://'):
        raise SetupError('Некорректный зафиксированный пакет установки.')
    target = cache/asset_filename(asset)
    if target.exists() and not target.is_symlink() and _digest(target) == digest:
        notify(f'{asset["name"]}: использую скачанный пакет')
        return target
    temp = cache/(digest+'.part')
    request = urllib.request.Request(asset['url'], headers={'User-Agent': 'Mozilla/5.0 (compatible; TF2OfflineCasual/0.1)'})
    try:
        with urllib.request.urlopen(request, timeout=45) as response, temp.open('wb') as stream:
            total = int(response.headers.get('Content-Length', '0'))
            received = 0
            while chunk := response.read(1024*1024):
                _check_cancel(cancel)
                received += len(chunk)
                if received > 256*1024*1024:
                    raise SetupError('Пакет дополнения превышает допустимый размер.')
                stream.write(chunk)
                notify(f'Загрузка {asset["name"]}: {received//1048576} МБ' + (f' / {total//1048576} МБ' if total else ''))
    except (OSError, urllib.error.URLError) as error:
        raise SetupError(f'Не удалось скачать {asset["name"]}: {error}. Повторите «Играть» после восстановления подключения.') from error
    if _digest(temp) != digest:
        temp.unlink(missing_ok=True)
        raise SetupError(f'Контрольная сумма {asset["name"]} не совпала. Непроверенный пакет не установлен.')
    temp.replace(target)
    return target


def asset_filename(asset):
    suffix = '.zip' if asset.get('url', '').endswith('.zip') else '.tar.gz'
    return asset['sha256'] + suffix


def _archive_target(destination, name):
    path = PurePosixPath(name)
    if (path.is_absolute() or '..' in path.parts or any(char in name for char in '\\:')
            or not (destination/path).resolve().is_relative_to(destination.resolve())):
        raise SetupError('Архив содержит недопустимый путь.')
    return destination/path


def extract_archive(archive, destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    if Path(archive).suffix == '.zip':
        with zipfile.ZipFile(archive) as package:
            if sum(entry.file_size for entry in package.infolist()) > 1024**3:
                raise SetupError('Распакованный пакет превышает допустимый размер.')
            for entry in package.infolist():
                target = _archive_target(destination, entry.orig_filename)
                if entry.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with package.open(entry) as source, target.open('xb') as output:
                        shutil.copyfileobj(source, output)
        return
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        size = 0
        for entry in members:
            path = PurePosixPath(entry.name)
            if path.is_absolute() or '..' in path.parts or '\\' in entry.name or not (entry.isdir() or entry.isfile()):
                raise SetupError('Архив содержит недопустимый путь или ссылку.')
            size += entry.size
            if size > 1024**3:
                raise SetupError('Распакованный пакет превышает допустимый размер.')
            if not (destination/entry.name).resolve().is_relative_to(destination.resolve()):
                raise SetupError('Архив выходит за каталог подготовки.')
        for entry in members:
            target = destination/entry.name
            if entry.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(entry) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                target.chmod(entry.mode & 0o755)


def _is_gamedata(relative):
    path = PurePosixPath(relative)
    return (not path.is_absolute() and '..' not in path.parts and
            path.parts[:4] == ('tf', 'addons', 'sourcemod', 'gamedata') and
            path.suffix == '.txt')


def _runtime_files_intact(server, record):
    """Keep owned, mutable gamedata; verify binaries against installed hashes.

    SourceMod's updater changes gamedata after boot. The original package hash
    remains in files; observed local hashes are recorded separately, not trusted
    as proof that the updater authored or validated the local contents.
    """
    preserved = {}
    for relative, expected in record['files'].items():
        target = server/relative
        if not target.resolve().is_relative_to(server) or not target.is_file():
            return False
        current = _digest(target)
        if current != expected:
            if not _is_gamedata(relative):
                return False
            preserved[relative] = current
    record['preserved_gamedata'] = preserved
    return True


def _install_addon(archive, server, record, notify, cancel):
    with tempfile.TemporaryDirectory(prefix='oc-addon-', dir=server) as stage:
        stage = Path(stage)
        extract_archive(archive, stage)
        files = [p for top in ('addons', 'cfg') for p in (stage/top).rglob('*') if p.is_file()]
        if not files:
            raise SetupError('В пакете дополнения нет addons/cfg.')
        entries = []
        for source in files:
            relative = Path('tf')/source.relative_to(stage)
            target = server/relative
            if not target.resolve().is_relative_to(server):
                raise SetupError('Путь дополнения выходит за каталог сервера.')
            digest = _digest(source)
            previous = record['files'].get(relative.as_posix())
            if target.exists():
                current = _digest(target)
                if current not in (digest, previous):
                    if previous is not None and _is_gamedata(relative.as_posix()):
                        record.setdefault('preserved_gamedata', {})[relative.as_posix()] = current
                        notify(f'Сохранена локальная gamedata: {relative}. SourceMod может обновлять этот файл после запуска.')
                        continue
                    raise SetupError(f'Сохранён изменённый/посторонний файл: {relative}. Установка остановлена без его перезаписи.')
            entries.append((source, target, relative.as_posix(), digest))
        for source, target, relative, digest in entries:
            _check_cancel(cancel)
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.oc-addon-', delete=False) as stream:
                temp = Path(stream.name)
                with source.open('rb') as reader: shutil.copyfileobj(reader, stream)
            temp.chmod(source.stat().st_mode & 0o755)
            temp.replace(target)
            record['files'][relative] = digest
            record.get('preserved_gamedata', {}).pop(relative, None)


def run_steamcmd(command, log_path, notify, cancel=None, timeout=7200):
    """Stream output while cancellation/timeouts remain responsive."""
    lines = queue.Queue()
    tail = ''
    start = time.monotonic()
    with Path(log_path).open('a', encoding='utf-8') as log:
        log.write('\n[Offline Casual] SteamCMD attempt\n'); log.flush()
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding='utf-8', errors='replace', bufsize=1,
                                       start_new_session=True)
        except OSError as error:
            raise SetupError(f'Не удалось запустить SteamCMD: {error}. В Linux ему нужны 32-битные системные библиотеки.') from error

        def read_output():
            try:
                for line in process.stdout: lines.put(line)
            finally:
                lines.put(None)
        reader = threading.Thread(target=read_output, daemon=True); reader.start()
        try:
            while True:
                _check_cancel(cancel)
                if time.monotonic()-start > timeout:
                    raise SetupError('SteamCMD превысил время ожидания. Загрузка сохранена; повторите запуск.')
                try: line = lines.get(timeout=0.2)
                except queue.Empty: continue
                if line is None: break
                log.write(line); log.flush()
                tail = (tail+line)[-32768:]
                if line.strip(): notify('SteamCMD: '+line.strip()[-200:])
            return process.wait(timeout=10), tail
        finally:
            if process.poll() is None:
                terminate_server(process)
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired: terminate_server(process, force=True); process.wait()
            process.stdout.close()


def _server_download_complete(server):
    try:
        check_server(server)
        data = parse((server/'steamapps/appmanifest_232250.acf').read_text(encoding='utf-8'))['AppState']
        return data.get('appid') == '232250' and int(data.get('StateFlags', '0')) == 4
    except (OSError, ValueError, KeyError):
        return False


def _manager_intact(server, expected):
    try:
        manifest = json.loads((server/'.offline-casual-install.json').read_text())
        files = manifest['files']
        plugin = 'tf/addons/sourcemod/plugins/offline_casual.smx'
        return files.get(plugin) == expected and all(
            (server/name).resolve().is_relative_to(server) and
            (server/name).is_file() and _digest(server/name) == digest
            for name, digest in files.items())
    except (OSError, ValueError, KeyError):
        return False


def _prepare_server_files(server, state, lock, notify, cancel, runner):
    if _server_download_complete(server):
        notify('Файлы сервера уже установлены; повторное скачивание не требуется')
        return
    existing = shutil.which('steamcmd')
    if existing:
        command = [existing]
    else:
        notify('Подготавливаю SteamCMD')
        archive = download_asset(lock['steamcmd'], state/'downloads', notify, cancel)
        tool = state/'runtime/steamcmd'
        if not (tool/'steamcmd.sh').exists():
            tool.parent.mkdir(parents=True, exist_ok=True)
            if tool.exists() and any(tool.iterdir()):
                raise SetupError(f'Каталог частной SteamCMD содержит посторонние файлы: {tool}. Они сохранены; переместите их перед повторным запуском.')
            with tempfile.TemporaryDirectory(dir=tool.parent) as stage:
                extract_archive(archive, stage)
                if tool.exists(): tool.rmdir()
                Path(stage).rename(tool)
        command = [str(tool/'steamcmd.sh')]
    log = state/'setup.log'
    for attempt in range(1, 4):
        _check_cancel(cancel)
        notify(f'Установка сервера TF2: попытка {attempt}/3. Скачивание может занять длительное время.')
        arguments = [*command, '+@sSteamCmdForcePlatformType', 'linux',
                     '+force_install_dir', str(server), '+login', 'anonymous',
                     '+app_info_update', '1', '+app_update', '232250', 'validate', '+quit']
        code, output = runner(arguments, log, notify, cancel)
        failed = re.search(r"(?:ERROR!|Failed to install app).*232250", output, re.IGNORECASE)
        if code == 0 and not failed and _server_download_complete(server):
            return
        if 'Missing configuration' in output and attempt < 3:
            notify('Steam не вернул конфигурацию сервера. Обновляю метаданные и повторяю подключение.')
            continue
        if 'Missing configuration' in output:
            raise SetupError(f'SteamCMD трижды не получил конфигурацию app 232250. Сервер не установлен. Попробуйте «Играть» позже; подробности: {log}')
        if code in (126, 127) and ('Exec format error' in output or 'No such file or directory' in output):
            raise SetupError(f'Не запускается 32-битный SteamCMD. Нужны его системные зависимости Linux; используйте рабочий пакет steamcmd вашей системы/stratum. Подробности: {log}')
        raise SetupError(f'SteamCMD не завершил установку (код {code}). Файлы сохранены для продолжения. Лог: {log}\n'+output[-1000:])


def prepare_server(server, state, client=None, notify=None, cancel=None, *, lock=None, runner=None):
    """Create/install/reuse a managed server. Does not start a match or edit TF2."""
    notify = notify or (lambda message: None)
    runner = runner or run_steamcmd
    if platform.system() != 'Linux' or platform.machine().lower() not in ('x86_64', 'amd64'):
        raise SetupError('Автоматическая подготовка пока поддерживает Linux x86-64. Для других платформ остаётся ручная установка из docs/INSTALL.ru.md.')
    state = Path(state).expanduser().resolve(); state.mkdir(parents=True, exist_ok=True)
    server = validate_target(server or default_server(state), client)
    server.mkdir(parents=True, exist_ok=True)
    lock = lock or json.loads(LOCK_FILE.read_text(encoding='utf-8'))
    signature = hashlib.sha256(json.dumps(lock, sort_keys=True).encode()).hexdigest()
    manifest = server/'.offline-casual-runtime.json'
    with server_operation(server):
        if assert_stopped(server): notify('Удалена устаревшая блокировка: работающих процессов этого сервера нет.')
        record = json.loads(manifest.read_text()) if manifest.exists() else {'files': {}, 'status': 'new'}
        if record.get('status') == 'ready' and record.get('signature') == signature:
            try:
                check_server(server, client)
                old_preserved = record.get('preserved_gamedata', {})
                intact = _runtime_files_intact(server, record)
                expected = _digest(PROJECT/'build/offline_casual.smx')
                if intact and record.get('manager_sha256') == expected and _manager_intact(server, expected):
                    if old_preserved != record['preserved_gamedata']:
                        _json_write(manifest, record)
                    if record['preserved_gamedata']:
                        notify(f'Сохранены локальные gamedata SourceMod: {len(record["preserved_gamedata"])} файлов. Переустановка не требуется.')
                    notify('Сервер подготовлен. Использую локальные файлы без подключения к сети.')
                    return server
            except (OSError, ValueError):
                pass
        _check_cancel(cancel)
        if not _server_download_complete(server) and shutil.disk_usage(server).free < MIN_FREE:
            raise SetupError('Для первой установки сервера требуется не менее 20 ГиБ свободного места. Уже скачанные файлы не удалены.')
        record.update(status='preparing', signature=signature)
        _json_write(manifest, record)
        try:
            _prepare_server_files(server, state, lock, notify, cancel, runner)
            for asset in lock['addons']:
                _check_cancel(cancel)
                notify(f'Подготовка {asset["name"]} {asset["version"]}')
                archive = download_asset(asset, state/'downloads', notify, cancel)
                _install_addon(archive, server, record, notify, cancel)
                _json_write(manifest, record)
            _check_cancel(cancel)
            save = Save(state/'profile.sqlite3')
            try: install(server, save, client)
            finally: save.close()
            record.update(status='ready', manager_sha256=_digest(PROJECT/'build/offline_casual.smx'))
            record.pop('last_error', None)
            _json_write(manifest, record)
            notify('Сервер и дополнения установлены. Запускаю локальный матч.')
            return server
        except BaseException as error:
            record.update(status='incomplete', last_error=str(error))
            _json_write(manifest, record)
            raise
