#!/usr/bin/env python3
"""Offline build against supplied SourceMod compiler and vendored API headers."""
import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--scripting', type=Path, required=True,
                        help='SourceMod 1.12 scripting directory containing spcomp64 and include/')
    args = parser.parse_args()
    compiler = args.scripting/('spcomp64.exe' if (args.scripting/'spcomp64.exe').exists() else 'spcomp64')
    if not compiler.exists():
        compiler = args.scripting/'spcomp.exe'
    if not compiler.exists():
        parser.error('SourcePawn compiler not found')
    (ROOT/'build').mkdir(exist_ok=True)
    # Canonical include paths keep toolchain installation paths out of SMX debug data.
    includes = ROOT/'build/sourcemod-include'
    if includes.exists():
        shutil.rmtree(includes)
    shutil.copytree(args.scripting/'include', includes)
    command = [str(compiler.resolve()), 'sourcemod/scripting/offline_casual.sp',
               '-ibuild/sourcemod-include',
               '-ithird_party/navbot/include', '-ithird_party/tf_econ_data/include',
               '-obuild/offline_casual.smx', '-E']
    subprocess.run(command, cwd=ROOT, check=True)
    result = {'compiler_sha256': hashlib.sha256(compiler.read_bytes()).hexdigest(),
              'plugin_sha256': hashlib.sha256((ROOT/'build/offline_casual.smx').read_bytes()).hexdigest(),
              'command': [compiler.name, *command[1:]]}
    (ROOT/'build/build-report.json').write_text(json.dumps(result, indent=2)+'\n')


if __name__ == '__main__':
    main()
