#!/usr/bin/env python3
"""Package sources or assemble a Linux or Windows x64 release."""
import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from offline_casual.discovery import discover
from offline_casual.native_client import SDK_REVISION, find_sdk_runtime
from offline_casual.native_server import NAVBOT_OVERRIDE, WINDOWS_LOCK, WINDOWS_NAVBOT
from offline_casual.setup_runtime import LOCK_FILE, _digest, asset_filename, download_asset


def native_bundle_files(args):
    engine = args.dedicated_engine
    sdk = args.sdk_source_path/'game/mod_tf'
    if not (engine/'bin/linux64/engine_srv.so').is_file():
        raise ValueError(f'SDK dedicated engine (244310) is missing from {engine}')
    runtime = args.sdk_runtime or find_sdk_runtime(next(iter(discover()['installs']), ROOT))
    launcher = engine/'srcds_linux64'
    if not launcher.is_file():
        launcher = runtime/'srcds_linux64'

    engine_prefix = Path('work/native-dedicated-engine')
    runtime_prefix = Path('work/native-client-engine')
    files = {engine_prefix/'srcds_linux64': launcher,
             engine_prefix/'thirdpartylegalnotices.txt': engine/'thirdpartylegalnotices.txt',
             runtime_prefix/'hl2_linux64': runtime/'hl2_linux64',
             runtime_prefix/'thirdpartylegalnotices.txt': runtime/'thirdpartylegalnotices.txt',
             runtime_prefix/'hl2/gameinfo.txt': runtime/'hl2/gameinfo.txt'}
    for prefix, source, folders in (
        (engine_prefix, engine, ('bin/linux64',)),
        (runtime_prefix, runtime, ('bin/linux64', 'hl2/resource', 'hl2/scripts',
                                   'platform/admin', 'platform/resource', 'platform/servers', 'platform/vgui')),
    ):
        for folder in folders:
            if not (source/folder).is_dir():
                raise ValueError(f'Missing SDK runtime directory: {source/folder}')
            files.update({prefix/p.relative_to(source): p for p in (source/folder).rglob('*') if p.is_file()})
    for folder in ('hl2', 'platform'):
        files.update({runtime_prefix/p.relative_to(runtime): p for p in (runtime/folder).glob('*.vpk') if p.is_file()})
    for name in ('hl2_misc_dir.vpk', 'hl2_sound_misc_dir.vpk', 'hl2_sound_vo_english_dir.vpk', 'hl2_textures_dir.vpk'):
        if not (runtime/'hl2'/name).is_file():
            raise ValueError(f'Missing SDK asset pack: {runtime/"hl2"/name}')
    for relative in ('steam.inf', 'bin/linux64/client.so', 'bin/linux64/server.so'):
        files[Path('work/native-sdk/game/mod_tf')/relative] = sdk/relative
    if not (ROOT/NAVBOT_OVERRIDE).is_file():
        raise ValueError('Build the patched NavBot before packaging the Linux bundle: scripts/build_navbot.py')
    report = NAVBOT_OVERRIDE.parent/'build.json'
    files[NAVBOT_OVERRIDE] = ROOT/NAVBOT_OVERRIDE
    files[report] = ROOT/report

    for asset in json.loads(LOCK_FILE.read_text())['addons']:
        filename = asset['sha256']+'.tar.gz'
        path = args.addon_cache/filename
        if not path.is_file() or _digest(path) != asset['sha256']:
            raise ValueError(f'Missing or corrupt {asset["name"]} archive in {args.addon_cache}')
        files[Path('work/native-server-addons')/filename] = path
    for path in files.values():
        if not path.is_file():
            raise ValueError(f'Missing native build file: {path}')
    return files


def windows_bundle_files(args):
    sdk = args.sdk_source_path/'game/mod_tf'
    paths = ('steam.inf', 'bin/x64/client.dll', 'bin/x64/server.dll')
    files = {Path('work/native-sdk/game/mod_tf')/relative: sdk/relative for relative in paths}
    files[WINDOWS_NAVBOT] = ROOT/WINDOWS_NAVBOT
    for path in files.values():
        if not path.is_file():
            raise ValueError(f'Missing Windows build file: {path}')
    for asset in json.loads(WINDOWS_LOCK.read_text(encoding='utf-8'))['addons']:
        archive = download_asset(asset, args.addon_cache, lambda _: None)
        files[Path('work/native-server-addons')/asset_filename(asset)] = archive
    return files


def zip_info(relative, mode):
    info = zipfile.ZipInfo('tf2-offline-casual/'+relative.as_posix(), (2026, 11, 13, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o100000 | mode) << 16
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    target = parser.add_mutually_exclusive_group()
    target.add_argument('--with-native-server', action='store_true', help='include the prepared Linux SDK server and mod binaries')
    target.add_argument('--windows', action='store_true', help='include Windows x64 mod DLLs and server addons')
    parser.add_argument('--dedicated-engine', type=Path, default=ROOT/'work/native-dedicated-engine')
    parser.add_argument('--sdk-source', dest='sdk_source_path', type=Path, default=ROOT/'work/native-sdk')
    parser.add_argument('--sdk-runtime', type=Path, help='installed x64 SDK Base to include in the archive')
    parser.add_argument('--addon-cache', type=Path, default=ROOT/'work/user-data/downloads')
    args = parser.parse_args()
    if not (ROOT/'build/offline_casual.smx').exists():
        parser.error('Compile the plugin before creating a release bundle')
    directories = ['offline_casual', 'sourcemod', 'third_party', 'native_client', 'scripts', 'tests', 'docs', 'configs', '.github']
    paths = [ROOT/name for name in ('README.md', 'LICENSE', 'THIRD_PARTY.md', 'dependencies.lock.json',
                                  'pyproject.toml', '.gitignore', 'launch.sh', 'launch.bat',
                                  'build/offline_casual.smx', 'build/build-report.json')]
    for name in directories:
        paths.extend(p for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
    files = {path.relative_to(ROOT): path for path in paths}
    if args.with_native_server or args.windows:
        try:
            files.update(windows_bundle_files(args) if args.windows else native_bundle_files(args))
        except (ValueError, RuntimeError) as error:
            parser.error(str(error))
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.destination, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for relative, path in sorted(files.items()):
            mode = 0o755 if path.suffix == '.sh' or relative.name in ('srcds_linux64', 'hl2_linux64') else 0o644
            info = zip_info(relative, mode)
            info.file_size = path.stat().st_size
            with path.open('rb') as source, archive.open(info, 'w') as output:
                shutil.copyfileobj(source, output)
        if args.with_native_server or args.windows:
            manifest = {'platform': 'windows-x86_64' if args.windows else 'linux-x86_64',
                        'client_app': 243750, 'dedicated_app': 243750 if args.windows else 244310,
                        'sdk_revision': SDK_REVISION}
            archive.writestr(zip_info(Path('work/native-bundle.json'), 0o644), json.dumps(manifest, indent=2)+'\n')
        if args.with_native_server:
            archive.writestr(zip_info(Path('work/native-client-engine/steam_appid.txt'), 0o644), '243750\n')
    digest = _digest(args.destination)
    print(f'{digest}  {args.destination.name}')


if __name__ == '__main__': main()
