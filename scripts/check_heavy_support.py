#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Check an actual Heavy food drop and pickup on a private Harvest server."""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from offline_casual.keyvalues import parse
from offline_casual.lifecycle import stop_server
from offline_casual.native_server import prepare_native_server
from offline_casual.profiles import ARCHETYPES, generate_pool
from offline_casual.session import launch, plan, clear_lock
from offline_casual.storage import Save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tf2', type=Path, required=True)
    parser.add_argument('--skill', type=int, choices=(0, 15), default=15)
    parser.add_argument('--port', type=int, default=27019)
    args = parser.parse_args()
    client = args.tf2.expanduser().resolve()
    if not (client/'tf/maps/koth_harvest_final.bsp').is_file() or not 1024 <= args.port <= 65535:
        parser.error('Supply the installed TF2 directory with Harvest and a port in 1024..65535')

    state = ROOT/'work/runtime-checks/heavy-support'/str(args.skill)
    if not state.resolve().is_relative_to((ROOT/'work').resolve()):
        parser.error('Invalid test save path')
    cache = state/'downloads'
    cache.mkdir(parents=True, exist_ok=True)
    for asset in (ROOT/'work/user-data/downloads').glob('*.tar.gz'):
        copy = cache/asset.name
        if not copy.exists():
            try:
                os.link(asset, copy)
            except OSError:
                shutil.copy2(asset, copy)
    compiler = ROOT/'work/toolchain/addons/sourcemod/scripting/spcomp64'
    fixture = state/'heavy_support_fixture.smx'
    subprocess.run([str(compiler), str(ROOT/'tests/runtime/heavy_support_fixture.sp'),
                    '-i'+str(compiler.parent/'include'), '-i'+str(ROOT/'third_party/navbot/include'),
                    '-o'+str(fixture), '-E'], check=True)
    with closing(Save(state/'profile.sqlite3')) as save:
        weapons = dict(ARCHETYPES['heavyweapons'])['support']
        pool = generate_pool(440, 32)
        for profile in pool:
            profile.update(name=f'FoodProbe_{profile["id"]:02d}', preferred_class='heavyweapons',
                           archetype='support', style='social', weapons=weapons, skill=args.skill, switch_chance=0.0)
        with save.db:
            save.db.execute('DELETE FROM bot_profiles')
            save.db.executemany('INSERT INTO bot_profiles VALUES(?,?)',
                               [(p['id'], json.dumps(p)) for p in pool])
    server = state/'server'
    prepare_native_server(server, state, client, sdk=ROOT/'work/native-sdk',
                          engine=ROOT/'work/native-dedicated-engine')
    shutil.copy2(fixture, server/'tf/addons/sourcemod/plugins/heavy_support_fixture.smx')
    nav = server/'tf/addons/sourcemod/data/navbot/tf'
    nav.mkdir(parents=True, exist_ok=True)
    cached = ROOT/'work/user-data/runtime/native-server/tf/addons/sourcemod/data/navbot/tf/koth_harvest_final.smnav'
    if cached.is_file():
        shutil.copy2(cached, nav/cached.name)
    data = server/'tf/addons/sourcemod/data/offline_casual'
    for name in ('heavy_support_fixture.cfg', 'tactics.cfg'):
        (data/name).unlink(missing_ok=True)
    settings = plan(server, 'koth_harvest_final', 'high', 2, 2, random.Random(1))
    settings.update(weapons=1, auto_generate=1, population_interval=1)
    spawn = subprocess.Popen

    def start(command, **kwargs):
        command[command.index('-port')+1] = str(args.port)
        return spawn(command, **kwargs)

    process = lock = None
    try:
        with patch('offline_casual.session.subprocess.Popen', side_effect=start):
            process, lock = launch(server, settings, state)
        deadline, last = time.monotonic()+45, -1
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f'Test server exited: {process.returncode}. See {state}/server.log')
            try:
                fixture_report = parse((data/'heavy_support_fixture.cfg').read_text())['HeavySupportFixture']
                tactics = parse((data/'tactics.cfg').read_text())['OfflineCasualTactics']
                heavy = tactics[fixture_report['heavy']]
            except (OSError, ValueError, KeyError):
                time.sleep(0.25)
                continue
            assert tactics['session'] == settings['session']
            seconds = float(fixture_report['seconds'])
            if int(seconds)//5 != last:
                last = int(seconds)//5
                print(f'{seconds:.1f}s: drops={fixture_report["drops"]}, '
                      f'ally health={fixture_report["max_wounded_ally_health"]}, '
                      f'confirmed shares={heavy["heavy_food_shared"]}', flush=True)
            if args.skill == 15 and heavy['heavy_food_shared'] == '1' and fixture_report['max_wounded_ally_health'] == '140':
                assert fixture_report['drops'] == '1' and fixture_report['early_drops'] == '0'
                assert fixture_report['food_ammo'] == '0'
                break
            if args.skill == 0 and seconds >= 20:
                assert fixture_report['drops'] == fixture_report['early_drops'] == heavy['heavy_food_shared'] == '0'
                assert fixture_report['food_ammo'] == '1' and fixture_report['max_wounded_ally_health'] == '40'
                break
            time.sleep(0.25)
        else:
            raise RuntimeError(f'Expected Heavy behavior did not occur. See {state}')
        assert all(fixture_report[stage] == '1' for stage in ('visible_healthy', 'hidden_wounded', 'visible_wounded'))
        shutil.copy2(data/'heavy_support_fixture.cfg', state/'result.cfg')
        shutil.copy2(data/'tactics.cfg', state/'tactics-result.cfg')
        print(f'PASS skill={args.skill}. Evidence: {data}')
    finally:
        if process is not None and process.poll() is None:
            stop_server(server)
            process.wait(timeout=10)
        if lock:
            clear_lock(lock)


if __name__ == '__main__':
    main()
