"""Independent SQLite save, atomic purchases and idempotent server event rewards."""
import json
import logging
import math
import random
import sqlite3
import time
from pathlib import Path

DEFAULT_ECONOMY = Path(__file__).parent / 'data/economy.json'
REWARDS = {'kill': (8, 1), 'assist': (5, 1), 'capture': (30, 5),
           'defend': (15, 2), 'heal': (4, 1), 'participation': (10, 2), 'win': (50, 10),
           'match_complete': (0, 15)}


class Save:
    def __init__(self, path: Path, economy: Path = DEFAULT_ECONOMY):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.config = json.loads(Path(economy).read_text(encoding='utf-8'))
        table = self.config['case_table']
        if not table or any(type(e['weight']) not in (int, float) or
                            not math.isfinite(e['weight']) or e['weight'] <= 0 for e in table):
            raise ValueError('Case weights must be positive finite numbers')
        for product in self.config['products'].values():
            if type(product['price']) is not int or product['price'] < 0:
                raise ValueError('Invalid product price')
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        version = self.db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1):
            self.db.close()
            raise ValueError(f'Unsupported save schema {version}')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS profile(id INTEGER PRIMARY KEY CHECK(id=1),
            coins INTEGER NOT NULL CHECK(coins>=0), xp INTEGER NOT NULL CHECK(xp>=0));
          CREATE TABLE IF NOT EXISTS inventory(id INTEGER PRIMARY KEY AUTOINCREMENT,
            item TEXT NOT NULL, quality TEXT NOT NULL, effect TEXT, created REAL NOT NULL);
          CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, action TEXT, detail TEXT, created REAL);
          CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, kind TEXT, payload TEXT);
          CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS bot_profiles(id INTEGER PRIMARY KEY, payload TEXT NOT NULL);
          PRAGMA user_version=1;
        ''')
        from .match_history import create_tables
        create_tables(self.db)
        from .timed_drops import create_table
        create_table(self.db)
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO profile VALUES(1,?,0)',
                            (self.config['starting_coins'],))

    def close(self):
        self.db.close()

    def summary(self):
        row = dict(self.db.execute('SELECT coins,xp FROM profile').fetchone())
        row['level'] = 1 + row['xp'] // 1000
        row['inventory'] = [dict(r) for r in self.db.execute('SELECT * FROM inventory ORDER BY id DESC')]
        return row

    def get(self, key, default=None):
        row = self.db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return default if row is None else json.loads(row[0])

    def put(self, key, value):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, json.dumps(value)))

    def pool(self, seed=440, size=512):
        from .profiles import bot_names, generate_pool, legacy_bot_name
        try:
            self.db.execute('BEGIN IMMEDIATE')
            profiles = [json.loads(row[0]) for row in self.db.execute('SELECT payload FROM bot_profiles ORDER BY id')]
            if not profiles:
                profiles = generate_pool(seed, size)
                self.db.executemany('INSERT INTO bot_profiles VALUES(?,?)',
                                    [(p['id'], json.dumps(p)) for p in profiles])
            else:
                legacy = [profile for profile in profiles if legacy_bot_name(profile)]
                if legacy:
                    used = {profile['name'].casefold() for profile in profiles}
                    available = bot_names(seed)
                    for profile in legacy:
                        name = next(name for name in available if name.casefold() not in used)
                        profile['name'] = name
                        used.add(name.casefold())
                    self.db.executemany('UPDATE bot_profiles SET payload=? WHERE id=?',
                                        [(json.dumps(p), p['id']) for p in legacy])
                    if size > 256 and [p['id'] for p in profiles] == list(range(256)):
                        added = generate_pool(seed, size)[256:]
                        for profile in added:
                            if profile['name'].casefold() in used:
                                profile['name'] = next(name for name in available if name.casefold() not in used)
                            used.add(profile['name'].casefold())
                        self.db.executemany('INSERT INTO bot_profiles VALUES(?,?)',
                                            [(p['id'], json.dumps(p)) for p in added])
                        profiles.extend(added)
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        return profiles

    def _history(self, action, detail):
        self.db.execute('INSERT INTO history(action,detail,created) VALUES(?,?,?)',
                        (action, json.dumps(detail, ensure_ascii=False), time.time()))

    def buy(self, product):
        info = self.config['products'].get(product)
        if info is None:
            raise ValueError('Unknown product')
        with self.db:
            changed = self.db.execute('UPDATE profile SET coins=coins-? WHERE id=1 AND coins>=?',
                                      (info['price'], info['price'])).rowcount
            if not changed:
                raise ValueError('Недостаточно локальной валюты')
            cursor = self.db.execute('INSERT INTO inventory(item,quality,created) VALUES(?,?,?)',
                                     (product, 'Unique', time.time()))
            self._history('purchase', {'item': product, 'cost': info['price']})
            return cursor.lastrowid

    def open_case(self, rng=None):
        rng = rng or random.SystemRandom()
        # Acquire the write lock before reading consumables (multiple launcher processes).
        try:
            self.db.execute('BEGIN IMMEDIATE')
            selected = []
            for item in ('case', 'key'):
                row = self.db.execute('SELECT id FROM inventory WHERE item=? ORDER BY id LIMIT 1', (item,)).fetchone()
                if row is None:
                    raise ValueError('Нужны локальные кейс и ключ')
                selected.append(row[0])
            entry = rng.choices(self.config['case_table'], weights=[r['weight'] for r in self.config['case_table']])[0]
            self.db.executemany('DELETE FROM inventory WHERE id=?', [(i,) for i in selected])
            self.db.execute('INSERT INTO inventory(item,quality,effect,created) VALUES(?,?,?,?)',
                            (entry['item'], entry['quality'], entry['effect'], time.time()))
            self._history('unbox', entry)
            self.db.commit()
            return entry
        except BaseException:
            self.db.rollback()
            raise

    def reward(self, event):
        """One local owner; plugin emits only human host events. No Steam identity import."""
        from .match_history import KINDS, validate_context, record
        if (not isinstance(event, dict) or event.get('kind') not in REWARDS.keys() | KINDS or
                not isinstance(event.get('id'), str) or not 1 <= len(event['id']) <= 160):
            raise ValueError('Invalid reward event')
        contextual = validate_context(event)
        xp, coins = REWARDS.get(event['kind'], (0, 0))
        with self.db:
            if not self.db.execute('INSERT OR IGNORE INTO events VALUES(?,?,?)',
                                   (event['id'], event['kind'], json.dumps(event))).rowcount:
                return False
            self.db.execute('UPDATE profile SET coins=coins+?,xp=xp+? WHERE id=1', (coins, xp))
            if contextual:
                record(self.db, event, xp, coins)
        return True

    def matches(self, limit=20):
        from .match_history import recent
        return recent(self.db, limit)

    def ingest(self, path: Path):
        path = Path(path).resolve()
        if not path.exists():
            return 0
        stat = path.stat()
        cursor_key = 'cursor:' + str(path)
        saved = self.get(cursor_key, {})
        identity = [stat.st_dev, stat.st_ino]
        offset = saved.get('offset', 0) if saved.get('identity') == identity else 0
        if offset > stat.st_size:
            offset = 0
        count = 0
        with path.open('rb') as stream:
            stream.seek(offset)
            while line := stream.readline():
                # A concurrently written final record is retried on the next pass.
                if not line.endswith(b'\n'):
                    break
                if line.strip():
                    try:
                        count += bool(self.reward(json.loads(line)))
                    except (ValueError, TypeError, UnicodeDecodeError):
                        logging.warning('Skipped malformed local reward record at %s offset %d', path, offset)
                offset = stream.tell()
        if offset != saved.get('offset') or identity != saved.get('identity'):
            self.put(cursor_key, {'identity': identity, 'offset': offset})
        return count

    def backup(self, destination: Path):
        destination = Path(destination)
        if destination.resolve() == self.path.resolve() or destination.exists():
            raise ValueError('Backup destination must be a new file')
        destination.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(destination) as copy:
            self.db.backup(copy)

    def export(self, destination: Path):
        data = {'schema_version': 1, 'profile': self.summary(),
                'settings': {r[0]: json.loads(r[1]) for r in self.db.execute('SELECT * FROM settings')},
                'history': [dict(r) for r in self.db.execute('SELECT * FROM history')],
                'matches': [dict(r) for r in self.db.execute('SELECT * FROM matches ORDER BY started')],
                'match_rounds': [dict(r) for r in self.db.execute('SELECT * FROM match_rounds ORDER BY created')],
                'timed_drops': [dict(r) for r in self.db.execute('SELECT * FROM native_timed_drops ORDER BY ordinal')],
                'bot_profiles': [json.loads(r[0]) for r in self.db.execute('SELECT payload FROM bot_profiles')]}
        with Path(destination).open('x', encoding='utf-8') as file:
            json.dump(data, file, ensure_ascii=False, indent=2)

    def set_level(self, level: int):
        if type(level) is not int or not 1 <= level <= 150:
            raise ValueError('Initial local level must be 1..150')
        with self.db:
            self.db.execute('UPDATE profile SET xp=? WHERE id=1', ((level-1)*1000,))
            self._history('set_local_level', {'level': level})
