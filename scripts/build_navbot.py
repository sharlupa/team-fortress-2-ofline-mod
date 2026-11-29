#!/usr/bin/env python3
"""Build the patched TF2 NavBot extension for Linux or Windows x64."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path('work/navbot-build')
PATCH = Path('third_party/navbot/offline-casual.patch')
OUTPUT = Path('build/navbot-offline')
EXTENSION = 'navbot.ext.2.tf2.so'
SOURCES = {
    'source': ('caxanga334/NavBot', '84c6257f79e74d69ac703cc8bfe2752a75cc94b1'),
    'deps/hl2sdk-tf2': ('alliedmodders/hl2sdk', '53ea9e2aeee29c63b552adbabeaac15be2c1251a'),
    'deps/sourcemod': ('alliedmodders/sourcemod', 'e200734c823e63059bf5eb57a88c366b84d6c467'),
    'deps/metamod-source': ('alliedmodders/metamod-source', 'a78d0292e9682f2821ae6fea95760f83260f0e9b'),
    'deps/ambuild': ('alliedmodders/ambuild', '5b0aa725beef33c9cf6a1b00659a010c3d9120d3'),
}


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def checkout(folder, repository, revision):
    if not (folder/'.git').exists():
        folder.mkdir(parents=True, exist_ok=True)
        run('git', 'init', '-q', str(folder))
        run('git', '-C', str(folder), 'config', 'core.autocrlf', 'false')
        if os.name == 'nt':
            run('git', '-C', str(folder), 'config', 'core.longpaths', 'true')
        run('git', '-C', str(folder), 'remote', 'add', 'origin', f'https://github.com/{repository}.git')
    head = subprocess.run(['git', '-C', str(folder), 'rev-parse', '--verify', 'HEAD'],
                          capture_output=True, text=True)
    if head.returncode:
        run('git', '-C', str(folder), 'fetch', '--depth=1', 'origin', revision)
        run('git', '-C', str(folder), 'checkout', '-q', '--detach', 'FETCH_HEAD')
    actual = subprocess.check_output(['git', '-C', str(folder), 'rev-parse', 'HEAD'], text=True).strip()
    if actual != revision:
        raise ValueError(f'{folder} is at {actual}, expected {revision}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sysroot', type=Path, default=ROOT/'work/native-build/sniper-sdk')
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    windows = os.name == 'nt'
    sysroot = args.sysroot.resolve()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    if not windows and not (sysroot/'usr/bin/g++-14').exists():
        parser.error('Use the Steam Runtime SDK prepared by scripts/build_native.py.')
    for entry, (repository, revision) in SOURCES.items():
        checkout(ROOT/WORK/entry, repository, revision)
    source = ROOT/WORK/'source'
    run('git', '-C', str(source), 'submodule', 'update', '--init', '--depth=1', 'hl2sdk-manifests')
    run('git', '-C', str(ROOT/WORK/'deps/sourcemod'), 'submodule', 'update', '--init', '--depth=1',
        'public/amtl', 'sourcepawn')

    patches = [ROOT/PATCH]
    if windows:
        # Use relative source names so AMBuild's object paths fit MSVC's limit.
        patches.append(ROOT/'third_party/navbot/windows-build.patch')
    check = ['git', '-C', str(source), 'apply']
    patch_data = [path.read_bytes().replace(b'\r\n', b'\n') for path in patches]
    for data in patch_data:
        if subprocess.run([*check, '--reverse', '--check'], input=data, capture_output=True).returncode:
            run(*check, '--check', input=data)
            run(*check, input=data)
    with tempfile.TemporaryDirectory() as directory:
        check_env = {**os.environ, 'GIT_INDEX_FILE': str(Path(directory)/'index')}
        run('git', '-C', str(source), 'read-tree', 'HEAD', env=check_env)
        for data in patch_data:
            run(*check, '--cached', input=data, env=check_env)
        if subprocess.run(['git', '-C', str(source), 'diff', '--quiet', '--'], env=check_env).returncode:
            raise ValueError('The NavBot checkout has extra changes; build from the recorded patch.')

    if windows:
        deps = ROOT/WORK/'deps'
        env = {**os.environ, 'PYTHONPATH': str(deps/'ambuild')}
        build = ROOT/WORK/'windows-x64'
        build.mkdir(parents=True, exist_ok=True)
        run(sys.executable, str(source/'configure.py'), '--sdks=tf2', f'--hl2sdk-root={deps}',
            f'--sm-path={deps / "sourcemod"}', f'--mms-path={deps / "metamod-source"}',
            '--targets=x86_64', '--enable-optimize', cwd=build, env=env)
        run(sys.executable, '-c', 'from ambuild2.run import cli_run; cli_run()', '-j', str(args.jobs),
            cwd=build, env=env)
        package = build/'package'
        if not (package/'addons/sourcemod/extensions/x64/navbot.ext.2.tf2.dll').is_file():
            raise ValueError('NavBot did not produce the TF2 x64 extension.')
        destination = ROOT/OUTPUT
        destination.mkdir(parents=True, exist_ok=True)
        print(shutil.make_archive(str(destination/'navbot-windows'), 'zip', package, 'addons'))
        return

    # Fixed sandbox paths make AMBuild's dependency data independent of the checkout path.
    mount = Path('/tmp/offline-casual')
    build = WORK/'repro'
    (ROOT/build).mkdir(parents=True, exist_ok=True)
    deps = mount/WORK/'deps'
    command = ('bwrap', '--unshare-user', '--ro-bind', str(sysroot), '/', '--dev', '/dev', '--proc', '/proc',
               '--tmpfs', '/tmp', '--bind', str(ROOT), str(mount), '--chdir', str(mount/build),
               '--setenv', 'PYTHONPATH', str(deps/'ambuild'), '--setenv', 'CC', '/usr/bin/gcc-14',
               '--setenv', 'CXX', '/usr/bin/g++-14', '/usr/bin/python3')
    run(*command, str(mount/WORK/'source/configure.py'), '--sdks=tf2', f'--hl2sdk-root={deps}',
        f'--sm-path={deps / "sourcemod"}', f'--mms-path={deps / "metamod-source"}',
        '--targets=x86_64', '--enable-optimize')
    run(*command, '-c', 'from ambuild2.run import cli_run; cli_run()', '-j', str(args.jobs))

    extension = ROOT/build/'package/addons/sourcemod/extensions/x64'/EXTENSION
    destination = ROOT/OUTPUT/EXTENSION
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = destination.with_suffix('.so.tmp')
    shutil.copyfile(extension, stage)
    run('strip', '--strip-debug', str(stage))
    stage.chmod(0o755)
    stage.replace(destination)
    report = {'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
              'patch_sha256': hashlib.sha256(patch_data[0]).hexdigest(),
              'source_revision': SOURCES['source'][1]}
    (destination.parent/'build.json').write_text(json.dumps(report, indent=2)+'\n')
    print(destination)


if __name__ == '__main__':
    main()
