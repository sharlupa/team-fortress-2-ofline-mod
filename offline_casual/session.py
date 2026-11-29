"""Launch only an independent dedicated server. Never install into the client."""
import hashlib
import json
import os
import random
import re
import signal
import subprocess
import tempfile
import uuid
from pathlib import Path
from .keyvalues import dumps, parse
from .profiles import pool_config, difficulty_config, kit_catalog
from .catalog import load_candidates, weapon_config
from .lifecycle import server_operation, assert_stopped

PROJECT = Path(__file__).resolve().parent.parent
MAP_NAME = re.compile(r'[a-z0-9][a-z0-9_]{1,95}\Z')
PERFORMANCE = {'low': (12, 8.0), 'balanced': (18, 5.0), 'high': (24, 3.0)}
MODES = {'pl': 'payload', 'plr': 'payload_race', 'koth': 'koth', 'cp': 'control_points',
         'ctf': 'ctf', 'arena': 'arena', 'sd': 'special_delivery', 'pd': 'player_destruction',
         'rd': 'robot_destruction', 'pass': 'passtime'}
SERVER_FILES = ('srcds_run_64', 'srcds_linux64', 'srcds_run', 'srcds_win64.exe', 'srcds.exe')


def valid_map(name):
    if not MAP_NAME.fullmatch(name):
        raise ValueError('Only simple installed map names are accepted')
    return name


def maps(server: Path):
    server = check_server(server)
    names = {p.stem for folder in map_directories(server) for p in folder.glob('*.bsp')
             if MAP_NAME.fullmatch(p.stem)}
    return [{'name': name, 'mode_hint': MODES.get(name.split('_')[0], 'unknown'),
             'verification': 'untested'} for name in sorted(names)]


def map_directories(root):
    yield root/'tf/maps'
    manifest = root/'.offline-casual-native-server.json'
    if os.name == 'nt' and manifest.is_file():
        client_maps = json.loads(manifest.read_text(encoding='utf-8')).get('client_maps')
        if client_maps:
            yield Path(client_maps)


def server_executable(root: Path):
    # The legacy srcds_run defaults to srcds_linux (32-bit), even on x86-64.
    # Our runtime/extensions target x64. Keep Valve's x64 wrapper first so it
    # supplies the correct library paths; never silently fall back to 32-bit.
    names = ('srcds_win64.exe',) if os.name == 'nt' else ('srcds_run_64', 'srcds_linux64')
    for name in names:
        if (root/name).is_file():
            return root/name
    raise ValueError(f'В каталоге {root} не найден 64-битный сервер srcds_run_64 / srcds_linux64 (Windows: srcds_win64.exe). Установите или проверьте отдельный TF2 dedicated server, app 232250, через SteamCMD. Старый Linux srcds_run запускает 32-битный сервер и здесь не используется.')


def check_server(root: Path, tf2: Path | None = None):
    root = Path(root).expanduser().resolve()
    # A file chooser may point at srcds_run or the server's tf subfolder.
    if root.is_file() and root.name in SERVER_FILES:
        root = root.parent
    elif root.name == 'tf' and root.is_dir():
        root = root.parent
    if not (root/'tf').is_dir():
        raise ValueError(
            f'Не найден отдельный сервер TF2 в каталоге:\n{root}\n'
            'Выберите корень dedicated server (app 232250), где рядом находятся\n'
            'папка tf и srcds_run_64 / srcds_linux64 (Windows: srcds_win64.exe).\n'
            'Если установлен только клиент Steam TF2, сервер нужно установить\n'
            'отдельно через SteamCMD. Создание пустой папки tf не заменяет установку.\n'
            'Инструкция: docs/INSTALL.ru.md'
        )
    # Client executables and manifest identify an ordinary TF2 installation.
    if any((root/name).exists() for name in ('tf_win64.exe', 'tf.exe', 'tf_linux64')):
        raise ValueError('Выбран обычный клиент TF2 (app 440). Укажите отдельный dedicated server (app 232250); плагины в клиент не устанавливаются.')
    client_manifest = root.parent.parent/'appmanifest_440.acf'
    if client_manifest.exists():
        try:
            client_folder = parse(client_manifest.read_text(encoding='utf-8'))['AppState']['installdir']
        except (ValueError, KeyError, OSError) as error:
            raise ValueError('Cannot validate adjacent Steam client manifest') from error
        if (root.parent/client_folder).resolve() == root:
            raise ValueError('This directory belongs to Steam app 440')
    if tf2:
        tf2 = Path(tf2).expanduser().resolve()
        if (tf2.name == 'tf' and tf2.is_dir()) or (tf2.is_file() and tf2.name in ('tf_win64.exe', 'tf_linux64', 'tf.exe')):
            tf2 = tf2.parent
        if root == tf2 or root.is_relative_to(tf2) or tf2.is_relative_to(root):
            raise ValueError('Server and TF2 client must be separate directory trees')
    server_executable(root)
    return root


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _target(root, relative):
    target = root/relative
    if not target.resolve().is_relative_to(root):
        raise ValueError('A symlink escapes the dedicated server tree')
    return target


def install(root: Path, save, tf2=None, plugin=None):
    root = check_server(root, tf2)
    with server_operation(root):
        assert_stopped(root)
        return _install(root, save, tf2, plugin)


def _install(root, save, tf2=None, plugin=None):
    plugin = Path(plugin or PROJECT/'build/offline_casual.smx')
    if not plugin.is_file():
        raise ValueError('Build offline_casual.smx first; see scripts/build.py')
    relative_base = 'tf/addons/sourcemod/'
    rare_spy_path = PROJECT/'configs/rare-spy.json'
    rare_spy = json.loads(rare_spy_path.read_text(encoding='utf-8'))
    if not isinstance(rare_spy, dict):
        raise ValueError('configs/rare-spy.json: expected an object')
    files = {
        relative_base+'plugins/offline_casual.smx': plugin.read_bytes(),
        relative_base+'configs/offline_casual/profiles.cfg':
            dumps(pool_config(save.pool(), use_player_names=True, rare_spy=rare_spy)).encode(),
        relative_base+'configs/offline_casual/bot_kits.cfg': dumps(kit_catalog()).encode(),
        relative_base+'configs/navbot/tf/bot_difficulty.custom.cfg': dumps(difficulty_config()).encode(),
        relative_base+'configs/navbot/tf/settings.custom.cfg':
            (PROJECT/'configs/navbot-tf-offline.cfg').read_bytes(),
        relative_base+'configs/offline_casual/weapons.cfg': dumps(weapon_config(load_candidates(
            PROJECT/'third_party/randomizer/weapons.cfg'))).encode(),
    }
    manifest = root/'.offline-casual-install.json'
    previous = json.loads(manifest.read_text()) if manifest.exists() else {'files': {}}
    for rel, data in files.items():
        target = _target(root, rel)
        if target.exists() and _sha(target.read_bytes()) not in (previous['files'].get(rel), _sha(data)):
            raise ValueError(f'Refusing to overwrite an unowned/modified file: {rel}')
    for rel, data in files.items():
        target = _target(root, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(target.suffix+'.oc-tmp')
        if temp.exists():
            raise ValueError(f'Stale temporary file: {temp}')
        with temp.open('xb') as stream:
            stream.write(data)
        temp.replace(target)
        previous['files'][rel] = _sha(data)
    manifest.write_text(json.dumps(previous, indent=2), encoding='utf-8')
    return list(files)


def uninstall(root: Path):
    root = check_server(root)
    with server_operation(root):
        assert_stopped(root)
        return _uninstall(root)


def _uninstall(root):
    manifest = root/'.offline-casual-install.json'
    data = json.loads(manifest.read_text())
    retained = []
    for rel, digest in list(data['files'].items()):
        target = _target(root, rel)
        if target.exists() and _sha(target.read_bytes()) != digest:
            retained.append(rel)
            continue
        target.unlink(missing_ok=True)
        del data['files'][rel]
    if retained:
        manifest.write_text(json.dumps(data, indent=2), encoding='utf-8')
    else:
        manifest.unlink()
    # Data directory, logs and the independent save are deliberately retained.
    return retained


def plan(root: Path, map_name: str, performance='balanced', minimum=6, maximum=None, rng=None):
    root = check_server(root)
    valid_map(map_name)
    if not any((folder/f'{map_name}.bsp').is_file() for folder in map_directories(root)):
        raise ValueError('Map is not installed in the dedicated server')
    cap, interval = PERFORMANCE[performance]
    maximum = cap if maximum is None else maximum
    if type(minimum) is not int or type(maximum) is not int or not 2 <= minimum <= maximum <= cap:
        raise ValueError(f'Participants must satisfy 2 <= min <= max <= {cap}')
    rng = rng or random.SystemRandom()
    return {'session': uuid.uuid4().hex, 'map': map_name, 'minimum': minimum, 'maximum': maximum,
            'initial': rng.randint(minimum, maximum), 'population_interval': interval,
            'maxplayers': cap, 'auto_generate': 0, 'weapons': 0}


def launch(root: Path, settings: dict, state: Path):
    root = check_server(root)
    with server_operation(root):
        assert_stopped(root)
        return _launch(root, settings, state)


def install_curated_navigation(root: Path, map_name: str):
    """Seed the SDK's own NavBot cache for supported map revisions."""
    pack = PROJECT/'configs/navbot-maps'
    manifest = pack/f'{map_name}.json'
    if not (root/'.offline-casual-native-server.json').is_file() or not manifest.is_file():
        return
    metadata = json.loads(manifest.read_text())
    bsp = next((folder/f'{map_name}.bsp' for folder in map_directories(root)
                if (folder/f'{map_name}.bsp').is_file()), None)
    if bsp is None:
        return
    with bsp.open('rb') as stream:
        if stream.read(4) != b'VBSP':
            return
        stream.seek(1032)  # Source BSP header: map revision after 64 lump records.
        revision = stream.read(4)
    if len(revision) != 4 or int.from_bytes(revision, 'little', signed=True) != metadata['bsp_revision']:
        return

    filename = f'{map_name}.smnav'
    relative = f'tf/addons/sourcemod/data/navbot/tf/{filename}'
    target = _target(root, relative)
    if target.is_symlink():
        return
    if target.exists():
        previous = target.read_bytes()
        if _sha(previous) != metadata['generated_mesh_sha256']:
            return  # This also leaves the already installed pack alone.
        backup = _target(root, relative + '.before-engineer-waypoints')
        if not backup.exists() and not backup.is_symlink():
            with backup.open('xb') as stream:
                stream.write(previous)

    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        output = Path(folder)/filename
        output.write_bytes((pack/filename).read_bytes())
        output.replace(target)


def _launch(root, settings, state):
    state = Path(state)
    state.mkdir(parents=True, exist_ok=True)
    manifest_path = root/'.offline-casual-install.json'
    if not manifest_path.exists():
        raise ValueError('Run install first')
    valid_map(settings['map'])
    if not re.fullmatch('[a-f0-9]{32}', settings['session']):
        raise ValueError('Invalid session identifier')
    manifest = json.loads(manifest_path.read_text())
    rel = 'tf/addons/sourcemod/configs/offline_casual/session.cfg'
    config_path = _target(root, rel)
    if config_path.exists() and _sha(config_path.read_bytes()) != manifest['files'].get(rel):
        raise ValueError('Session config was modified outside the launcher')
    lock = root/'.offline-casual-running'
    lock.mkdir()  # Prevent two managed servers using the same configs and logs.
    process = None
    try:
        environment = os.environ.copy()
        install_curated_navigation(root, settings['map'])
        payload = dumps({'OfflineCasualSession': settings}).encode()
        config_path.write_bytes(payload)
        manifest['files'][rel] = _sha(payload)
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
        executable = server_executable(root)
        command = [str(executable), '-game', 'tf', '-insecure', '-nohltv', '-norestart',
                   '-ip', '127.0.0.1', '-port', '27015', '-maxplayers', str(settings['maxplayers']),
                   '+sv_lan', '1', '+sv_cheats', '1', '+net_usesocketsforloopback', '1', '+map', settings['map']]
        if executable.name == 'srcds_win64.exe':
            command.insert(1, '-console')
            if (root/'.offline-casual-native-server.json').is_file():
                environment.update(SteamAppId='243750', SteamGameId='243750')
        elif executable.name == 'srcds_linux64':
            environment.setdefault('SteamEnv', '1')
            # Direct-binary fallback has no Valve shell wrapper to set this.
            paths = [str(root/'bin/linux64'), str(root/'bin')]
            if (root/'.offline-casual-native-server.json').is_file():
                # The SDK bootstrap can fold mixed-case search paths when
                # argv[0] contains spaces. Run it relative to the server cwd.
                command[0] = './srcds_linux64'
                paths = ['bin/linux64', 'bin']
            if environment.get('LD_LIBRARY_PATH'): paths.append(environment['LD_LIBRARY_PATH'])
            environment['LD_LIBRARY_PATH'] = os.pathsep.join(paths)
        with (state/'server.log').open('ab') as log:
            log.write(('\n[Offline Casual] Launch argv: '+json.dumps(command, ensure_ascii=False)+'\n').encode('utf-8'))
            log.flush()
            process = subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT,
                                       env=environment, start_new_session=(os.name != 'nt'))
        (lock/'pid').write_text(str(process.pid))
        return process, lock
    except BaseException:
        if process is not None:
            terminate_server(process, force=True)
            process.wait()
        (lock/'pid').unlink(missing_ok=True)
        lock.rmdir()
        raise


def connect_client(tf2: Path):
    exe = client_executable(tf2)
    return subprocess.Popen([str(exe), '-steam', '-insecure', '-novid',
                             '+connect', '127.0.0.1:27015'], cwd=exe.parent)


def client_executable(tf2: Path):
    tf2 = Path(tf2).expanduser().resolve()
    if tf2.is_file() and tf2.name in ('tf_win64.exe', 'tf_linux64'):
        tf2 = tf2.parent
    elif tf2.name == 'tf' and tf2.is_dir():
        tf2 = tf2.parent
    names = ('tf_win64.exe',) if os.name == 'nt' else ('tf_linux64',)
    for name in names:
        exe = tf2/name
        if exe.is_file():
            return exe
    raise ValueError(f'В папке клиента {tf2} не найден {names[0]}. Во втором поле выберите корень обычной Steam-игры Team Fortress 2.')


def clear_lock(lock):
    root = Path(lock).parent.resolve()
    with server_operation(root):
        assert_stopped(root)


def terminate_server(process, force=False):
    """Stop the whole srcds_run process group, including its server child."""
    if os.name != 'nt':
        try: os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
        except ProcessLookupError: pass
    elif process.poll() is None:
        if force: process.kill()
        else: process.terminate()
