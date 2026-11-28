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


def starting_armory():
    """Curated candidates, then validated against the installed native schema.

    Keep the Original and Holy Mackerel: their projectile origin / hit reporting
    differ from stock. Cosmetic-only variants are absent from this source list.
    Spy watches are not in Randomizer's weapon-slot list, so include them here.
    """
    path = Path(__file__).resolve().parent.parent/'third_party/randomizer/weapons.cfg'
    candidates = load_candidates(path)
    candidates.update({'30': 'Invis Watch', '59': 'Dead Ringer', '60': 'Cloak and Dagger'})
    return {'OfflineArmoryCandidates': {'items': {key: '1' for key in sorted(candidates, key=int)}}}
