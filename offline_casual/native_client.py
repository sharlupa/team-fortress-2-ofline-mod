"""Start the separate SDK client in the TF2 menu; defer the server to Search."""
import hashlib
import json
import os
import shutil
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from .discovery import steam_roots, discover
from .keyvalues import dumps, parse
from .lifecycle import file_lock, stop_server
from .session import client_executable, check_server
from .setup_runtime import default_server

SDK_REVISION = 'e1f1fd42271805072f052051c26c21caa2c87b04'
PROJECT = Path(__file__).resolve().parent.parent


def sdk_executable():
    return 'hl2_win64.exe' if os.name == 'nt' else 'hl2_linux64'


def game_binaries():
    if os.name == 'nt':
        return 'bin/x64/client.dll', 'bin/x64/server.dll'
    return 'bin/linux64/client.so', 'bin/linux64/server.so'


def find_sdk_runtime(client):
    candidates = [Path(client).parent/'Source SDK Base 2013 Multiplayer']
    candidates += [Path(p) for p in discover(app_id=243750, game_directory='hl2')['installs']]
    candidates += [p/'steamapps/common/Source SDK Base 2013 Multiplayer' for p in steam_roots()]
    for candidate in candidates:
        if (candidate/sdk_executable()).is_file():
            return candidate.resolve()
    raise ValueError('Установите бесплатный Source SDK Base 2013 Multiplayer (app 243750) в Steam.')


def native_gameinfo(mod, client, runtime, outputs, inventory=None):
    # All write paths belong to this mod; retail TF2 resources are mounted read-only.
    entries = [('mod+mod_write', mod), ('game+game_write', mod), ('vgui', mod),
               ('default_write_path', mod), ('gamebin', mod/'bin')]
    if inventory is not None:
        entries.append(('OC_INVENTORY', inventory))
    for name in ('tf2_textures', 'tf2_sound_vo_english', 'tf2_sound_misc', 'tf2_misc'):
        entries.append(('game+mod+vgui', client/'tf'/f'{name}.vpk'))
    for name in ('hl2_textures', 'hl2_sound_vo_english', 'hl2_sound_misc', 'hl2_misc'):
        entries.append(('game+vgui', runtime/'hl2'/f'{name}.vpk'))
    entries += [('platform+vgui', runtime/'platform/platform_misc.vpk'),
                ('game', client/'tf'), ('game', runtime/'hl2'), ('platform', runtime/'platform')]
    def quote(value):
        value = str(value)
        if any(c in value for c in '\r\n\0"'):
            raise ValueError('Invalid path for Source gameinfo')
        return '"'+value.replace('\\', '/')+'"'
    search = '\n'.join(f'\t\t\t{quote(key)} {quote(value)}' for key, value in entries)
    return ('"GameInfo"\n{\n\tgame "TF2 Offline Casual"\n\ttype multiplayer_only\n'
                '\tnomodels 1\n\tnohimodel 1\n\tadvcrosshair 1\n\tReplayRequired 1\n'
                '\tAdditionalLocalization "tf"\n\tDependsOnAppID 440\n\tFileSystem\n\t{\n'
                '\t\tSteamAppId 243750\n\t\tSearchPaths\n\t\t{\n'+search+'\n\t\t}\n\t}\n}\n')


def prepare_native_mod(state, client, runtime, sdk):
    state, client, runtime, sdk = [Path(p).expanduser().resolve() for p in (state, client, runtime, sdk)]
    # The engine requires the same game-directory basename on both peers.
    # Its full path remains separate from Steam's real tf directory.
    mod = (state/'native-client/tf').resolve()
    if not mod.is_relative_to(state):
        raise ValueError('Native mod escapes the save directory')
    if mod.is_relative_to(client) or client.is_relative_to(mod):
        raise ValueError('Native mod must be separate from the Steam TF2 installation')
    outputs = sdk/'game/mod_tf'
    binaries = game_binaries()
    for relative in binaries:
        if not (outputs/relative).is_file():
            raise ValueError(f'Не собран отдельный SDK-клиент: {outputs/relative}. См. docs/NATIVE_CASUAL.ru.md.')
    inventory = state/'native-inventory'
    if inventory.is_symlink() or not inventory.resolve().is_relative_to(state):
        raise ValueError('Native inventory must remain inside the save directory')
    inventory.mkdir(parents=True, exist_ok=True)
    from .native_profile import ensure_local_profile
    ensure_local_profile(inventory)
    gameinfo = native_gameinfo(mod, client, runtime, outputs, inventory)
    files = {'gameinfo.txt': gameinfo.encode(), 'steam.inf': (outputs/'steam.inf').read_bytes()}
    for extension in ('vmt', 'vtf'):
        source = Path(__file__).parent/'data'/f'scoreboard-avatars.{extension}'
        files[f'materials/vgui/offline_casual/scoreboard_avatars.{extension}'] = source.read_bytes()
    for relative in binaries:
        files[relative] = (outputs/relative).read_bytes()
    manifest_path = mod/'.offline-casual-native.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {'files': {}}
    for relative, content in files.items():
        target = mod/relative
        if target.is_symlink() or any(p.is_symlink() for p in target.parents if p != mod.parent and p.is_relative_to(mod)):
            raise ValueError(f'Refusing native mod symlink: {target}')
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() not in (manifest['files'].get(relative), hashlib.sha256(content).hexdigest()):
            raise ValueError(f'Native mod file was modified: {target}')
    for relative, content in files.items():
        target = mod/relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        manifest['files'][relative] = hashlib.sha256(content).hexdigest()
    manifest['sdk_revision'] = SDK_REVISION
    manifest_path.write_text(json.dumps(manifest, indent=2))
    for relative in ('offline_casual', 'cfg'):
        folder = mod/relative
        if folder.is_symlink() or not folder.resolve().is_relative_to(mod):
            raise ValueError(f'Unexpected native mod directory: {folder}')
        folder.mkdir(exist_ok=True)
    from .catalog import starting_armory
    (mod/'offline_casual/armory_candidates.cfg').write_text(dumps(starting_armory()))
    # Upgrade the former small numeric import once, then keep the mod's own
    # settings. This runs before starting the client, after it has saved cfg.
    from .preferences import import_preferences
    import_preferences(client, mod)
    if not (mod/'cfg/config.cfg').exists():
        (mod/'cfg/config.cfg').write_text('// Independent offline client preferences.\n')
    if not (mod/'cfg/autoexec.cfg').exists():
        (mod/'cfg/autoexec.cfg').write_text('// Independent offline client preferences.\n')
    return mod


@contextmanager
def native_instance(state):
    with file_lock(Path(state)/'.offline-casual-native.lock', 'Офлайн-клиент уже запущен.'):
        yield


def run_native(state, save, *, client=None, runtime=None, sdk=None, server=None, client_args=()):
    from .native_queue import QueueService, match_servers
    state = Path(state).expanduser().resolve()
    preferences = save.get('launcher', {})
    client = client or preferences.get('tf2') or next(iter(discover()['installs']), None)
    if not client:
        raise ValueError('TF2 не найдена. Укажите native --tf2 "/путь/Team Fortress 2".')
    client = client_executable(client).parent
    bundle = PROJECT/'work/native-bundle.json'
    bundled_addons = PROJECT/'work/native-server-addons' if bundle.is_file() else None
    if bundled_addons is not None:
        expected = 'windows-x86_64' if os.name == 'nt' else 'linux-x86_64'
        if json.loads(bundle.read_text(encoding='utf-8')).get('platform') != expected:
            raise ValueError(f'Скачайте сборку TF2 Offline Casual для {expected}.')
    if bundled_addons is not None and runtime is None and os.name != 'nt':
        runtime = PROJECT/'work/native-client-engine'
        if not (runtime/sdk_executable()).is_file():
            raise ValueError('В архиве мода отсутствует движок клиента. Распакуйте полную сборку заново.')
    runtime = Path(runtime or find_sdk_runtime(client)).expanduser().resolve()
    if not (runtime/sdk_executable()).is_file():
        raise ValueError(f'В папке {runtime} не найден {sdk_executable()}. Проверьте установку Steam SDK.')
    sdk = Path(sdk or preferences.get('native_sdk') or PROJECT/'work/native-sdk').resolve()
    selected_server = Path(server or state/'runtime/native-server').resolve()
    # Validate/build the concrete client before stopping any existing session.
    with native_instance(state):
        mod = prepare_native_mod(state, client, runtime, sdk)
        env = os.environ.copy()
        env.setdefault('SteamEnv', '1')
        if os.name == 'nt':
            env.update(SteamAppId='243750', SteamGameId='243750')
        else:
            env['LD_LIBRARY_PATH'] = 'bin/linux64'+os.pathsep+env.get('LD_LIBRARY_PATH', '')
        folder = mod/'offline_casual'
        bridge = uuid.uuid4().hex
        (folder/'bridge.cfg').write_text(dumps({'OfflineCasualBridge': {'bridge': bridge}}))
        # The user is starting a new local client session in this server folder.
        previous_server = Path(preferences.get('server') or default_server(state)).resolve()
        _, standby_server = match_servers(selected_server)
        servers_to_recover = {selected_server, previous_server}
        if (standby_server/'.offline-casual-native-server.json').is_file():
            servers_to_recover.add(standby_server)
        for candidate in servers_to_recover:
            if (candidate/'tf').is_dir():
                stop_server(check_server(candidate, client))
        from .native_server import prepare_native_server
        def prepare(server, state, client, **kwargs):
            return prepare_native_server(server, state, client, sdk=sdk, sdk_runtime=runtime,
                                         engine=PROJECT/'work/native-dedicated-engine',
                                         bundled_addons=bundled_addons, **kwargs)
        service = QueueService(folder, bridge, selected_server, state, client, preferences, prepare=prepare)
        from .native_economy import LocalEconomy
        economy = LocalEconomy(folder, state/'native-inventory', bridge, save)
        executable = str(runtime/sdk_executable()) if os.name == 'nt' else './'+sdk_executable()
        # Windows permits the mod and Steam library to be on different drives.
        game = str(mod) if os.name == 'nt' else os.path.relpath(mod, runtime)
        command = [executable, '-game', game, '-steam', '-insecure', '-novid',
                   '+con_logfile', 'offline_casual/client_console.log',
                   '+net_usesocketsforloopback', '1', '+tf_scoreboard_ping_as_text', '1', *client_args]
        print('Открываю TF2 Offline Casual. Выберите «Поиск игры» → Casual → карты → «Начать поиск».', flush=True)
        try:
            with (state/'native-client.log').open('ab') as log:
                process = subprocess.Popen(command, cwd=runtime, env=env, stdout=log, stderr=subprocess.STDOUT)
                while process.poll() is None:
                    service.poll()
                    economy.poll()
                    time.sleep(0.2)
            if process.returncode:
                raise RuntimeError(f'Клиент завершился с кодом {process.returncode}. См. {state}/native-client.log.')
        finally:
            service.close()
            if 'process' in locals() and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
