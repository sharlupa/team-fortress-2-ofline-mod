"""Deterministic persistent identities; runtime behavior belongs to NavBot."""
import json
import random
import re
from pathlib import Path

BOT_POOL_SIZE = 512
LEGACY_NAME = re.compile(r'(?:Copper|Birch|Crab|Tea|Comet|Toast|Moth|Tundra|Socks|Lemon)_(\d{3})\Z')
CLASSES = ('scout', 'sniper', 'soldier', 'demoman', 'medic', 'heavyweapons', 'pyro', 'spy', 'engineer')
ARCHETYPES = {
    # Roles, not uniformly random weapons. Sources and AI limits: docs/BOT_KITS.ru.md.
    # Keep existing names/tuples: saved virtual players retain their preferred kit.
    'scout': [('stock', [13, 23, 0]), ('support', [13, 222, 355]),
              ('duelist', [13, 773, 325]), ('mobility', [448, 449, 450]),
              ('close_pressure', [45, 23, 648]), ('midrange', [220, 812, 648]),
              ('flank', [1103, 449, 221]),
            ('milk_flanker', [1103, 222, 221]), ('milk_duelist', [13, 222, 648]),
            ('short_range', [45, 449, 648]), ('pistol_mobility', [448, 23, 450]),
            ('winger_runner', [220, 449, 450]), ('guillotine_pressure', [45, 812, 0])],
    'soldier': [('stock', [18, 10, 6]), ('roamer', [18, 133, 775]),
                ('pocket', [18, 10, 447]), ('banner', [18, 129, 775]),
                ('battalion', [18, 226, 447]), ('sustain', [228, 354, 775]),
                ('direct_hit', [127, 10, 775]), ('gardener', [18, 133, 416]),
            ('roamer_pocket', [18, 133, 447]), ('banner_precision', [127, 129, 775]),
            ('black_box_pocket', [228, 10, 447]), ('concheror_stock', [18, 354, 6]),
            ('black_box_battalion', [228, 226, 775]), ('gunboats_precision', [127, 133, 6])],
    'pyro': [('stock', [21, 12, 2]), ('combo', [215, 39, 38]), ('engineer_guard', [21, 12, 153]),
             ('backburner', [40, 12, 326]), ('phlog', [594, 740, 326]),
             ('dragon', [1178, 12, 214]), ('flare_pressure', [21, 351, 214]),
            ('flare_rotator', [215, 351, 214]), ('flare_guard', [21, 39, 153]),
            ('dragon_flare', [1178, 351, 214]), ('backburner_flare', [40, 39, 326]),
            ('shotgun_combo', [215, 12, 38]), ('flare_disruptor', [21, 39, 214])],
    'demoman': [('stock', [19, 20, 1]), ('demoknight', [405, 131, 132]), ('hybrid', [19, 1099, 132]),
                ('iron_bomber', [1151, 20, 1]), ('trapper', [19, 130, 154]),
                ('tide_knight', [608, 1099, 327]), ('explosive_hybrid', [1151, 406, 357]),
            ('eyelander_targe', [405, 131, 327]), ('targe_hybrid', [19, 131, 132]),
            ('tide_eyelander', [405, 1099, 132]), ('iron_trapper', [1151, 130, 154]),
            ('charge_iron', [1151, 131, 357]), ('pill_trapper', [608, 130, 1])],
    'heavyweapons': [('stock', [15, 11, 5]), ('support', [424, 42, 239]),
                     ('sustain', [15, 42, 239]), ('ambush', [424, 159, 239]),
                     ('defense', [312, 11, 239]), ('slow', [41, 11, 426]),
                     ('brawler', [15, 425, 43]),
            ('brass_rations', [312, 42, 239]), ('natascha_sandvich', [41, 42, 239]),
            ('tomislav_brawler', [424, 11, 43]), ('chocolate_watch', [312, 159, 426]),
            ('mobile_chocolate', [15, 159, 239]), ('brass_brawler', [312, 425, 43])],
    'engineer': [('stock', [9, 22, 7]), ('battle', [141, 22, 142]),
                 ('building_support', [997, 140, 329]), ('metal', [527, 22, 7]),
                 ('teleporter', [9, 22, 589]), ('projectile_guard', [9, 528, 329]),
                 ('revenge', [141, 140, 155]),
            ('frontier_guard', [141, 528, 329]), ('rescue_teleporter', [997, 22, 589]),
            ('battle_laser', [141, 140, 142]), ('metal_pistol', [527, 22, 155]),
            ('teleporter_guard', [9, 528, 589]), ('battle_short_circuit', [9, 528, 142])],
    'medic': [('stock', [17, 29, 8]), ('support', [305, 29, 304]),
              ('kritz', [305, 35, 37]), ('quickfix', [305, 411, 304]),
              ('vaccinator', [305, 998, 37]), ('survival', [36, 29, 37]),
              ('mobile', [412, 411, 304]),
            ('stock_kritz', [17, 35, 37]), ('vacc_bonesaw', [305, 998, 8]),
            ('quickfix_bonesaw', [17, 411, 8]), ('kritz_mobile', [412, 35, 304]),
            ('stock_crossbow', [305, 29, 37]), ('vacc_mobile', [412, 998, 37])],
    'sniper': [('stock', [14, 16, 3]), ('jarate', [14, 58, 232]),
               ('huntsman', [56, 16, 3]), ('bushman', [14, 231, 171]),
               ('machina', [526, 16, 232]), ('bazaar', [402, 57, 232]),
               ('classic', [1098, 58, 3]),
            ('classic_jarate', [1098, 58, 232]), ('huntsman_razorback', [56, 57, 3]),
            ('bazaar_jarate', [402, 58, 232]), ('machina_razorback', [526, 57, 3]),
            ('jarate_shiv', [14, 58, 171]), ('huntsman_smg', [56, 16, 171])],
    'spy': [('stock', [24, 735, 4, 30]), ('cloak', [61, 735, 649, 60]),
            ('feign', [224, 735, 4, 59]), ('kunai', [525, 735, 356, 59]),
            ('trickster', [224, 735, 461, 30]), ('marksman', [61, 735, 4, 30]),
            ('infiltrator', [224, 735, 225, 60]),
            ('ambassador_cloak', [61, 735, 4, 30]), ('diamondback_classic', [525, 735, 4, 30]),
            ('enforcer_feign', [460, 735, 4, 59]), ('kunai_cloak', [24, 735, 356, 30]),
            ('silent_enforcer', [460, 735, 225, 60]), ('feign_knife', [224, 735, 225, 59])],
}

# Additional combinations reuse weapons already supported in each role's slot.
for role, kits in {
    'scout': [('soda_milk', [448, 222, 450]), ('force_winger', [45, 449, 355]),
              ('shortstop_milk', [220, 222, 325]), ('babyface_pistol', [1103, 23, 648])],
    'soldier': [('precision_concheror', [127, 354, 447]), ('black_box_roamer', [228, 133, 6]),
                ('precision_battalion', [127, 226, 6]), ('black_box_banner', [228, 129, 447])],
    'pyro': [('degreaser_guard', [215, 12, 153]), ('backburner_det', [40, 351, 214]),
             ('phlog_shotgun', [594, 12, 326]), ('dragon_shotgun_guard', [1178, 12, 153])],
    'demoman': [('tide_trapper', [608, 20, 154]), ('iron_hybrid', [1151, 1099, 132]),
                ('quickie_pressure', [19, 1150, 1]), ('iron_quickie', [1151, 1150, 357])],
    'heavyweapons': [('tomislav_rations', [424, 42, 426]), ('natascha_chocolate', [41, 159, 239]),
                     ('natascha_brawler', [41, 425, 43]), ('brass_steel', [312, 11, 426])],
    'engineer': [('rescue_guard', [997, 528, 7]), ('metal_wrangler', [527, 140, 329]),
                 ('frontier_teleporter', [141, 22, 589]), ('rescue_wrangler', [997, 140, 7])],
    'medic': [('blutsauger_vacc', [36, 998, 304]), ('overdose_kritz', [412, 35, 8]),
              ('crossbow_quickfix', [305, 411, 37]), ('blutsauger_stock', [36, 29, 304])],
    'sniper': [('huntsman_jarate', [56, 58, 171]), ('classic_razorback', [1098, 57, 3]),
               ('bazaar_smg', [402, 16, 232]), ('machina_jarate', [526, 58, 171])],
    'spy': [('diamondback_kunai', [525, 735, 356, 30]), ('ambassador_feign', [61, 735, 4, 59]),
            ('stock_spycycle', [24, 735, 649, 30]), ('enforcer_quiet', [460, 735, 225, 30])],
}.items():
    ARCHETYPES[role].extend(kits)


def skill_kits(role, skill):
    # Keep the old Spy alias readable for existing saves without weighting it twice.
    return [entry for entry in ARCHETYPES[role] if entry[0] != 'ambassador_cloak'
            and (entry[0] != 'gardener' or skill >= 8)]


def kit_catalog():
    """Export the same catalogue used for selection for native schema checks."""
    return {'OfflineBotKitCatalog': {str(i): {
        name: {'weapons': ','.join(map(str, weapons))} for name, weapons in ARCHETYPES[role]
    } for i, role in enumerate(CLASSES, 1)}}


def bot_names(seed):
    names = json.loads((Path(__file__).parent/'data/bot-names.json').read_text(encoding='utf-8'))
    rng = random.Random(seed ^ 0xB07A)
    handles = names['handles'][:]
    combinations = [(first, last) for first in names['prefixes'] for last in names['suffixes']]
    rng.shuffle(handles)
    rng.shuffle(combinations)
    used = {handle.casefold() for handle in handles}
    for index, (first, last) in enumerate(combinations):
        if index < len(handles):
            handle = handles[index]
            yield handle
        for pattern in rng.sample(('{}{}', '{} {}', '{}_{}', '{}.{}', '{}-{}'), 2):
            handle = pattern.format(first, last)
            if index % 5 == 0:
                handle = handle.title()
            key = handle.casefold()
            if key in used or len(handle.encode('utf-8')) > 31:
                continue
            used.add(key)
            yield handle


def legacy_bot_name(profile):
    matched = LEGACY_NAME.fullmatch(profile['name'])
    return matched is not None and int(matched[1]) == profile['id']


def generate_pool(seed: int, size: int = BOT_POOL_SIZE) -> list[dict]:
    if not 32 <= size <= 512:
        raise ValueError('Pool size must be 32..512')
    rng = random.Random(seed)
    names = bot_names(seed)
    pool = []
    for i in range(size):
        skill = rng.betavariate(1.8, 2.4)
        level = 1 + int(skill * 149)
        cls = rng.choice(CLASSES)
        bot_skill = min(15, int(skill * 16))
        options = skill_kits(cls, bot_skill)
        archetype, weapons = options[0] if rng.random() > skill else rng.choice(options)
        pool.append(dict(id=i, name=next(names), level=level,
                         skill=bot_skill, preferred_class=cls,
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
            'skill_level': i, 'game_awareness': round(5 + 90 * s),
            'weapon_skill': round(5 + 90 * s), 'aimspeed': round(65 + 420 * s),
            'fov': round(75 + 35 * s), 'maxvisionrange': round(1350 + 2650 * s),
            'maxhearingrange': round(450 + 650 * s),
            'minrecognitiontime': f'{1.0 - 0.8 * s:.3f}',
            'predict_projectiles': 'yes' if i >= 8 else 'no',
            'allow_headshots': 'yes' if i >= 7 else 'no',
            'allow_dodging': 'yes' if i >= 9 else 'no',
            'use_physics_pred': 'no', 'aim_tracking_interval': f'{0.62 - 0.54*s:.3f}',
            'aggressiveness': round(20 + 45*s), 'teamwork': round(8 + 79*s),
            'ability_use_interval': f'{1.35 - 1.08*s:.3f}',
            'health_critical_percent': '0.20', 'health_low_percent': f'{0.25+0.2*s:.2f}',
            'numerical_disadvantage_retreat_threshold': round(6-4*s),
            'max_pred_it': 2, 'danger_scan_interval': f'{1.2-0.8*s:.2f}',
            'danger_scan_size': 128, 'enemy_close_range': 200, 'enemy_far_range': 1600,
        }
    return {'BotDifficultyProfiles': profiles}


def pool_config(pool: list[dict], *, use_player_names=False, rare_spy=None) -> dict:
    match_names = {}
    reserved = {profile['name'].casefold() for profile in pool}
    if rare_spy is not None:
        name = rare_spy.get('name')
        chance = rare_spy.get('chance_per_10000')
        if (not isinstance(name, str) or not name.strip() or name != name.strip()
                or len(name.encode('utf-8')) > 31
                or any(ord(c) < 32 or c in '"\\\x7f' for c in name)):
            raise ValueError('configs/rare-spy.json: name must be 1–31 bytes with no quotes or control characters')
        if name.casefold() in reserved:
            raise ValueError('configs/rare-spy.json: name is already used by another bot')
        if type(chance) is not int or not 0 <= chance <= 10000:
            raise ValueError('configs/rare-spy.json: chance_per_10000 must be an integer from 0 to 10000')
        reserved.add(name.casefold())
    if use_player_names:
        handles = json.loads((Path(__file__).parent/'data/match-handles.json').read_text(encoding='utf-8'))
        for profile in pool:
            bot_id = profile['id']
            if bot_id >= len(handles) or bot_id % 8 == 0:
                continue
            handle = handles[bot_id]
            if handle.casefold() not in reserved:
                match_names[bot_id] = handle
                reserved.add(handle.casefold())

    profiles = {}
    for profile in pool:
        role = profile['preferred_class']
        loadouts = class_loadouts(profile)
        preferred = loadouts[str(CLASSES.index(role) + 1)]
        profiles[str(profile['id'])] = {
            'name': match_names.get(profile['id'], profile['name']),
            'level': profile['level'], 'skill': profile['skill'],
            'class': role, 'switch_chance': profile['switch_chance'],
            'style': profile.get('style', 'objective'),
            'cosmetic_theme': profile.get('cosmetic_theme', 'plain'),
            'loadouts': loadouts, **preferred,
        }
    if rare_spy is not None:
        loadout = {'archetype': 'rare_spy', 'weapons': '61,735,1071,59'}
        profiles['rare_spy'] = {
            'name': name, 'level': 150, 'skill': 15, 'class': 'spy',
            'switch_chance': 0, 'style': 'aggressive', 'chance_per_10000': chance,
            'loadouts': {'8': loadout}, **loadout,
        }
    return {'OfflineCasualProfiles': profiles}


def class_loadouts(profile):
    """Stable compatible kits for every class, including after a class switch."""
    result = {}
    for class_id, role in enumerate(CLASSES, 1):
        rng = random.Random(profile['id'] * 104729 + class_id * 7919)
        choices = skill_kits(role, profile['skill'])
        chance = 0.32 + 0.56 * profile['skill'] / 15
        if role == profile['preferred_class']:
            archetype, weapons = profile['archetype'], profile['weapons']
            if archetype == 'stock' and list(weapons) == choices[0][1] and rng.random() < chance:
                archetype, weapons = rng.choice(choices[1:])
        else:
            archetype, weapons = rng.choice(choices[1:]) if rng.random() < chance else choices[0]
        result[str(class_id)] = {'archetype': archetype, 'weapons': ','.join(map(str, weapons))}
    return result
