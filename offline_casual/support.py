"""Small opt-in diagnostics. Never reads cfg, Steam userdata or game binaries."""
from pathlib import Path
import hashlib
import json
from datetime import datetime, timezone

KNOWN_FILES = ('tf', 'srcds_run_64', 'srcds_run', 'srcds_linux64', 'srcds.exe', 'srcds_win64.exe',
               'tf_linux64', 'tf_win64.exe', 'tf.exe')
VERSION_KEYS = {'PatchVersion', 'ClientVersion', 'ServerVersion', 'ProductName', 'appID'}


def inspect_installation(path):
    if path is None:
        return {'selected': False}
    root = Path(path).expanduser().resolve()
    if root.name == 'tf' and root.is_dir():
        root = root.parent
    info = {'path': str(root), 'exists': root.is_dir(),
            'found': [name for name in KNOWN_FILES if (root/name).exists()]}
    info['steam_version'] = {}
    version = root/'tf/steam.inf'
    if version.is_file() and version.stat().st_size <= 16384:
        for line in version.read_text(encoding='utf-8', errors='replace').splitlines():
            key, separator, value = line.partition('=')
            if separator and key.strip() in VERSION_KEYS:
                info['steam_version'][key.strip()] = value.strip()
    addons = root/'tf/addons'
    info['addons_present'] = {name: (addons/name).exists()
                              for name in ('metamod.vdf', 'metamod', 'sourcemod')}
    extension_dir = addons/'sourcemod/extensions'
    info['navbot_binaries'] = sorted(p.relative_to(extension_dir).as_posix()
                                    for p in extension_dir.glob('**/navbot*') if p.is_file()) if extension_dir.is_dir() else []
    return info


def support_report(tf2=None, server=None):
    return {'schema_version': 1, 'tf2': inspect_installation(tf2),
            'server': inspect_installation(server),
            'contents': 'Only selected paths, expected filenames, addon presence and whitelisted steam.inf version fields. No cfg, userdata, inventory or binaries.'}


def cache_tf2_data(tf2, destination):
    """Copy available installed data, retaining provenance; never invent prices."""
    root = Path(tf2).expanduser().resolve()
    if root.name == 'tf' and root.is_dir():
        root = root.parent
    if not (root/'tf').is_dir():
        raise ValueError('Укажите корень установленной TF2, содержащий папку tf')
    destination = Path(destination).expanduser().resolve()
    if destination == root or destination.is_relative_to(root) or root.is_relative_to(destination):
        raise ValueError('Кэш должен находиться отдельно от каталога игры')
    destination.mkdir(parents=True, exist_ok=True)
    version = inspect_installation(root)['steam_version']
    manifest = {'schema_version': 1, 'captured_at_utc': datetime.now(timezone.utc).isoformat(),
                'installed_version': version, 'live_store_data': False,
                'note': 'Installed file snapshots only. Official store availability/prices may require an online GC response and are not certified current by this cache.',
                'files': {}, 'missing': []}
    for relative in ('tf/scripts/items/items_game.txt', 'tf/scripts/items/unencrypted/store.txt'):
        source = root/relative
        if not source.is_file():
            manifest['missing'].append(relative)
            continue
        if not source.resolve().is_relative_to(root) or source.stat().st_size > 64*1024*1024:
            raise ValueError(f'Недопустимый файл данных: {relative}')
        data = source.read_bytes()
        name = source.name
        digest = hashlib.sha256(data).hexdigest()
        # Content-addressed names prevent overwriting an earlier snapshot.
        cached_name = digest[:16]+'-'+name
        output = destination/cached_name
        if output.exists():
            if output.is_symlink() or output.read_bytes() != data:
                raise ValueError('Existing cache file does not match its content hash')
        else:
            with output.open('xb') as stream:
                stream.write(data)
        manifest['files'][name] = {'file': cached_name, 'sha256': digest, 'bytes': len(data),
                                  'source': relative, 'freshness': 'installed snapshot; live freshness unknown'}
    manifest_path = destination/('snapshot-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.json')
    with manifest_path.open('x', encoding='utf-8') as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    return dict(manifest, manifest_path=str(manifest_path))
