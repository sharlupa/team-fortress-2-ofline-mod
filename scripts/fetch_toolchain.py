#!/usr/bin/env python3
"""Optional online provisioning. Runtime and subsequent builds work offline."""
import hashlib
import json
import os
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    work = ROOT/'work'; work.mkdir(exist_ok=True)
    destination = work/'toolchain'
    if destination.exists():
        raise ValueError('work/toolchain already exists. Reuse it only if it is SourceMod 1.13; otherwise move it aside before fetching the pinned compiler.')
    if os.name == 'nt':
        sys.path.insert(0, str(ROOT))
        from offline_casual.native_server import WINDOWS_LOCK
        from offline_casual.setup_runtime import download_asset, extract_archive
        entries = json.loads(WINDOWS_LOCK.read_text(encoding='utf-8'))['addons']
        entry = next(entry for entry in entries if entry['name'] == 'sourcemod')
        extract_archive(download_asset(entry, work/'user-data/downloads', print), destination)
        print(destination/'addons/sourcemod/scripting')
        return
    entry = json.loads((ROOT/'dependencies.lock.json').read_text())['sourcemod_toolchain']
    archive = work/('sourcemod-'+entry['sha256']+'.tar.gz')
    if not archive.exists():
        request = urllib.request.Request(entry['url'], headers={'User-Agent': 'TF2OfflineCasual/0.1'})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read(128*1024*1024 + 1)
        if len(data) > 128*1024*1024: raise ValueError('Toolchain archive exceeds limit')
        archive.write_bytes(data)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != entry['sha256']:
        raise ValueError('Toolchain checksum mismatch; archive was not extracted')
    destination.mkdir()
    with tarfile.open(archive) as tar:
        for member in tar.getmembers():
            if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
                raise ValueError('Unsupported member in archive')
            if not (destination/member.name).resolve().is_relative_to(destination.resolve()):
                raise ValueError('Archive member escapes toolchain directory')
        # Manual regular-file extraction also supports Python 3.11 before filter= was added.
        for member in tar.getmembers():
            target = destination/member.name
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                target.chmod(member.mode & 0o755)
    print(destination/'addons/sourcemod/scripting')


if __name__ == '__main__': main()
