#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Verify stable bot cosmetics, class changes and regeneration on an isolated server."""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from offline_casual.keyvalues import parse
from offline_casual.lifecycle import stop_server
from offline_casual.native_server import prepare_native_server
from offline_casual.profiles import ARCHETYPES, generate_pool, class_loadouts, pool_config
from offline_casual.session import launch, plan, clear_lock
from offline_casual.storage import Save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tf2', type=Path, required=True)
    parser.add_argument('--starter', action='store_true', help='Exercise novice free cosmetics instead of themed outfits')
    parser.add_argument('--rare', action='store_true', help='Choose deterministic identities eligible for a rare Scout hat')
    parser.add_argument('--port', type=int, default=27019)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be 1024..65535')
    client = args.tf2.expanduser().resolve()
    if not (client/'tf/tf2_misc_dir.vpk').is_file():
        parser.error('--tf2 must point to the installed TF2 root containing tf/tf2_misc_dir.vpk')
    state = ROOT/'work/runtime-checks/bot-cosmetics'
    if state.is_symlink() or not state.resolve().is_relative_to((ROOT/'work').resolve()):
        parser.error('Unexpected test save path')
    state.mkdir(parents=True, exist_ok=True)
    evidence = state/('starter' if args.starter else 'rare' if args.rare else 'themed')
    evidence.mkdir(exist_ok=True)
    cache = state/'downloads'; cache.mkdir(exist_ok=True)
    for source in (ROOT/'work/user-data/downloads').glob('*.tar.gz'):
        target = cache/source.name
        if not target.exists():
            try: os.link(source, target)
            except OSError: shutil.copy2(source, target)
    compiler = ROOT/'work/toolchain/addons/sourcemod/scripting/spcomp64'
    if not compiler.is_file():
        parser.error('Fetch the SourceMod 1.13 toolchain first')
    fixture = state/'cosmetics_fixture.smx'
    subprocess.run([str(compiler), str(ROOT/'tests/runtime/cosmetics_fixture.sp'),
                    '-i'+str(compiler.parent/'include'), '-i'+str(ROOT/'third_party/navbot/include'),
                    '-o'+str(fixture), '-E'], check=True)
    save = Save(state/'profile.sqlite3')
    try:
        pool = generate_pool(440, 32)
        if args.rare:
            def mix(value):
                value = (value ^ (value >> 16))*0x7feb352d & 0xffffffff
                value = (value ^ (value >> 15))*0x846ca68b & 0xffffffff
                return value ^ (value >> 16)
            identities = []
            for identity in range(100000):
                seed = 2166136261
                for char in str(identity): seed = (seed ^ ord(char))*16777619 & 0xffffffff
                seed = mix(seed ^ 7919)
                if seed % 100 >= 15 and mix(seed ^ 0xa7139) % 1000 < 20: identities.append(identity)
                if len(identities) == 32: break
            for profile, identity in zip(pool, identities): profile['id'] = identity
        for profile in pool:
            profile.update(name=f'OutfitProbe_{profile["id"]:02d}', level=120, skill=15,
                           cosmetic_theme='themed', switch_chance=0.0)
            if args.starter: profile.update(level=1, skill=0, cosmetic_theme='starter')
        with save.db:
            save.db.execute('DELETE FROM bot_profiles')
            save.db.executemany('INSERT INTO bot_profiles VALUES(?,?)',
                               [(p['id'], json.dumps(p)) for p in pool])
    finally:
        save.close()
    server = state/'server'
    with patch('offline_casual.session.pool_config', side_effect=lambda pool, **_: pool_config(pool)):
        prepare_native_server(server, state, client, sdk=ROOT/'work/native-sdk',
                              engine=ROOT/'work/native-dedicated-engine')
    shutil.copy2(fixture, server/'tf/addons/sourcemod/plugins/cosmetics_fixture.smx')
    nav = server/'tf/addons/sourcemod/data/navbot/tf'; nav.mkdir(parents=True, exist_ok=True)
    cached = ROOT/'work/user-data/runtime/native-server/tf/addons/sourcemod/data/navbot/tf/koth_harvest_final.smnav'
    if cached.is_file(): shutil.copy2(cached, nav/cached.name)
    data_folder = server/'tf/addons/sourcemod/data/offline_casual'
    for old in data_folder.glob('cosmetics_*.cfg'): old.unlink()
    settings = plan(server, 'koth_harvest_final', 'high', 4, 4, random.Random(1))
    settings.update(weapons=1, auto_generate=1, population_interval=1)
    original = subprocess.Popen

    def start(command, **kwargs):
        command = list(command)
        command[command.index('-port')+1] = str(args.port)
        return original(command, **kwargs)

    process = lock = None
    try:
        with patch('offline_casual.session.subprocess.Popen', side_effect=start):
            process, lock = launch(server, settings, state)
        deadline = time.monotonic()+300
        last_bucket = -1
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f'Test server exited {process.returncode}; see {state}/server.log')
            if (data_folder/'cosmetics_done.cfg').is_file():
                snapshots = sorted(data_folder.glob('cosmetics_[0-9][0-9].cfg'))
                assert len(snapshots) == 18, len(snapshots)
                seen = set(); outfits = set(); checked = 0; unusual = 0
                skins, reskins, strange, killstreak, painted = set(), set(), set(), set(), set()
                previous = {}
                for n, path in enumerate(snapshots):
                    report = parse(path.read_text())['OfflineBotEquipment']
                    assert report['session'] == settings['session'], 'Stale equipment report'
                    entries = [v for v in report.values() if isinstance(v, dict) and v['name'].startswith('OutfitProbe_')]
                    assert len(entries) == 3, entries
                    for entry in entries:
                        profile = next(p for p in pool if p['name'] == entry['name'])
                        weapons = set(class_loadouts(profile)[entry['class']]['weapons'].split(','))
                        finishes = list(entry.get('weapon_finishes', {}).values())
                        equipped = {item.get('base_definition', item['definition']) for item in finishes}
                        equipped.update(entry.get('wearables', {}).values())
                        assert weapons <= equipped, ('Cosmetics displaced a weapon', entry, weapons-equipped)
                        expected = sorted(entry.get('cosmetics_expected', {}).values())
                        actual = list(entry.get('cosmetics_actual', {}).values())
                        assert sorted(v['definition'] for v in actual) == expected, entry
                        assert all(v['model'].endswith('.mdl') for v in actual), entry
                        # Source uses indices below -1 for valid streamed models.
                        assert all(int(v['model_index']) not in (0,-1) for v in actual), entry
                        assert len({v['definition'] for v in actual}) == len(actual), entry
                        key = (entry['name'], entry['class'])
                        appearance = sorted((v['definition'], v['quality'], v['particle'], v.get('tint')) for v in actual)
                        signature = (appearance, sorted(tuple(sorted(item.items())) for item in finishes))
                        if n % 2: assert previous[key] == signature, entry
                        previous[key] = signature
                        for item in finishes:
                            if 'base_definition' not in item:
                                continue
                            definition = item['definition']
                            if args.starter:
                                assert definition == item['base_definition'], item
                                assert not {'skin', 'strange_kills', 'killstreak_tier'} & item.keys(), item
                            if 'skin' in item:
                                assert 0 <= float(item['wear']) <= 1, item
                                skins.add(definition)
                            elif definition != item['base_definition'] and not 190 <= int(definition) <= 211:
                                reskins.add(definition)
                            if 'strange_kills' in item:
                                assert item['quality'] == '11', item
                                strange.add(definition)
                            if 'killstreak_tier' in item:
                                assert int(item['killstreak_tier']) in (1, 2, 3), item
                                killstreak.add(definition)
                        for item in actual:
                            if args.starter:
                                assert item['definition'] in ('940', '744', '473', '668') and item['quality'] == '6', item
                                assert 'tint' not in item, item
                            if 'tint' in item:
                                painted.add((item['definition'], item['tint']))
                            if item['quality'] == '5':
                                assert item['particle'] in ('13','14'), item
                                unusual += 1
                        seen.add(entry['class']); outfits.add(entry['outfit']); checked += len(actual)
                    shutil.copy2(path, evidence/path.name)
                catalog = parse((data_folder/'cosmetic_catalog.cfg').read_text())['OfflineBotCosmeticsCatalog']
                assert set(catalog) == set(map(str, range(1,10)))
                assert all(int(v['multiple']) > 0 for v in catalog.values()), catalog
                assert all(int(v['loose']) >= 20 for v in catalog.values()), catalog
                assert seen == set(map(str,range(1,10)))
                assert checked > 0, 'All bots unexpectedly bare'
                if not args.starter:
                    assert skins and reskins and strange and killstreak and painted, (
                        skins, reskins, strange, killstreak, painted)
                if args.rare: assert unusual > 0, 'Rare identities did not create an unusual hat'
                validation = parse((data_folder/'bot_kit_validation.cfg').read_text())['OfflineBotKitValidation']
                assert validation['invalid'] == '0' and int(validation['checked']) == sum(map(len, ARCHETYPES.values())), validation
                for name in ('cosmetic_catalog.cfg','bot_kit_validation.cfg'):
                    shutil.copy2(data_folder/name,evidence/name)
                summary = dict(classes=len(seen), snapshots=len(snapshots), actual_cosmetics=checked,
                               outfits=sorted(outfits), unusual_samples=unusual, session=settings['session'],starter=args.starter)
                summary.update(skins=len(skins), reskins=len(reskins), strange=len(strange),
                               killstreak=len(killstreak), painted=len(painted))
                (evidence/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
                print(f'PASS. Evidence: {evidence}; {summary}',flush=True)
                break
            bucket = int(time.monotonic()-(deadline-300))//10
            if bucket != last_bucket:
                print(f'Waiting for class/regeneration samples: {bucket*10}s',flush=True);last_bucket=bucket
            time.sleep(.5)
        else:
            raise RuntimeError(f'Test timed out; see {state}/server.log')
    finally:
        if process and process.poll() is None:
            stop_server(server)
            process.wait(timeout=10)
        if lock: clear_lock(lock)


if __name__ == '__main__':
    main()
