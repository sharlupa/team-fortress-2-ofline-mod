"""A matching SDK game server, isolated from the working retail server."""
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
from .lifecycle import server_operation, assert_stopped
from .native_client import native_gameinfo, SDK_REVISION, find_sdk_runtime
from .session import install
from .setup_runtime import (LOCK_FILE, PROJECT, download_asset, _install_addon,
                            _runtime_files_intact, _json_write, _check_cancel, _digest, run_steamcmd)
from .storage import Save

NAVBOT_OVERRIDE = Path('build/navbot-offline/navbot.ext.2.tf2.so')
NAVBOT_EXTENSION = 'tf/addons/sourcemod/extensions/x64/navbot.ext.2.tf2.so'


def apply_offline_navbot(server, record, notify):
    """Replace only the NavBot x64 extension owned by this SDK server."""
    artifact = PROJECT/NAVBOT_OVERRIDE
    if not artifact.is_file() or NAVBOT_EXTENSION not in record['files']:
        return
    report = json.loads((artifact.parent/'build.json').read_text())
    expected = report['sha256']
    if _digest(artifact) != expected:
        raise ValueError('The Offline Casual NavBot build does not match its build report.')
    target = server/NAVBOT_EXTENSION
    if target.is_symlink() or not target.resolve().is_relative_to(server):
        raise ValueError('Unexpected NavBot extension path')
    current = _digest(target) if target.is_file() else None
    if current not in (expected, record['files'][NAVBOT_EXTENSION]):
        raise ValueError(f'Native NavBot extension was modified: {target}')
    if current != expected:
        with tempfile.TemporaryDirectory(dir=target.parent) as directory:
            staged = Path(directory)/target.name
            shutil.copyfile(artifact, staged)
            staged.chmod(0o755)
            staged.replace(target)
        notify('NavBot: установлено улучшение движения и выбора мест для построек.')
    record['files'][NAVBOT_EXTENSION] = expected


def prepare_native_server(server, state, client, *, sdk, engine, sdk_runtime=None,
                          bundled_addons=None, notify=None, cancel=None):
    notify = notify or (lambda _: None)
    server, state, client, sdk, engine = [Path(p).resolve() for p in (server, state, client, sdk, engine)]
    if server.is_relative_to(client) or client.is_relative_to(server) or server == engine or server.is_relative_to(engine):
        raise ValueError('The native server must have its own directory')
    if not (engine/'bin/linux64/engine_srv.so').is_file():
        if bundled_addons is not None:
            raise RuntimeError('В архиве мода отсутствует движок сервера. Распакуйте полную сборку заново.')
        command = shutil.which('steamcmd')
        if not command:
            raise RuntimeError('Для установки SDK dedicated engine (app 244310) нужен SteamCMD.')
        code, _ = run_steamcmd([command, '+force_install_dir', str(engine), '+login', 'anonymous',
                               '+app_update', '244310', '+quit'], state/'setup.log', notify, cancel)
        if code or not (engine/'bin/linux64/engine_srv.so').is_file():
            raise RuntimeError('Не удалось установить SDK dedicated engine (app 244310). См. setup.log.')
    if server.exists() and any(p.name != '.offline-casual-setup.lock' for p in server.iterdir()) and not (server/'.offline-casual-native-server.json').is_file():
        raise ValueError('Refusing to replace a directory not owned by the native server installer')
    server.mkdir(parents=True, exist_ok=True)
    inventory = state/'native-inventory'
    if inventory.is_symlink() or not inventory.resolve().is_relative_to(state):
        raise ValueError('Native inventory must remain inside the save directory')
    inventory.mkdir(parents=True, exist_ok=True)
    with server_operation(server):
        assert_stopped(server)
        outputs = sdk/'game/mod_tf'
        sdk_runtime = Path(sdk_runtime).resolve() if sdk_runtime is not None else find_sdk_runtime(client)
        resources = sdk_runtime if bundled_addons is not None else engine
        bootstrap = engine/'srcds_linux64'
        if not bootstrap.exists():
            bootstrap = sdk_runtime/'srcds_linux64'
        files = {'srcds_linux64': bootstrap.read_bytes(),
                 'tf/gameinfo.txt': native_gameinfo(server/'tf', client, resources, outputs, inventory).encode(),
                 'tf/steam.inf': (outputs/'steam.inf').read_bytes(),
                 'tf/bin/linux64/server.so': (outputs/'bin/linux64/server.so').read_bytes(),
                 'tf/bin/linux64/server_srv.so': (outputs/'bin/linux64/server.so').read_bytes(),
                 'tf/addons/sourcemod/configs/navbot/mod_loader.custom.cfg':
                     (PROJECT/'configs/native-navbot-mod-loader.cfg').read_bytes()}
        manifest_path = server/'.offline-casual-native-server.json'
        record = json.loads(manifest_path.read_text()) if manifest_path.exists() else {'files': {}}
        for relative, data in files.items():
            target = server/relative
            if not target.resolve().is_relative_to(server):
                raise ValueError('Native server write path escapes the server')
            if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() not in (record['files'].get(relative), hashlib.sha256(data).hexdigest()):
                raise ValueError(f'Native server file was modified: {target}')
        for name in ('hl2', 'platform'):
            link = server/name
            source = resources/name
            if link.exists() or link.is_symlink():
                if not link.is_symlink() or link.resolve() != source.resolve():
                    raise ValueError(f'Unexpected SDK engine mount: {link}')
            else:
                link.symlink_to(source, target_is_directory=True)
        # The dedicated SDK depot lacks its x64 launcher and common support
        # libraries. Mount those from the matching installed SDK client.
        binary_folder = server/'bin'
        if binary_folder.is_symlink():
            if binary_folder.resolve() != (engine/'bin').resolve():
                raise ValueError('Unexpected native server binary mount')
            binary_folder.unlink()
        binary_folder.mkdir(exist_ok=True)
        mounts = {p.name: p for p in (engine/'bin').iterdir() if p.name != 'linux64'}
        (binary_folder/'linux64').mkdir(exist_ok=True)
        for name, source in mounts.items():
            target = binary_folder/name
            if not target.exists() and not target.is_symlink():
                target.symlink_to(source, target_is_directory=source.is_dir())
        mounts = {p.name: p for p in (sdk_runtime/'bin/linux64').iterdir()}
        mounts.update({p.name: p for p in (engine/'bin/linux64').iterdir()})
        mounts['libtier0.so'] = engine/'bin/linux64/libtier0_srv.so'
        mounts['libvstdlib.so'] = engine/'bin/linux64/libvstdlib_srv.so'
        for name, source in mounts.items():
            target = binary_folder/'linux64'/name
            if target.exists() or target.is_symlink():
                if not target.is_symlink() or target.resolve() != source.resolve():
                    raise ValueError(f'Unexpected native server library: {target}')
            else:
                target.symlink_to(source, target_is_directory=source.is_dir())
        for relative, data in files.items():
            target = server/relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            record['files'][relative] = hashlib.sha256(data).hexdigest()
        (server/'srcds_linux64').chmod(0o755)
        map_folder = server/'tf/maps'
        map_folder.mkdir(exist_ok=True)
        for source in (client/'tf/maps').glob('*.bsp'):
            target = map_folder/source.name
            if not target.exists() and not target.is_symlink():
                target.symlink_to(source)
        _json_write(manifest_path, record)
        _check_cancel(cancel)
        addons = json.loads(LOCK_FILE.read_text())['addons']
        signature = hashlib.sha256(json.dumps(addons, sort_keys=True).encode()).hexdigest()
        if record.get('addons_signature') != signature or not _runtime_files_intact(server, record):
            for asset in addons:
                if bundled_addons is None:
                    archive = download_asset(asset, state/'downloads', notify, cancel)
                else:
                    archive = bundled_addons/(asset['sha256']+'.tar.gz')
                    if not archive.is_file() or _digest(archive) != asset['sha256']:
                        raise RuntimeError(f'Пакет {asset["name"]} отсутствует или повреждён. Распакуйте полную сборку заново.')
                    notify(f'{asset["name"]}: устанавливаю из архива мода')
                _install_addon(archive, server, record, notify, cancel)
                _json_write(manifest_path, record)
        apply_offline_navbot(server, record, notify)
        record.update(addons_signature=signature, sdk_revision=SDK_REVISION)
        _json_write(manifest_path, record)
        save = Save(state/'profile.sqlite3')
        try:
            install(server, save, client)
        finally:
            save.close()
    return server
