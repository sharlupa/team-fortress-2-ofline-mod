"""Local desktop launcher. Tk is optional; the CLI works without a display."""
import logging
import sys
import queue
import threading
import time
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import ttk, filedialog, messagebox
from tkinter import font
from tkinter.scrolledtext import ScrolledText
from .storage import Save
from .discovery import discover, inspect_profile
from .session import maps, plan, launch, connect_client, clear_lock, terminate_server, client_executable, check_server
from .lifecycle import stop_server
from .cli import event_path, read_status, ready
from .setup_runtime import SetupCancelled, default_server, prepare_server, validate_target
from .navigation import navigation_message


class App:
    def __init__(self, root, state):
        self.root, self.state = root, Path(state).expanduser().resolve()
        self.save = Save(self.state/'profile.sqlite3')
        self.process = None
        self.lock = None
        self.ready_at = None
        self.connected = False
        self.stopping = None
        self.stopping_at = None
        self.preparing = None
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix='oc-setup')
        self.setup_cancel = threading.Event()
        self.setup_messages = queue.Queue()
        self.closing = False
        if font.nametofont('TkDefaultFont', root=root).measure('Играть') == 0:
            self.save.close()
            raise RuntimeError('Tk cannot render Cyrillic. Use Python with Unicode fonts and Tk 8.6+ (for example system Python).')
        root.title('TF2 Offline Casual · 0.1 alpha')
        root.geometry('1000x650')
        root.minsize(820, 600)
        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TFrame', background='#ede6d8')
        style.configure('TLabel', background='#ede6d8', foreground='#302b28', font=('DejaVu Sans', 10))
        style.configure('Title.TLabel', font=('DejaVu Sans', 21, 'bold'))
        style.configure('TButton', padding=8)
        shell = ttk.Frame(root, padding=22); shell.pack(fill='both', expand=True)
        ttk.Label(shell, text='OFFLINE CASUAL', style='Title.TLabel').pack(anchor='w')
        ttk.Label(shell, text='Запуск и настройка локального матча TF2').pack(anchor='w', pady=(4, 16))
        self.playtab = ttk.Frame(shell, padding=8)
        self.playtab.pack(fill='both', expand=True)
        prefs = self.save.get('launcher', {})
        detected = discover()['installs'] if not prefs.get('tf2') else []
        self.tf2 = tk.StringVar(value=prefs.get('tf2') or (detected[0] if detected else ''))
        server = default_server(self.state)
        if prefs.get('server'):
            try: server = validate_target(prefs['server'], self.tf2.get() or None)
            except (OSError, ValueError, RuntimeError): pass
        self.server = tk.StringVar(value=str(server))
        self.map = tk.StringVar(value=prefs.get('map', 'koth_viaduct'))
        self.performance = tk.StringVar(value=prefs.get('performance', 'balanced'))
        self.weapons = tk.BooleanVar(value=prefs.get('weapons', False))
        self.generate = tk.BooleanVar(value=True)
        self.warmup = tk.StringVar(value='0')
        self.minimum = tk.StringVar(value=str(prefs.get('minimum', 6)))
        self.maximum = tk.StringVar(value=str(prefs.get('maximum', 18)))
        self.status = tk.StringVar(value='Нажмите «Играть»: сервер и дополнения подготовятся автоматически. В первый раз нужны интернет и 20 ГиБ свободного места.')
        self._play()
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.after(1000, self.poll)

    def _play(self):
        panel = self.playtab
        panel.columnconfigure(1, weight=1)
        for row, label, variable in ((0, 'Сервер TF2 (app 232250)', self.server), (2, 'Клиент TF2 (app 440)', self.tf2)):
            ttk.Label(panel, text=label).grid(row=row, column=0, sticky='w', pady=5)
            ttk.Entry(panel, textvariable=variable).grid(row=row, column=1, sticky='ew', padx=10)
            ttk.Button(panel, text='Обзор…', command=lambda v=variable: self.browse(v)).grid(row=row, column=2)
        ttk.Label(panel, text='Создаётся автоматически отдельно от Steam-игры. Обычно менять этот путь не требуется.', wraplength=850).grid(row=1, column=0, columnspan=3, sticky='w', pady=(2, 12))
        ttk.Label(panel, text='Папка обычной Steam-игры: Team Fortress 2. Например, ~/.local/share/Steam/steamapps/common/Team Fortress 2', wraplength=850).grid(row=3, column=0, columnspan=3, sticky='w', pady=(2, 12))
        ttk.Label(panel, text='Карта').grid(row=4, column=0, sticky='w', pady=10)
        self.mapbox = ttk.Combobox(panel, textvariable=self.map)
        self.mapbox.grid(row=4, column=1, sticky='ew', padx=10)
        ttk.Button(panel, text='Найти карты', command=lambda: self.safe(self.load_maps)).grid(row=4, column=2)
        ttk.Label(panel, text='Производительность').grid(row=5, column=0, sticky='w', pady=5)
        ttk.Combobox(panel, textvariable=self.performance, values=['low', 'balanced', 'high'], state='readonly').grid(row=5, column=1, sticky='w', padx=10)
        limits = ttk.Frame(panel); limits.grid(row=6, column=0, columnspan=3, sticky='w', pady=10)
        for label, variable in [('Участники от', self.minimum), ('до', self.maximum), ('Прогрев, сек.', self.warmup)]:
            ttk.Label(limits, text=label).pack(side='left', padx=(0, 8))
            ttk.Entry(limits, width=5, textvariable=variable).pack(side='left', padx=(0, 15))
        ttk.Checkbutton(panel, text='Оружие через установленный Randomizer + TF Econ Data', variable=self.weapons).grid(row=7, column=0, columnspan=3, sticky='w')
        ttk.Checkbutton(panel, text='Создавать недостающую навигацию автоматически (первый запуск дольше)', variable=self.generate).grid(row=8, column=0, columnspan=3, sticky='w')
        actions = ttk.Frame(panel); actions.grid(row=9, column=0, columnspan=3, sticky='w', pady=14)
        ttk.Button(actions, text='Проверить папку', command=lambda: self.safe(self.check_paths)).pack(side='left', padx=(0, 8))
        self.play_button = ttk.Button(actions, text='Играть', command=lambda: self.safe(self.play))
        self.play_button.pack(side='left', padx=8)
        ttk.Button(actions, text='Остановить', command=lambda: self.safe(self.stop)).pack(side='left')
        ttk.Button(actions, text='Показать лог', command=lambda: self.safe(self.show_log)).pack(side='left', padx=8)
        ttk.Button(panel, text='Найти TF2 и импортировать доступные настройки', command=lambda: self.safe(self.do_import)).grid(row=10, column=0, columnspan=3, sticky='w')
        ttk.Label(panel, text='Штатный рюкзак и магазин TF2 ещё не подключены к локальному профилю.', wraplength=850).grid(row=11, column=0, columnspan=3, sticky='w', pady=(12, 0))
        ttk.Label(panel, textvariable=self.status, wraplength=850).grid(row=12, column=0, columnspan=3, sticky='w', pady=12)

    def safe(self, callback):
        try: callback()
        except Exception as error:
            logging.exception('GUI operation failed')
            messagebox.showerror('Offline Casual', str(error), parent=self.root)

    def show_log(self):
        window = tk.Toplevel(self.root)
        window.title('Журналы Offline Casual')
        window.geometry('950x550')
        body = ttk.Frame(window, padding=12); body.pack(fill='both', expand=True)
        selected = tk.StringVar(value='server.log')
        controls = ttk.Frame(body); controls.pack(fill='x')
        choice = ttk.Combobox(controls, textvariable=selected,
                              values=('server.log', 'setup.log', 'launcher.log'), state='readonly')
        choice.pack(side='left')
        path_label = ttk.Label(body, wraplength=900)
        path_label.pack(anchor='w', pady=8)
        text = ScrolledText(body, wrap='none', font=('DejaVu Sans Mono', 10))
        text.pack(fill='both', expand=True)

        def refresh(*_):
            path = self.state/selected.get()
            path_label.configure(text=str(path))
            try:
                with path.open('rb') as stream:
                    stream.seek(0, 2)
                    size = stream.tell()
                    stream.seek(max(0, size-65536))
                    content = stream.read(65536).decode('utf-8', errors='replace')
                if size > 65536: content = '[Показаны последние 64 КиБ журнала]\n'+content
            except OSError as error:
                content = f'Журнал пока недоступен:\n{error}'
            text.configure(state='normal')
            text.delete('1.0', 'end'); text.insert('1.0', content)
            text.see('end'); text.configure(state='disabled')

        ttk.Button(controls, text='Обновить', command=refresh).pack(side='left', padx=8)
        choice.bind('<<ComboboxSelected>>', refresh)
        refresh()

    def browse(self, variable):
        folder = filedialog.askdirectory(parent=self.root)
        if folder: variable.set(folder)

    def remember(self):
        self.save.put('launcher', {'server': self.server.get(), 'tf2': self.tf2.get(),
            'map': self.map.get(), 'performance': self.performance.get(), 'weapons': self.weapons.get(),
            'minimum': int(self.minimum.get()), 'maximum': int(self.maximum.get())})

    def load_maps(self):
        server = self.selected_server()
        try:
            names = [m['name'] for m in maps(server)]
        except ValueError:
            source = client_executable(Path(self.tf2.get())).parent/'tf/maps' if self.tf2.get().strip() else None
            names = sorted(p.stem for p in source.glob('*.bsp')) if source and source.is_dir() else ['koth_viaduct', 'pl_badwater', 'cp_dustbowl', 'ctf_2fort']
        self.mapbox['values'] = names
        self.status.set(f'Карт для выбора: {len(names)}. При первом запуске сервер подготовится автоматически; совместимость карт ещё не сертифицирована.')

    def play(self):
        if self.process or self.preparing or self.stopping: raise ValueError('Подготовка, остановка или матч уже запущены')
        warmup = int(self.warmup.get())
        if not 0 <= warmup <= 180: raise ValueError('Прогрев: 0..180 секунд')
        if not self.tf2.get().strip():
            raise ValueError('Укажите путь во втором поле «Клиент TF2 (app 440)», чтобы лаунчер запустил игру.')
        client = client_executable(Path(self.tf2.get())).parent
        self.tf2.set(str(client))
        server = Path(self.server.get()).expanduser().resolve() if self.server.get().strip() else default_server(self.state)
        self.server.set(str(server))
        self.start_options = dict(client=client, map=self.map.get(), performance=self.performance.get(),
                                  minimum=int(self.minimum.get()), maximum=int(self.maximum.get()),
                                  weapons=int(self.weapons.get()), auto_generate=int(self.generate.get()), warmup=warmup)
        # Validate cheap user settings before downloading a multi-gigabyte game.
        from .session import PERFORMANCE, valid_map
        valid_map(self.start_options['map'])
        cap = PERFORMANCE[self.start_options['performance']][0]
        if not 2 <= self.start_options['minimum'] <= self.start_options['maximum'] <= cap:
            raise ValueError(f'Количество участников должно быть от 2 до {cap}, минимум не больше максимума.')
        self.setup_cancel.clear()
        self.play_button.state(['disabled'])
        self.status.set('Проверяю локальный сервер. При первой установке начнётся загрузка.')
        self.preparing = self.worker.submit(prepare_server, server, self.state, client,
                                            self.setup_messages.put, self.setup_cancel)
        self.remember()

    def launch_prepared(self, server):
        options = self.start_options
        settings = plan(server, options['map'], options['performance'], options['minimum'], options['maximum'])
        settings.update(weapons=options['weapons'], auto_generate=options['auto_generate'])
        self.process, self.lock = launch(server, settings, self.state)
        self.active_server = server
        self.active_tf2 = str(options['client'])
        self.active_session = settings['session']
        self.active_warmup = options['warmup']
        self.ready_at, self.connected = None, False
        self.stopping_at = None
        self.server_exit = None
        self.started_at = time.monotonic()
        self.status.set('Сервер запускается; ожидаю ботов и навигацию. Генерация навигации при первом матче может занять несколько минут.')

    def stop(self):
        if self.preparing:
            self.setup_cancel.set()
            self.status.set('Останавливаю подготовку; уже скачанные файлы сохранятся.')
            return
        if self.stopping: return
        if not sys.platform.startswith('linux'):
            if self.process and self.process.poll() is None:
                self.stopping_at = self.stopping_at or time.monotonic()
                terminate_server(self.process, force=time.monotonic()-self.stopping_at > 10)
            return
        server = self.active_server if self.process else check_server(self.selected_server())
        self.play_button.state(['disabled'])
        self.status.set('Останавливаю процессы этой серверной папки. Проверяю также сервер, оставшийся от предыдущего окна.')
        self.stopping = self.worker.submit(stop_server, server)

    def poll(self):
        while True:
            try: message = self.setup_messages.get_nowait()
            except queue.Empty: break
            if not self.setup_cancel.is_set(): self.status.set(message)
        if self.preparing and self.preparing.done():
            future, self.preparing = self.preparing, None
            try:
                server = future.result()
                if not self.closing and not self.setup_cancel.is_set(): self.launch_prepared(server)
            except SetupCancelled as error:
                self.status.set(str(error))
            except Exception as error:
                logging.exception('Automatic server setup failed')
                self.status.set(str(error))
                if not self.closing: messagebox.showerror('Подготовка сервера', str(error), parent=self.root)
            if not self.process: self.play_button.state(['!disabled'])
        if self.stopping and self.stopping.done():
            future, self.stopping = self.stopping, None
            try:
                result = future.result()
                if self.process and self.process.poll() is None:
                    raise RuntimeError('Остановка процесса не подтверждена; серверная блокировка сохранена.')
                self.process = None
                self.lock = None
                if getattr(self, 'server_exit', None) is not None:
                    self.status.set(f'Сервер завершён: {self.server_exit}. Оставшиеся процессы остановлены. Лог: {self.state / "server.log"}. Кнопка «Показать лог» открывает его здесь.')
                else:
                    self.status.set(f'Сервер остановлен. Завершено процессов: {len(result["stopped_pids"])}. Можно снова нажать «Играть».')
            except Exception as error:
                logging.exception('Server stop failed')
                self.closing = False
                self.status.set(str(error))
                messagebox.showerror('Остановка сервера', str(error), parent=self.root)
            if not self.process: self.play_button.state(['!disabled'])
        if self.process and not self.stopping:
            try:
                if self.stopping_at and not sys.platform.startswith('linux'): self.stop()
                self.save.ingest(event_path(self.active_server))
                if self.process.poll() is not None:
                    code = self.process.returncode
                    self.server_exit = code
                    if sys.platform.startswith('linux'):
                        self.stop()  # Check/reap the wrapper's surviving server children too.
                    else:
                        terminate_server(self.process)
                        clear_lock(self.lock)
                        self.process = None
                        self.play_button.state(['!disabled'])
                    self.status.set(f'Сервер завершён: {code}. Проверяю оставшиеся процессы. Лог: {self.state / "server.log"}.')
                else:
                    status = read_status(self.active_server)
                    if status.get('session') == self.active_session:
                        if ready(status, self.active_session):
                            self.ready_at = self.ready_at or time.monotonic()
                            remaining = max(0, self.active_warmup - int(time.monotonic()-self.ready_at))
                            self.status.set(f'Сервер готов · ботов {status.get("bots", "0")} · прогрев {remaining} сек. · ошибки маршрутов {status.get("path_failures", "0")}')
                            if self.active_tf2 and not self.connected and remaining == 0:
                                connect_client(Path(self.active_tf2))
                                self.connected = True
                        elif status.get('nav_loaded') == '1':
                            self.status.set(f'Навигация готова · участники подключаются: {status.get("bots", "0")} ботов; цель {status.get("target", "?")} участников.')
                        else: self.status.set(navigation_message(status, bool(self.start_options['auto_generate'])))
                    elif time.monotonic()-self.started_at > 180:
                        self.status.set(f'Сервер ещё не подтвердил загрузку менеджера. Проверьте {self.state / "server.log"} и SourceMod error logs; автоматическое подключение пока не выполнено.')
            except Exception as error:
                logging.exception('Session polling failed')
                self.status.set(str(error))
        self.root.after(1000, self.poll)

    def selected_server(self):
        requested = Path(self.server.get()) if self.server.get().strip() else default_server(self.state)
        client = client_executable(Path(self.tf2.get())).parent if self.tf2.get().strip() else None
        root = validate_target(requested, client)
        self.server.set(str(root))
        return root

    def check_paths(self):
        root = self.selected_server()
        if self.tf2.get().strip():
            self.tf2.set(str(client_executable(Path(self.tf2.get())).parent))
        self.status.set(f'Путь сервера: {root}. Если файлов ещё нет, кнопка «Играть» установит сервер, Metamod, SourceMod и NavBot автоматически.')

    def do_import(self):
        found = discover()
        if not self.tf2.get() and found['installs']: self.tf2.set(found['installs'][0])
        if not self.tf2.get(): raise ValueError('TF2 не найдена автоматически; выберите каталог клиента')
        report = inspect_profile(Path(self.tf2.get()))
        self.save.put('local_import', report)
        self.remember()
        self.status.set('Импортированы доступные числовые настройки. Steam-инвентарь, ранг и комплекты недоступны; создан независимый профиль.')

    def close(self):
        self.closing = True
        if self.preparing:
            self.stop()
            self.root.after(200, self._continue_close)
            return
        if self.stopping:
            self.root.after(200, self._continue_close)
            return
        if self.process and (sys.platform.startswith('linux') or self.process.poll() is None):
            self.stop()
            self.root.after(200, self._continue_close)
            return
        if self.process and self.lock:
            terminate_server(self.process)
            clear_lock(self.lock)
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.save.close(); self.root.destroy()

    def _continue_close(self):
        if self.closing: self.close()


def run(state, auto_play=False):
    root = tk.Tk()
    app = App(root, state)
    if auto_play: root.after(300, lambda: app.safe(app.play))
    root.mainloop()
