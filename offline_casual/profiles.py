"""Deterministic persistent identities; runtime behavior belongs to NavBot."""
import random

CLASSES = ('scout', 'sniper', 'soldier', 'demoman', 'medic', 'heavyweapons', 'pyro', 'spy', 'engineer')
ARCHETYPES = {
    'scout': [('stock', [13, 23, 0]), ('support', [13, 222, 355])],
    'soldier': [('stock', [18, 10, 6]), ('roamer', [18, 133, 775])],
    'pyro': [('stock', [21, 12, 2]), ('combo', [215, 39, 38]), ('engineer_guard', [21, 12, 153])],
    'demoman': [('stock', [19, 20, 1]), ('demoknight', [405, 131, 132]), ('hybrid', [19, 1099, 132])],
    'heavyweapons': [('stock', [15, 11, 5]), ('support', [424, 42, 239])],
    'engineer': [('stock', [9, 22, 7]), ('battle', [141, 22, 142])],
    'medic': [('stock', [17, 29, 8]), ('support', [305, 29, 304])],
    'sniper': [('stock', [14, 16, 3]), ('jarate', [14, 58, 232])],
    'spy': [('stock', [24, 735, 4, 30]), ('cloak', [61, 735, 649, 60])],
}


def generate_pool(seed: int, size: int = 256) -> list[dict]:
    if not 32 <= size <= 512:
        raise ValueError('Pool size must be 32..512')
    rng = random.Random(seed)
    names = ('Copper', 'Birch', 'Crab', 'Tea', 'Comet', 'Toast', 'Moth', 'Tundra', 'Socks', 'Lemon')
    pool = []
    for i in range(size):
        skill = rng.betavariate(1.8, 2.4)
        level = 1 + int(skill * 149)
        cls = rng.choice(CLASSES)
        options = ARCHETYPES[cls]
        archetype, weapons = options[0] if rng.random() > skill else rng.choice(options)
        pool.append(dict(id=i, name=f'{rng.choice(names)}_{i:03d}', level=level,
                         skill=min(15, int(skill * 16)), preferred_class=cls,
                         archetype=archetype, weapons=weapons,
                         switch_chance=round(0.03 + skill * 0.12, 3),
                         style=rng.choice(('objective', 'social', 'aggressive', 'cautious')),
                         cosmetic_theme='starter' if level < 15 else rng.choice(('plain', 'themed'))))
    return pool


def difficulty_config() -> dict:
    """16 groups for SetSkillLevel. Keys verified in upstream parser/docs."""
    profiles = {}
    for i in range(16):
        s = i / 15
        profiles[f'OC_{i:02d}'] = {
            'skill_level': i, 'game_awareness': round(15 + 70 * s),
            'weapon_skill': round(15 + 70 * s), 'aimspeed': round(150 + 160 * s),
            'fov': 100, 'maxvisionrange': round(1900 + 2100 * s),
            'maxhearingrange': round(500 + 600 * s),
            'minrecognitiontime': f'{0.65 - 0.43 * s:.3f}',
            'predict_projectiles': 'yes' if i >= 5 else 'no',
            'allow_headshots': 'yes' if i >= 4 else 'no',
            'allow_dodging': 'yes' if i >= 6 else 'no',
            'use_physics_pred': 'no', 'aim_tracking_interval': f'{0.35 - 0.25*s:.3f}',
            'aggressiveness': round(20 + 45*s), 'teamwork': round(15 + 65*s),
            'ability_use_interval': f'{0.75 - 0.5*s:.3f}',
            'health_critical_percent': '0.20', 'health_low_percent': f'{0.25+0.2*s:.2f}',
            'numerical_disadvantage_retreat_threshold': round(6-4*s),
            'max_pred_it': 2, 'danger_scan_interval': f'{1.2-0.8*s:.2f}',
            'danger_scan_size': 128, 'enemy_close_range': 200, 'enemy_far_range': 1600,
        }
    return {'BotDifficultyProfiles': profiles}


def pool_config(pool: list[dict]) -> dict:
    return {'OfflineCasualProfiles': {str(p['id']): {
        'name': p['name'], 'level': p['level'], 'skill': p['skill'],
        'class': p['preferred_class'], 'weapons': ','.join(map(str, p['weapons'])),
        'switch_chance': p['switch_chance'], 'archetype': p['archetype'],
    } for p in pool}}
