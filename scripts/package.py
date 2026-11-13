#!/usr/bin/env python3
"""Create a reproducible source + own SMX bundle. Never include saves or game files."""
import argparse
import hashlib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    if not (ROOT/'build/offline_casual.smx').exists():
        parser.error('Compile the plugin before creating a release bundle')
    directories = ['offline_casual', 'sourcemod', 'third_party', 'scripts', 'tests', 'docs', 'configs', '.github']
    paths = [ROOT/name for name in ('README.md', 'LICENSE', 'THIRD_PARTY.md', 'dependencies.lock.json',
                                  'pyproject.toml', '.gitignore', 'launch.sh', 'launch.bat',
                                  'build/offline_casual.smx', 'build/build-report.json')]
    for name in directories:
        paths.extend(p for p in (ROOT/name).rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc')
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.destination, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(paths):
            info = zipfile.ZipInfo('tf2-offline-casual/'+path.relative_to(ROOT).as_posix(), (2026, 11, 13, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o755 if path.suffix == '.sh' else 0o644) << 16
            archive.writestr(info, path.read_bytes())
    digest = hashlib.sha256(args.destination.read_bytes()).hexdigest()
    print(f'{digest}  {args.destination.name}')


if __name__ == '__main__': main()
