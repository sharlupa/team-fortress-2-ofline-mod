"""Local desktop launcher. Tk is optional; the CLI works without a display."""
import json
import logging
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from tkinter import font
from .storage import Save
from .discovery import discover, inspect_profile
from .session import install, maps, plan, launch, connect_client, clear_lock, terminate_server
from .cli import event_path, read_status, ready


class App:
    def __init__(self, root, state):
        self.root, self.state = root, Path(state)
        self.save = Save(self.state/'profile.sqlite3')
        self.process = None
        self.lock = None
        self.ready_at = None
        self.connected = False
        self.stopping_at = None
        if font.nametofont('TkDefaultFont', root=root).measure('Играть') == 0:
            self.save.close()
            raise RuntimeError('Tk cannot render Cyrillic. Use Python with Unicode fonts and Tk 8.6+ (for example system Python).')
        root.title('TF2 Offline Casual · 0.1 alpha')
        root.geometry('920x650')
        root.minsize(760, 540)
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background='#ede6d8')
        style.configure('TLabel', background='#ede6d8', foreground='#302b28', font=('DejaVu Sans', 10))
        style.configure('Title.TLabel', font=('DejaVu Sans', 21, 'bold'))
        style.configure('TButton', padding=8)
        shell = ttk.Frame(root, padding=22); shell.pack(fill='both', expand=True)
        ttk.Label(shell, text='OFFLINE CASUAL', style='Title.TLabel').pack(anchor='w')
        ttk.Label(shell, text='Локальные матчи TF2 · NavBot · независимый профиль').pack(anchor='w', pady=(4, 16))
        self.balance = tk.StringVar()
        ttk.Label(shell, textvariable=self.balance).pack(anchor='w', pady=(0, 10))
        tabs = ttk.Notebook(shell); tabs.pack(fill='both', expand=True)
        self.playtab = ttk.Frame(tabs, padding=18); tabs.add(self.playtab, text='Играть')
        self.inventorytab = ttk.Frame(tabs, padding=18); tabs.add(self.inventorytab, text='Инвентарь')
        self.storetab = ttk.Frame(tabs, padding=18); tabs.add(self.storetab, text='Mann Co. Local')
        self.statstab = ttk.Frame(tabs, padding=18); tabs.add(self.statstab, text='Статистика и сохранения')
        prefs = self.save.get('launcher', {})
        self.server = tk.StringVar(value=prefs.get('server', ''))
        self.tf2 = tk.StringVar(value=prefs.get('tf2', ''))
        self.map = tk.StringVar(value=prefs.get('map', 'koth_viaduct'))
        self.performance = tk.StringVar(value=prefs.get('performance', 'balanced'))
        self.weapons = tk.BooleanVar(value=prefs.get('weapons', False))
        self.generate = tk.BooleanVar(value=False)
        self.warmup = tk.StringVar(value='0')
        self.minimum = tk.StringVar(value=str(prefs.get('minimum', 6)))
        self.maximum = tk.StringVar(value=str(prefs.get('maximum', 18)))
        self.status = tk.StringVar(value='Укажите отдельный dedicated server TF2 (app 232250).')
        self._play()
        self.inventory = tk.Listbox(self.inventorytab, font=('DejaVu Sans', 10), background='#faf7f0')
        self.inventory.pack(fill='both', expand=True)
        ttk.Label(self.inventorytab, text='Косметика магазина пока существует только в локальном сохранении.\nОружие в матче: меню !oc, нужен мост Randomizer.').pack(anchor='w', pady=10)
        self._store()
        self.stats = tk.Text(self.statstab, height=12, wrap='word'); self.stats.pack(fill='both', expand=True)
        bar = ttk.Frame(self.statstab); bar.pack(fill='x', pady=10)
        ttk.Button(bar, text='Резервная копия SQLite', command=lambda: self.safe(self.backup)).pack(side='left')
        ttk.Button(bar, text='Экспорт JSON', command=lambda: self.safe(self.export)).pack(side='left', padx=8)
        root.protocol('WM_DELETE_WINDOW', self.close)
        self.refresh()
        root.after(1000, self.poll)

    def _play(self):
        panel = self.playtab
        panel.columnconfigure(1, weight=1)
        for row, label, variable in ((0, 'Dedicated server', self.server), (1, 'TF2 client', self.tf2)):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky='w', pady=5)
            ttk.Entry(panel, textvariable=variable).grid(row=row, column=1, sticky='ew', padx=10)
            ttk.Button(panel, text='Обзор…', command=lambda v=variable: self.browse(v)).grid(row=row, column=2)
        ttk.Label(panel, text='Карта').grid(row=2, column=0, sticky='w', pady=10)
        self.mapbox = ttk.Combobox(panel, textvariable=self.map)
        self.mapbox.grid(row=2, column=1, sticky='ew', padx=10)
        ttk.Button(panel, text='Найти карты', command=lambda: self.safe(self.load_maps)).grid(row=2, column=2)
        ttk.Label(panel, text='Производительность').grid(row=3, column=0, sticky='w', pady=5)
        ttk.Combobox(panel, textvariable=self.performance, values=['low', 'balanced', 'high'], state='readonly').grid(row=3, column=1, sticky='w', padx=10)
        limits = ttk.Frame(panel); limits.grid(row=4, column=0, columnspan=3, sticky='w', pady=10)
        for label, variable in [('Участники от', self.minimum), ('до', self.maximum), ('Прогрев, сек.', self.warmup)]:
            ttk.Label(limits, text=label).pack(side='left', padx=(0, 8))
            ttk.Entry(limits, width=5, textvariable=variable).pack(side='left', padx=(0, 15))
        ttk.Checkbutton(panel, text='Оружие через установленный Randomizer + TF Econ Data', variable=self.weapons).grid(row=5, column=0, columnspan=3, sticky='w')
        ttk.Checkbutton(panel, text='Создать недостающую навигацию (сервер может надолго зависнуть)', variable=self.generate).grid(row=6, column=0, columnspan=3, sticky='w')
        actions = ttk.Frame(panel); actions.grid(row=7, column=0, columnspan=3, sticky='w', pady=14)
        ttk.Button(actions, text='Установить менеджер', command=lambda: self.safe(self.do_install)).pack(side='left')
        ttk.Button(actions, text='Offline Casual', command=lambda: self.safe(self.play)).pack(side='left', padx=8)
        ttk.Button(actions, text='Остановить сервер', command=self.stop).pack(side='left')
        ttk.Button(panel, text='Найти TF2 и импортировать доступные настройки', command=lambda: self.safe(self.do_import)).grid(row=8, column=0, columnspan=3, sticky='w')
        ttk.Label(panel, textvariable=self.status, wraplength=770).grid(row=9, column=0, columnspan=3, sticky='w', pady=12)

    def _store(self):
        ttk.Label(self.storetab, text='Только виртуальная валюта. Денежной стоимости и связи со Steam нет.', wraplength=750).pack(anchor='w', pady=(0, 16))
        for item, info in self.save.config['products'].items():
            row = ttk.Frame(self.storetab); row.pack(fill='x', pady=5)
            ttk.Label(row, text=f'{info["name"]} — {info["price"]} монет').pack(side='left')
            ttk.Button(row, text='Купить', command=lambda i=item: self.safe(lambda: (self.save.buy(i), self.refresh()))).pack(side='right')
        ttk.Button(self.storetab, text='Открыть локальный кейс', command=lambda: self.safe(self.unbox)).pack(anchor='w', pady=20)
        table = self.save.config['case_table']
        total = sum(e['weight'] for e in table)
        qualities = {e['quality'] for e in table}
        odds = ', '.join(f'{q} {sum(e["weight"] for e in table if e["quality"] == q)/total:.1%}' for q in sorted(qualities))
        ttk.Label(self.storetab, text=f'Настройки проекта: {odds}.\nЭто не официальные вероятности TF2. Эффекты пока отображаются записью в инвентаре.', wraplength=750).pack(anchor='w')

    def safe(self, callback):
        try: callback()
        except Exception as error:
            logging.exception('GUI operation failed')
            messagebox.showerror('Offline Casual', str(error), parent=self.root)

    def browse(self, variable):
        folder = filedialog.askdirectory(parent=self.root)
        if folder: variable.set(folder)

    def remember(self):
        self.save.put('launcher', {'server': self.server.get(), 'tf2': self.tf2.get(),
            'map': self.map.get(), 'performance': self.performance.get(), 'weapons': self.weapons.get(),
            'minimum': int(self.minimum.get()), 'maximum': int(self.maximum.get())})

    def load_maps(self):
        names = [m['name'] for m in maps(Path(self.server.get()))]
        self.mapbox['values'] = names
        self.status.set(f'Найдено карт: {len(names)}. Игровая совместимость пока не проверена.')

    def do_install(self):
        if self.process: raise ValueError('Остановите сервер перед установкой')
        install(Path(self.server.get()), self.save, Path(self.tf2.get()) if self.tf2.get() else None)
        self.remember()
        self.status.set('Менеджер установлен. Metamod, SourceMod и NavBot должны быть установлены отдельно.')

    def play(self):
        if self.process: raise ValueError('Сервер уже запущен')
        warmup = int(self.warmup.get())
        if not 0 <= warmup <= 180: raise ValueError('Прогрев: 0..180 секунд')
        settings = plan(Path(self.server.get()), self.map.get(), self.performance.get(), int(self.minimum.get()), int(self.maximum.get()))
        settings.update(weapons=int(self.weapons.get()), auto_generate=int(self.generate.get()))
        self.process, self.lock = launch(Path(self.server.get()), settings, self.state)
        self.active_server = Path(self.server.get())
        self.active_tf2 = self.tf2.get()
        self.active_session = settings['session']
        self.active_warmup = warmup
        self.ready_at, self.connected = None, False
        self.remember()
        self.status.set('Сервер запускается; ожидаю статус менеджера и навигацию. Лог: work/user-data/server.log')

    def stop(self):
        if self.process and self.process.poll() is None:
            self.stopping_at = self.stopping_at or time.monotonic()
            terminate_server(self.process, force=time.monotonic()-self.stopping_at > 10)

    def poll(self):
        if self.process:
            try:
                if self.stopping_at: self.stop()
                self.save.ingest(event_path(self.active_server))
                if self.process.poll() is not None:
                    terminate_server(self.process)
                    self.status.set(f'Сервер завершён: {self.process.returncode}. Проверьте server.log.')
                    clear_lock(self.lock)
                    self.process = None
                    self.stopping_at = None
                else:
                    status = read_status(self.active_server)
                    if status.get('session') == self.active_session:
                        if ready(status, self.active_session):
                            self.ready_at = self.ready_at or time.monotonic()
                            remaining = max(0, self.active_warmup - int(time.monotonic()-self.ready_at))
                            self.status.set(f'Сервер готов · ботов {status.get("bots", "0")} · прогрев {remaining} сек. · ошибки маршрутов {status.get("path_failures", "0")}')
                            if self.active_tf2 and not self.connected and remaining == 0:
                                self.connected = True
                                connect_client(Path(self.active_tf2))
                        elif status.get('nav_loaded') == '1':
                            self.status.set(f'Навигация готова · участники подключаются: {status.get("bots", "0")} ботов; цель {status.get("target", "?")} участников.')
                        else: self.status.set('Нет загруженной навигации. Включите генерацию или установите .smnav; см. документацию.')
            except Exception as error:
                logging.exception('Session polling failed')
                self.status.set(str(error))
        self.refresh()
        self.root.after(1000, self.poll)

    def refresh(self):
        summary = self.save.summary()
        self.balance.set(f'Локальный уровень {summary["level"]}  ·  XP {summary["xp"]}  ·  монеты {summary["coins"]}')
        self.inventory.delete(0, 'end')
        for item in summary['inventory']:
            self.inventory.insert('end', f'#{item["id"]}  {item["item"]} · {item["quality"]} · {item["effect"] or "—"}')
        self.stats.delete('1.0', 'end')
        self.stats.insert('end', json.dumps({'profile': {k:v for k,v in summary.items() if k!='inventory'},
            'local_import': self.save.get('local_import', 'Импорт ещё не выполнялся'),
            'bot_pool_size': len(self.save.pool())}, ensure_ascii=False, indent=2))

    def do_import(self):
        found = discover()
        if not self.tf2.get() and found['installs']: self.tf2.set(found['installs'][0])
        if not self.tf2.get(): raise ValueError('TF2 не найдена автоматически; выберите каталог клиента')
        report = inspect_profile(Path(self.tf2.get()))
        self.save.put('local_import', report)
        self.remember(); self.refresh()
        self.status.set('Импортированы доступные числовые настройки. Steam-инвентарь, ранг и комплекты недоступны; создан независимый профиль.')

    def unbox(self):
        entry = self.save.open_case(); self.refresh()
        messagebox.showinfo('Локальный предмет', f'{entry["quality"]}: {entry["item"]}\nЭффект: {entry["effect"] or "нет"}', parent=self.root)

    def backup(self):
        filename = filedialog.asksaveasfilename(defaultextension='.sqlite3', parent=self.root)
        if filename: self.save.backup(Path(filename))

    def export(self):
        filename = filedialog.asksaveasfilename(defaultextension='.json', parent=self.root)
        if filename: self.save.export(Path(filename))

    def close(self):
        if self.process and self.process.poll() is None:
            self.stop()
            self.root.after(200, self.close)
            return
        if self.process and self.lock:
            terminate_server(self.process)
            clear_lock(self.lock)
        self.save.close(); self.root.destroy()


def run(state):
    root = tk.Tk()
    App(root, state)
    root.mainloop()
