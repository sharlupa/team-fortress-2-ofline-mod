#!/usr/bin/env python3
"""Real Tk widgets on DISPLAY; no TF2 simulation is asserted by this test."""
import argparse
import subprocess
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace
from tkinter import ttk
from tkinter.scrolledtext import ScrolledText
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from offline_casual.gui import App
from offline_casual.setup_runtime import default_server
from offline_casual.storage import Save


def find_widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from find_widgets(child)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--screenshot', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        # Existing saves must survive removal of the launcher's shop interface.
        save = Save(folder/'profile.sqlite3')
        save.buy('case')
        before = save.summary()
        save.close()
        root = tk.Tk(); app = App(root, Path(folder))
        root.geometry('1000x650+100+80')
        root.update()
        widgets = list(find_widgets(root))
        assert not any(isinstance(w, ttk.Notebook) for w in widgets)
        buttons = [w for w in widgets if isinstance(w, ttk.Button)]
        assert not any('Купить' in w.cget('text') or 'Открыть локальный кейс' in w.cget('text') for w in buttons)
        labels = [w.cget('text') for w in widgets if isinstance(w, ttk.Label)]
        assert 'Сервер TF2 (app 232250)' in labels
        assert 'Клиент TF2 (app 440)' in labels
        assert app.server.get() == str(default_server(folder))
        with patch('offline_casual.gui.messagebox.showerror') as errors, patch('offline_casual.gui.logging.exception'):
            app.tf2.set('')
            next(w for w in buttons if w.cget('text') == 'Играть').invoke()
            assert errors.call_count == 1
            assert 'втором поле' in errors.call_args.args[1]
        # Only a path-validation fixture; no TF2 runtime is claimed by this test.
        server = folder/'dedicated'; (server/'tf/maps').mkdir(parents=True)
        (server/'srcds_run_64').touch()
        (server/'tf/maps/koth_viaduct.bsp').write_bytes(b'fixture')
        app.server.set(str(server/'tf'))
        app.check_paths()
        assert app.server.get() == str(server)
        app.load_maps()
        assert tuple(app.mapbox['values']) == ('koth_viaduct',)
        client = folder/'client'; client.mkdir(); (client/'tf_linux64').touch()
        app.tf2.set(str(client)); app.server.set('')
        threads = []
        def prepared(server, state, client, notify, cancel):
            threads.append(threading.get_ident())
            notify('fixture preparation completed')
            return server
        with patch('offline_casual.gui.prepare_server', side_effect=prepared), patch.object(app, 'launch_prepared') as launch_match:
            next(w for w in buttons if w.cget('text') == 'Играть').invoke()
            for _ in range(100):
                root.update()
                if app.preparing.done(): break
                time.sleep(.01)
            app.poll()
            launch_match.assert_called_once_with(default_server(folder))
            assert threads[0] != threading.get_ident()
        assert app.save.summary() == before
        # Actual poll/render/connect wiring, with explicit server-status fixtures.
        app.process = SimpleNamespace(poll=lambda: None)
        app.active_server, app.active_session = server, 'fixture-session'
        app.active_tf2, app.active_warmup = str(client), 0
        app.started_at = time.monotonic()
        status = {'session': 'fixture-session', 'nav_loaded': '0', 'auto_generate': '1',
                  'nav_generation_requested': '1', 'nav_generation_seconds': '45',
                  'target': '6', 'bots': '5'}
        with patch('offline_casual.gui.read_status', return_value=status), patch('offline_casual.gui.connect_client') as connect:
            app.poll()
            assert 'Запрошено создание' in app.status.get()
            assert '45 сек.' in app.status.get()
            connect.assert_not_called()
            status.update(auto_generate='0', nav_generation_requested='0')
            app.poll()
            assert 'выключено' in app.status.get()
            assert 'Остановить' in app.status.get()
            connect.assert_not_called()
            status['nav_loaded'] = '1'
            app.poll()
            connect.assert_called_once_with(client)
        app.process = None
        # A new window has no Popen handle for the old server. Stop must still
        # terminate only that root's verified process and clear its old marker.
        if sys.platform.startswith('linux'):
            shutil.copyfile(shutil.which('sleep'), server/'srcds_linux64')
            (server/'srcds_linux64').chmod(0o755)
            child = subprocess.Popen([str(server/'srcds_linux64'), '30'], cwd=server, start_new_session=True)
            marker = server/'.offline-casual-running'; marker.mkdir()
            (marker/'pid').write_text(str(child.pid))
            app.server.set(str(server))
            try:
                next(w for w in buttons if w.cget('text') == 'Остановить').invoke()
                deadline = time.monotonic()+15
                while app.stopping and time.monotonic() < deadline:
                    root.update(); app.poll(); time.sleep(.02)
                assert app.stopping is None
                child.wait(timeout=2)
                assert not marker.exists()
                assert 'Сервер остановлен' in app.status.get()
            finally:
                if child.poll() is None: child.kill(); child.wait(timeout=2)
        # The crash log can be inspected in the launcher without guessing paths.
        (folder/'server.log').write_text('Using default binary: ./srcds_linux\nFATAL ERROR: Could not load: replay_srv.so\n')
        next(w for w in buttons if w.cget('text') == 'Показать лог').invoke()
        root.update()
        log_window = next(w for w in root.winfo_children() if isinstance(w, tk.Toplevel))
        log_widgets = list(find_widgets(log_window))
        log_text = next(w for w in log_widgets if isinstance(w, ScrolledText))
        assert 'FATAL ERROR: Could not load: replay_srv.so' in log_text.get('1.0', 'end')
        assert any(w.cget('text') == str(folder/'server.log') for w in log_widgets if isinstance(w, ttk.Label))
        log_window.destroy()
        app.server.set(str(default_server(folder))); app.tf2.set('')
        app.status.set('Нажмите «Играть»: сервер и дополнения подготовятся автоматически. В первый раз нужны интернет и 20 ГиБ свободного места.')
        root.update()
        if args.screenshot:
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(['import', '-window', str(root.winfo_id()), str(args.screenshot)], check=True)
        app.close()
    print('PASS: worker preparation, nav request/disabled states, readiness-gated connection, readable logs; existing inventory preserved')


if __name__ == '__main__': main()
