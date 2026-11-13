"""Generate candidate weapon definitions from the pinned GPL Randomizer config.

This is a candidate catalogue, not a claim of semantic uniqueness or current
game compatibility. The installed schema must validate each item at runtime.
"""
import re
from pathlib import Path
from .keyvalues import parse


def load_candidates(path: Path) -> dict:
    data = parse(Path(path).read_text(encoding='utf-8-sig'), allow_identical_duplicates=True)['Weapons']['AllClass']
    return {key: re.sub(r'(?<!^)(?=[A-Z])', ' ', value.removeprefix('Weapon_'))
            for key, value in data.items() if key.isdecimal()}


def weapon_config(catalog):
    return {'OfflineCasualWeapons': {str(k): {'name': v} for k, v in catalog.items()}}
