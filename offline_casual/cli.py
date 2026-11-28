"""Offline-capable command line entry point; no third-party Python dependencies."""
import argparse
import json
import logging
import subprocess
import time
from pathlib import Path
from .discovery import discover, inspect_profile
from .session import install, uninstall, maps, plan, launch, clear_lock, connect_client, terminate_server
from .storage import Save


def main(argv=None):
    parser = argparse.ArgumentParser(description='TF2 Offline Casual 0.1 — local saves only')
    parser.add_argument('--state', type=Path, default=Path.cwd()/'work/user-data')
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('discover')
    sub.add_parser('profile')
    sub.add_parser('matches', help='Show recent local match results and earned rewards')
    native = sub.add_parser('native', help='Open the separate TF2 SDK client and prepare matches from its Casual menu')
    native.add_argument('--tf2', type=Path)
    native.add_argument('--sdk-runtime', type=Path)
    native.add_argument('--sdk-source', type=Path)
    native.add_argument('--server', type=Path)
    gui = sub.add_parser('gui')
    gui.add_argument('--auto-play', action='store_true', help='Prepare the server and start automatically using saved settings')
    prepare = sub.add_parser('prepare', help='Automatically prepare the local server and required addons')
    prepare.add_argument('--server', type=Path)
    prepare.add_argument('--tf2', type=Path)
    stop = sub.add_parser('stop', help='Stop this local server, including a server left by another launcher')
    stop.add_argument('--server', type=Path)
    sub.add_parser('diagnose-gui', help='Check Python/Tk libraries without opening a window')
    support = sub.add_parser('support-report', help='Read only version/addon metadata; no cfg or binaries')
    support.add_argument('--tf2', type=Path)
    support.add_argument('--server', type=Path)
    support.add_argument('--output', type=Path, required=True)
    cache = sub.add_parser('cache-tf2-data', help='Snapshot installed item/store text files; no live prices are invented')
    cache.add_argument('--tf2', type=Path, required=True)
    cache.add_argument('--destination', type=Path, required=True)
    imp = sub.add_parser('import-local')
    imp.add_argument('tf2', type=Path)
    for command in ('install', 'uninstall', 'maps', 'play', 'ingest'):
        p = sub.add_parser(command)
        p.add_argument('--server', type=Path, required=True)
        if command == 'install':
            p.add_argument('--tf2', type=Path)
            p.add_argument('--plugin', type=Path)
        if command == 'play':
            p.add_argument('--map', default='koth_viaduct')
            p.add_argument('--performance', choices=('low', 'balanced', 'high'), default='balanced')
            p.add_argument('--min', type=int, default=6)
            p.add_argument('--max', type=int)
            p.add_argument('--weapons', action='store_true', help='Requires installed Randomizer and TF Econ Data')
            p.add_argument('--generate-nav', action='store_true')
            p.add_argument('--tf2', type=Path, help='Connect this TF2 client after server/nav readiness')
            p.add_argument('--warmup', type=int, default=0, help='Real simulation seconds before joining, 0..180')
    buy = sub.add_parser('buy'); buy.add_argument('product', choices=('key', 'case', 'plain_hat'))
    sub.add_parser('unbox')
    level = sub.add_parser('set-level'); level.add_argument('level', type=int)
    backup = sub.add_parser('backup'); backup.add_argument('destination', type=Path)
    export = sub.add_parser('export'); export.add_argument('destination', type=Path)
    args = parser.parse_args(argv)
    args.state.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=args.state/'launcher.log', level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    if args.command == 'gui':
        from .gui_runtime import GuiUnavailable, run_gui
        try:
            if args.auto_play: run_gui(args.state, auto_play=True)
            else: run_gui(args.state)
        except GuiUnavailable as error:
            logging.error('%s', error)
            parser.exit(2, f'{error}\n')
        return
    if args.command == 'diagnose-gui':
        from .gui_runtime import diagnose_gui
        report = diagnose_gui()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if not report['tk_available']:
            parser.exit(2)
        return
    save = Save(args.state/'profile.sqlite3')
    try:
        if args.command == 'native':
            from .native_client import run_native
            run_native(args.state, save, client=args.tf2, runtime=args.sdk_runtime, sdk=args.sdk_source, server=args.server)
            result = {'native_client_exit': 0}
        elif args.command == 'stop':
            from .lifecycle import stop_server
            from .session import check_server
            from .setup_runtime import default_server
            selected = args.server or save.get('launcher', {}).get('server') or default_server(args.state)
            result = stop_server(check_server(selected))
        elif args.command == 'prepare':
            from .setup_runtime import prepare_server
            result = str(prepare_server(args.server, args.state, args.tf2, notify=lambda m: print(m, flush=True)))
        elif args.command == 'support-report':
            from .support import support_report
            result = support_report(args.tf2, args.server)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open('x', encoding='utf-8') as stream:
                json.dump(result, stream, ensure_ascii=False, indent=2)
        elif args.command == 'cache-tf2-data':
            from .support import cache_tf2_data
            result = cache_tf2_data(args.tf2, args.destination)
        elif args.command == 'discover': result = discover()
        elif args.command == 'profile': result = save.summary()
        elif args.command == 'matches': result = save.matches()
        elif args.command == 'import-local':
            result = inspect_profile(args.tf2)
            save.put('local_import', result)
        elif args.command == 'install': result = install(args.server, save, args.tf2, args.plugin)
        elif args.command == 'uninstall': result = {'modified_files_retained': uninstall(args.server)}
        elif args.command == 'maps': result = maps(args.server)
        elif args.command == 'buy': result = {'local_item': save.buy(args.product)}
        elif args.command == 'unbox': result = save.open_case()
        elif args.command == 'set-level': save.set_level(args.level); result = save.summary()
        elif args.command == 'backup': save.backup(args.destination); result = str(args.destination)
        elif args.command == 'export': save.export(args.destination); result = str(args.destination)
        elif args.command == 'ingest': result = {'new_events': save.ingest(event_path(args.server))}
        elif args.command == 'play':
            if not 0 <= args.warmup <= 180: raise ValueError('Warmup must be 0..180 seconds')
            settings = plan(args.server, args.map, args.performance, args.min, args.max)
            settings['weapons'] = int(args.weapons)
            settings['auto_generate'] = int(args.generate_nav)
            save.put('last_session', settings)
            process, lock = launch(args.server, settings, args.state)
            print(f'Server PID {process.pid}; log: {args.state / "server.log"}. Ctrl+C stops it.')
            ready_at = None
            connected = False
            try:
                while process.poll() is None:
                    save.ingest(event_path(args.server))
                    if args.tf2 and not connected:
                        status = read_status(args.server)
                        if ready(status, settings['session']):
                            ready_at = ready_at or time.monotonic()
                            if time.monotonic() - ready_at >= args.warmup:
                                connect_client(args.tf2); connected = True
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
            finally:
                if process.poll() is None:
                    terminate_server(process)
                    try: process.wait(timeout=10)
                    except subprocess.TimeoutExpired: terminate_server(process, force=True); process.wait()
                terminate_server(process)
                save.ingest(event_path(args.server))
                clear_lock(lock)
            result = {'server_exit': process.returncode}
        else: raise ValueError('Unknown command')
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, RuntimeError) as error:
        logging.exception('Operation failed')
        parser.exit(2, f'{error}\n')
    finally:
        save.close()


def event_path(server):
    return Path(server)/'tf/addons/sourcemod/data/offline_casual/events.jsonl'


def read_status(server):
    from .keyvalues import parse
    try:
        return parse((Path(server)/'tf/addons/sourcemod/data/offline_casual/status.cfg').read_text())['OfflineCasualStatus']
    except (OSError, ValueError, KeyError):
        return {}


def ready(status, session):
    try:
        return (status.get('session') == session and status.get('nav_loaded') == '1'
                and int(status.get('bots', 0)) >= max(1, int(status['target'])-1))
    except (ValueError, KeyError, TypeError):
        return False
