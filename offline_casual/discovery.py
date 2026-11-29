"""Read-only Steam library discovery. Does not read login/session data."""
import os
import re
from pathlib import Path
from .keyvalues import parse


def steam_roots():
    candidates = [Path.home()/'.local/share/Steam', Path.home()/'.steam/steam',
                  Path.home()/'.var/app/com.valvesoftware.Steam/.local/share/Steam']
    if os.name == 'nt':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
                path, _ = winreg.QueryValueEx(key, 'SteamPath')
                if path:
                    candidates.insert(0, Path(path))
        except OSError:
            pass
    for key in ('PROGRAMFILES(X86)', 'PROGRAMFILES'):
        if os.environ.get(key):
            candidates.append(Path(os.environ[key])/'Steam')
    return list(dict.fromkeys(p for p in candidates if p.is_dir()))


def discover(roots=None, *, app_id=440, game_directory='tf'):
    libraries = set()
    warnings = []
    for root in steam_roots() if roots is None else roots:
        root = Path(root)
        libraries.add(root)
        vdf = root/'steamapps/libraryfolders.vdf'
        if vdf.exists():
            try:
                data = parse(vdf.read_text(encoding='utf-8'))['libraryfolders']
                libraries.update(Path(v['path']) for v in data.values() if isinstance(v, dict) and 'path' in v)
            except (ValueError, KeyError, OSError) as error:
                warnings.append(f'{vdf}: {error}')
    installs = []
    for lib in sorted(libraries):
        manifest = lib/f'steamapps/appmanifest_{app_id}.acf'
        if not manifest.exists():
            continue
        try:
            entry = parse(manifest.read_text(encoding='utf-8'))['AppState']
            folder = Path(entry['installdir'])
            if folder.is_absolute() or len(folder.parts) != 1 or folder.name in ('.', '..'):
                raise ValueError('Unsafe installdir in manifest')
            path = lib/'steamapps/common'/folder
            if (path/game_directory).is_dir():
                installs.append(str(path.resolve()))
        except (ValueError, KeyError, OSError) as error:
            warnings.append(f'{manifest}: {error}')
    return {'installs': installs, 'warnings': warnings}


def inspect_profile(tf2: Path):
    tf2 = Path(tf2).resolve()
    values = {}
    config = tf2/'tf/cfg/config.cfg'
    if config.is_file():
        # Only harmless numeric preferences. Never execute cfg or copy secrets.
        allowed = (r'(sensitivity|volume|fov_desired|viewmodel_fov|fps_max|cl_autoreload|'
                   r'tf_training_has_prompted_for_(?:training|offline_practice|forums|options|loadout))')
        for line in config.read_text(encoding='utf-8', errors='replace').splitlines():
            match = re.fullmatch(r'\s*' + allowed + r'\s+"?([0-9]+(?:\.[0-9]+)?)"?\s*', line)
            if match:
                values[match[1]] = float(match[2])
    return {'source': str(tf2), 'settings': values,
            'unavailable': ['Steam inventory', 'Casual rank', 'GC statistics',
                            'Steam loadouts', 'Item acquisition history'],
            'reason': 'No supported authoritative offline export found; a new local profile is used.'}
