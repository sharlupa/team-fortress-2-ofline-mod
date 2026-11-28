#!/usr/bin/env python3
"""Build the isolated TF2 client/server against Valve's pinned Steam Runtime."""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from patch_native_sdk import patch

ROOT = Path(__file__).resolve().parent.parent


def run(command, **kwargs): subprocess.run([str(p) for p in command], check=True, **kwargs)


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
        run(['git', 'clone', '--filter=blob:none', '--no-checkout', lock['sdk_repository'], sdk])
        run(['git', '-C', sdk, 'checkout', lock['sdk_revision']])
    patch(sdk)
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
