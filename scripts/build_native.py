#!/usr/bin/env python3
"""Build the isolated TF2 client/server for Linux or Windows x64."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from patch_native_sdk import patch

ROOT = Path(__file__).resolve().parent.parent


def run(command, **kwargs): subprocess.run([str(p) for p in command], check=True, **kwargs)


def build_windows(sdk, jobs):
    msbuild = shutil.which('MSBuild.exe')
    if not msbuild:
        installer = Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'))
        vswhere = installer/'Microsoft Visual Studio/Installer/vswhere.exe'
        if vswhere.is_file():
            msbuild = subprocess.check_output([
                str(vswhere), '-latest', '-products', '*', '-version', '[17.0,18.0)',
                '-requires', 'Microsoft.Component.MSBuild', 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                '-find', r'MSBuild\Current\Bin\amd64\MSBuild.exe',
            ], encoding='utf-8').strip()
    if not msbuild:
        raise ValueError('Install Visual Studio 2022 C++ Build Tools and the Windows SDK.')
    source = sdk/'src'
    solution = 'offline_casual_windows.sln'
    run([source/'devtools/bin/vpc.exe', '/tf', '/win64', '/2022', '/define:SOURCESDK',
         '+game', '-launcher_main', '/mksln', solution], cwd=source)
    env = {**os.environ, 'PATH': str(Path(sys.executable).parent)+os.pathsep+os.environ.get('PATH', '')}
    run([msbuild, solution, '/p:Configuration=Release', '/p:Platform=win64',
         '/p:PreferredToolArchitecture=x64', f'/m:{jobs}', '/v:minimal'], cwd=source, env=env)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--sdk', type=Path, default=ROOT/'work/native-sdk')
    parser.add_argument('--sysroot', type=Path, default=ROOT/'work/native-build/sniper-sdk')
    parser.add_argument('--jobs', type=int, default=3)
    args = parser.parse_args()
    if args.jobs < 1: parser.error('--jobs must be positive')
    lock = json.loads((ROOT/'native_client/toolchain.json').read_text())
    sdk, sysroot = args.sdk.resolve(), args.sysroot.resolve()
    if not sdk.exists():
        sdk.parent.mkdir(parents=True, exist_ok=True)
        run(['git', '-c', 'core.longpaths=true', 'clone', '--filter=blob:none', '--no-checkout',
             lock['sdk_repository'], sdk])
        if os.name == 'nt':
            run(['git', '-C', sdk, 'config', 'core.longpaths', 'true'])
        run(['git', '-C', sdk, 'checkout', lock['sdk_revision']])
    patch(sdk)
    if os.name == 'nt':
        build_windows(sdk, args.jobs)
        outputs = sdk/'game/mod_tf/bin/x64'
        report = {'sdk_revision': lock['sdk_revision'], 'files': {
            name: hashlib.sha256((outputs/name).read_bytes()).hexdigest()
            for name in ('client.dll', 'server.dll')}}
        report_path = ROOT/'work/native-build/build-report-windows.json'
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        print('Native client/server ready:', outputs)
        return
    if not shutil.which('bwrap'):
        parser.error('Install bubblewrap (bwrap). It runs the official Steam Runtime SDK without root.')
    marker = sysroot/'.offline-casual-sdk-sha256'
    entry = lock['steam_runtime_sdk']
    if not marker.exists() or marker.read_text().strip() != entry['sha256']:
        build = ROOT/'work/native-build'
        build.mkdir(parents=True, exist_ok=True)
        archive = build/'com.valvesoftware.SteamRuntime.Sdk-amd64,i386-sniper-sysroot.tar.gz'
        def valid_archive():
            if not archive.exists(): return False
            with archive.open('rb') as stream:
                return hashlib.file_digest(stream, 'sha256').hexdigest() == entry['sha256']
        if not valid_archive():
            run(['curl', '--http1.1', '--fail', '--location', '--retry', '5', '--retry-all-errors',
                 '--continue-at', '-', '--output', archive, entry['url']])
        with archive.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != entry['sha256']:
                raise ValueError('Steam Runtime SDK checksum mismatch')
        sysroot.mkdir(parents=True, exist_ok=True)
        run(['tar', '-xzf', archive, '-C', sysroot, '--no-same-owner'])
        marker.write_text(entry['sha256']+'\n')
    (sysroot/'my_mod').mkdir(exist_ok=True)
    command = ('set -e; devtools/bin/vpc /tf /linux64 /ninja /define:SOURCESDK +everything /mksln native_tf_all; '
               f'ninja -f native_tf_all.ninja -j{args.jobs}')
    run(['bwrap', '--unshare-user', '--bind', sysroot, '/', '--dev', '/dev', '--proc', '/proc',
         '--bind', sdk, '/my_mod', '--chdir', '/my_mod/src', '/usr/bin/env',
         'PATH=/usr/bin:/bin:/usr/sbin:/sbin', 'HOME=/tmp', 'VPC_NINJA_BUILD_MODE=release',
         'bash', '-c', command])
    report = {'sdk_revision': lock['sdk_revision'], 'steam_runtime_sdk': lock['steam_runtime_sdk'], 'files': {}}
    for name in ('client.so', 'server.so'):
        output = sdk/'game/mod_tf/bin/linux64'/name
        run(['strip', '--strip-debug', output])
        with output.open('rb') as stream:
            report['files'][name] = hashlib.file_digest(stream, 'sha256').hexdigest()
    (ROOT/'work/native-build/build-report.json').write_text(json.dumps(report, indent=2)+'\n')
    print('Native client/server ready:', sdk/'game/mod_tf/bin/linux64')


if __name__ == '__main__': main()
