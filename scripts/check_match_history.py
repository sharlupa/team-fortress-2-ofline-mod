#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Verify the real SourcePawn journal writer and its local SQLite replay."""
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
from offline_casual.profiles import generate_pool
from offline_casual.session import launch, plan, clear_lock
from offline_casual.storage import Save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tf2', type=Path, required=True)
    parser.add_argument('--port', type=int, default=27019)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be 1024..65535')
    client = args.tf2.expanduser().resolve()
    if not (client/'tf/tf2_misc_dir.vpk').is_file():
        parser.error('--tf2 must point to the installed TF2 root containing tf/tf2_misc_dir.vpk')
    state = ROOT/'work/runtime-checks/history-journal'
    if state.is_symlink() or not state.resolve().is_relative_to((ROOT/'work').resolve()):
        parser.error('Unexpected test save path')
    state.mkdir(parents=True, exist_ok=True)
    cache = state/'downloads'; cache.mkdir(exist_ok=True)
    for source in (ROOT/'work/user-data/downloads').glob('*.tar.gz'):
        target = cache/source.name
        if not target.exists():
            try: os.link(source, target)
            except OSError: shutil.copy2(source, target)
    compiler = ROOT/'work/toolchain/addons/sourcemod/scripting/spcomp64'
    if not compiler.is_file():
        parser.error('Fetch the SourceMod 1.13 toolchain first')
    fixture = state/'history_fixture.smx'
    subprocess.run([str(compiler), str(ROOT/'tests/runtime/history_fixture.sp'),
                    '-i'+str(compiler.parent/'include'), '-i'+str(ROOT/'third_party/navbot/include'), '-i'+str(ROOT/'sourcemod/scripting'),
                    '-o'+str(fixture), '-E'], check=True)
    save = Save(state/'profile.sqlite3')
    try:
        pool = generate_pool(440, 32)
        with save.db:
            save.db.execute('DELETE FROM bot_profiles')
            save.db.executemany('INSERT INTO bot_profiles VALUES(?,?)',
                               [(p['id'], json.dumps(p)) for p in pool])
    finally:
        save.close()
    server = state/'server'
    prepare_native_server(server, state, client, sdk=ROOT/'work/native-sdk',
                          engine=ROOT/'work/native-dedicated-engine')
    shutil.copy2(fixture, server/'tf/addons/sourcemod/plugins/history_fixture.smx')
    nav = server/'tf/addons/sourcemod/data/navbot/tf'; nav.mkdir(parents=True, exist_ok=True)
    cached = ROOT/'work/user-data/runtime/native-server/tf/addons/sourcemod/data/navbot/tf/koth_harvest_final.smnav'
    if cached.is_file(): shutil.copy2(cached, nav/cached.name)
    data_folder = server/'tf/addons/sourcemod/data/offline_casual'
    for name in ('history_fixture.cfg', 'history_probe_events.jsonl'): (data_folder/name).unlink(missing_ok=True)
    settings = plan(server, 'koth_harvest_final', 'high', 2, 2, random.Random(1))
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
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f'Test server exited {process.returncode}; see {state}/server.log')
            try:
                fixture_data = parse((data_folder/'history_fixture.cfg').read_text())['HistoryFixture']
            except (OSError, ValueError, KeyError):
                time.sleep(.5); continue
            if fixture_data['done'] == '1':
                assert fixture_data['session'] == settings['session'], 'Stale fixture report'
                assert fixture_data['sequence'] == '13', fixture_data
                save=Save(state/'profile.sqlite3')
                try:
                    journal=data_folder/'history_probe_events.jsonl'
                    # Re-running this script uses a fresh session ID but retains prior test evidence.
                    assert save.ingest(journal)==14
                    assert save.ingest(journal)==0
                    events = [json.loads(line) for line in journal.read_text().splitlines() if line]
                    completions = [event for event in events if event['kind'] == 'match_complete']
                    assert len(completions) == 3
                    assert len({event['id'] for event in completions}) == 1
                    assert events.index(completions[0]) > next(
                        i for i, event in enumerate(events) if event.get('result') == 'loss')
                    match=next(m for m in save.matches() if m['session']==settings['session'])
                    assert (match['kills'],match['deaths'],match['assists'],match['captures'])==(1,1,1,1),match
                    assert (match['rounds'],match['wins'],match['result'])==(2,1,'loss'),match
                    assert (match['xp'],match['coins'],match['status'])==(113,36,'left'),match
                    assert match['seconds']>=2,match
                    (state/'summary.json').write_text(json.dumps(match,ensure_ascii=False,indent=2)+'\n')
                    shutil.copy2(journal,state/journal.name)
                    print(f'PASS. Actual SourcePawn journal and SQLite: {match}',flush=True)
                finally:save.close()
                break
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
