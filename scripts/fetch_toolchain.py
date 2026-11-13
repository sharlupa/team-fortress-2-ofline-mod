#!/usr/bin/env python3
"""Optional online provisioning. Runtime and subsequent builds work offline."""
import hashlib
import json
import shutil
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    entry = json.loads((ROOT/'dependencies.lock.json').read_text())['sourcemod_toolchain']
    work = ROOT/'work'; work.mkdir(exist_ok=True)
    archive = work/('sourcemod-'+entry['sha256']+'.tar.gz')
    if not archive.exists():
        request = urllib.request.Request(entry['url'], headers={'User-Agent': 'TF2OfflineCasual/0.1'})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read(128*1024*1024 + 1)
        if len(data) > 128*1024*1024: raise ValueError('Toolchain archive exceeds limit')
        archive.write_bytes(data)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != entry['sha256']:
        raise ValueError('Toolchain checksum mismatch; archive was not extracted')
    destination = work/'toolchain'
    if destination.exists():
        raise ValueError('work/toolchain already exists. Reuse it only if it is SourceMod 1.13; otherwise move it aside before fetching the pinned compiler.')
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
