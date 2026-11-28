#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Measure headless server CPU, RSS and tick intervals in a private save."""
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
    parser.add_argument('--participants',type=int,choices=(12,18,24),required=True)
    parser.add_argument('--port', type=int, default=27019)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('Port must be 1024..65535')
    client = args.tf2.expanduser().resolve()
    if not (client/'tf/tf2_misc_dir.vpk').is_file():
        parser.error('--tf2 must point to the installed TF2 root containing tf/tf2_misc_dir.vpk')
    state = ROOT/'work/runtime-checks/performance'/str(args.participants)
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
    fixture = state/'performance_fixture.smx'
    subprocess.run([str(compiler), str(ROOT/'tests/runtime/performance_fixture.sp'),
                    '-i'+str(compiler.parent/'include'), '-i'+str(ROOT/'third_party/navbot/include'),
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
    shutil.copy2(fixture, server/'tf/addons/sourcemod/plugins/performance_fixture.smx')
    nav = server/'tf/addons/sourcemod/data/navbot/tf'; nav.mkdir(parents=True, exist_ok=True)
    cached = ROOT/'work/user-data/runtime/native-server/tf/addons/sourcemod/data/navbot/tf/koth_harvest_final.smnav'
    if cached.is_file(): shutil.copy2(cached, nav/cached.name)
    data_folder = server/'tf/addons/sourcemod/data/offline_casual'
    for name in ('benchmark.cfg','frame_intervals.csv'): (data_folder/name).unlink(missing_ok=True)
    settings = plan(server, 'koth_harvest_final', 'high', args.participants, args.participants, random.Random(1))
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
        last_bucket = -1; cpu_start = None; memory_peak = 0; measure_at = None
        ticks = os.sysconf('SC_CLK_TCK')
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f'Test server exited {process.returncode}; see {state}/server.log')
            try:
                report = parse((data_folder/'benchmark.cfg').read_text())['OfflineBenchmark']
            except (OSError, ValueError, KeyError): report = None
            if report:
                fields = Path(f'/proc/{process.pid}/stat').read_text().rsplit(')',1)[1].split()
                cpu = (int(fields[11])+int(fields[12]))/ticks
                rss = next(line.split()[1] for line in Path(f'/proc/{process.pid}/status').read_text().splitlines() if line.startswith('VmRSS:'))
                memory_peak = max(memory_peak,int(rss))
                if cpu_start is None:cpu_start=cpu;measure_at=time.monotonic()
                if report['done']=='1' and (data_folder/'frame_intervals.csv').is_file():
                    samples = sorted(float(line)*1000 for line in (data_folder/'frame_intervals.csv').read_text().splitlines())
                    assert len(samples)>2000, 'Too few real simulation frames'
                    assert int(report['bots'])==args.participants-1, report
                    def percentile(p):return samples[min(len(samples)-1,int((len(samples)-1)*p))]
                    summary = dict(session=settings['session'],map=settings['map'],participants=args.participants,
                        actual_bots=int(report['bots']),seconds=float(report['seconds']),samples=len(samples),
                        tick_interval_ms=dict(median=percentile(.5),p95=percentile(.95),p99=percentile(.99),maximum=max(samples)),
                        cpu_percent_one_core=(cpu-cpu_start)/(time.monotonic()-measure_at)*100,
                        peak_rss_mib=memory_peak/1024,bot_deaths=int(report['deaths']),
                        note='Headless server only, no human client or rendering. Tick intervals include scheduling/wait time; not CPU frame time.')
                    (state/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
                    for name in ('benchmark.cfg','frame_intervals.csv'):shutil.copy2(data_folder/name,state/name)
                    print(json.dumps(summary,ensure_ascii=False,indent=2),flush=True)
                    break
            bucket = int(time.monotonic()-(deadline-300))//10
            if bucket != last_bucket:
                print(f'Waiting for measured gameplay: {bucket*10}s',flush=True);last_bucket=bucket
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
