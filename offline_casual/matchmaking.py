"""Local map selection. The public observations are proxies, not Valve odds."""
import json
import math
import random
from pathlib import Path
from .session import valid_map

POPULARITY = Path(__file__).parent/'data/map-popularity.json'


def map_weights(selected, installed, observations=None):
    observations = observations if observations is not None else json.loads(POPULARITY.read_text())['maps']
    allowed = set(installed)
    result = {}
    for name in selected:
        valid_map(name)
        if name in allowed:
            peak = observations.get(name, {}).get('peak_players', 0)
            # A small, capped boost prevents old records from excluding other maps.
            result[name] = 1.0 + min(4.0, math.sqrt(max(0, peak) / 400.0))
    if not result:
        raise ValueError('Среди отмеченных карт нет установленных на локальном сервере. Выберите другие карты.')
    return result


def choose_map(selected, installed, rng=None, observations=None):
    weights = map_weights(selected, installed, observations)
    return (rng or random.SystemRandom()).choices(list(weights), weights=list(weights.values()), k=1)[0]
