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


def find_widgets(widget):
    for child in widget.winfo_children():
        yield child
        yield from find_widgets(child)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--screenshot', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        root = tk.Tk(); app = App(root, Path(folder))
        root.geometry('920x650+100+80')
        root.update()
        with patch('offline_casual.gui.messagebox.showinfo'):
            rows = app.storetab.winfo_children()
            for row in rows:
                children = row.winfo_children()
                if children and isinstance(children[0], ttk.Label) and any(
                        name in children[0].cget('text') for name in ('Локальный ключ', 'Локальный кейс')):
                    next(child for child in children if isinstance(child, ttk.Button)).invoke()
            assert app.save.summary()['coins'] == 425
            assert len(app.save.summary()['inventory']) == 2
            unbox = next(w for w in find_widgets(app.storetab) if isinstance(w, ttk.Button) and 'Открыть' in w.cget('text'))
            unbox.invoke()
            assert len(app.save.summary()['inventory']) == 1
            assert app.inventory.size() == 1
            assert '425' in app.balance.get()
        notebook = app.playtab.master
        for tab in notebook.tabs():
            notebook.select(tab); root.update()
        notebook.select(app.playtab); root.update()
        if args.screenshot:
            args.screenshot.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(['import', '-window', str(root.winfo_id()), str(args.screenshot)], check=True)
        app.close()
    print('PASS: Tk launcher, four tabs, purchase buttons, unbox, inventory and balance refresh')


if __name__ == '__main__': main()
