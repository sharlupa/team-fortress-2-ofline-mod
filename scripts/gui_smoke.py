#!/usr/bin/env python3
"""Real Tk widgets on DISPLAY; no TF2 simulation is asserted by this test."""
import argparse
import subprocess
import sys
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from offline_casual.gui import App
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
        with patch('offline_casual.gui.messagebox.showerror') as errors, patch('offline_casual.gui.logging.exception'):
            app.server.set('')
            next(w for w in buttons if w.cget('text') == 'Установить менеджер').invoke()
            assert errors.call_count == 1
            assert 'первом поле' in errors.call_args.args[1]
        # Only a path-validation fixture; no TF2 runtime is claimed by this test.
        server = folder/'dedicated'; (server/'tf/maps').mkdir(parents=True)
        (server/'srcds_run').touch()
        (server/'tf/maps/koth_viaduct.bsp').write_bytes(b'fixture')
        app.server.set(str(server/'tf'))
        app.check_paths()
        assert app.server.get() == str(server)
        app.load_maps()
        assert tuple(app.mapbox['values']) == ('koth_viaduct',)
        assert app.save.summary() == before
        app.server.set(''); app.status.set('Шаг 1: выберите отдельный сервер TF2 и обычную установленную игру.')
        root.update()
        if args.screenshot:
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(['import', '-window', str(root.winfo_id()), str(args.screenshot)], check=True)
        app.close()
    print('PASS: launch-only GUI, visible path fields, empty-path help, server subfolder normalization; existing inventory preserved')


if __name__ == '__main__': main()
