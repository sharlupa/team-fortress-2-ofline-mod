"""Local-only native store: atomic coin purchases and persistent item records."""
import hashlib
import json
import logging
import random
import re
import tempfile
import time
from pathlib import Path
from .keyvalues import dumps, parse

LOCAL_ITEM_BASE = 0x6000000000000000  # Below TF2's encoded base-item high bit.
STORE_CATEGORIES = {
    'case': ('Cases', 'Кейсы и сундуки', 25),
    'key': ('Tools', 'Ключи', 50),
    'weapon': ('Weapons', 'Оружие', 50),
    'taunt': ('Taunts', 'Таунты', 150),
}
MANN_CO_ITEMS = {kind: frozenset(ids) for kind, ids in
                 json.loads((Path(__file__).parent/'data/mann-co-store.json').read_text(encoding='utf-8')).items()}
CATALOG_KINDS = {*STORE_CATEGORIES, 'cosmetic'}
IDENTITY = re.compile(r'[a-f0-9]{16,32}\Z')


def atomic_cfg(path, payload):
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                     prefix='.economy-', delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(dumps(payload))
    temporary.replace(path)


def read_cfg(path, root, maximum):
    path = Path(path)
    if not path.exists():
        return None
    if path.is_symlink() or path.stat().st_size > maximum:
        raise ValueError('Invalid local economy file')
    return parse(path.read_text(encoding='utf-8'))[root]


class LocalEconomy:
    def __init__(self, folder, inventory, bridge, save):
        self.folder, self.inventory = Path(folder), Path(inventory)
        self.bridge, self.save = bridge, save
        self.catalog = {}
        self.armory = {}
        self.owned_weapons = set()
        self.owned_ready = False
        self.armory_dirty = False
        self.seen = None
        self.catalog_stamp = None
        self.import_stamp = None
        self.published = None
        self.last_poll = 0
        save.db.execute('CREATE TABLE IF NOT EXISTS native_receipts '
                        '(id TEXT PRIMARY KEY, request TEXT NOT NULL, result TEXT NOT NULL)')
        save.db.execute('CREATE TABLE IF NOT EXISTS native_item_data (id INTEGER PRIMARY KEY, data TEXT NOT NULL)')
        save.db.execute('CREATE TABLE IF NOT EXISTS native_imports (source_id TEXT PRIMARY KEY, item_id INTEGER NOT NULL)')
        save.db.commit()
        self.publish()

    def price(self, kind):
        default = STORE_CATEGORIES[kind][2]
        value = self.save.config.get('native_prices', {}).get(kind, default)
        if type(value) is not int or not 1 <= value <= 1000000:
            raise ValueError('Invalid local coin price')
        return value

    def load_catalog(self):
        path = self.folder/'store_catalog.cfg'
        if not path.exists():
            return
        stamp = (path.stat().st_mtime_ns, path.stat().st_size)
        if stamp == self.catalog_stamp:
            return
        raw = read_cfg(path, 'OfflineStoreCatalog', 4 * 1024 * 1024)
        if raw.get('bridge') != self.bridge:
            return
        entries = raw.get('items', {})
        if not isinstance(entries, dict) or len(entries) > 20000:
            raise ValueError('Invalid local catalog')
        catalog = {}
        compatible_keys = set()
        for key, entry in entries.items():
            if (not key.isdecimal() or not 0 < int(key) < 65535 or
                    not isinstance(entry, dict) or entry.get('kind') not in CATALOG_KINDS or
                    not isinstance(entry.get('name'), str) or not 0 < len(entry['name']) < 256):
                raise ValueError('Invalid local catalog item')
            index, kind = int(key), entry['kind']
            if kind == 'case':
                details = self.item_metadata(entry)
                if not details['drops'] or (details['requires_key'] and not details['keys']):
                    continue
                if details['requires_key']:
                    compatible_keys.update(details['keys'])
                catalog[index] = {'name': entry['name'], 'kind': kind, **details}
            elif kind == 'key' or index in MANN_CO_ITEMS.get(kind, ()):
                catalog[index] = {'name': entry['name'], 'kind': kind}
        catalog = {index: item for index, item in catalog.items()
                   if item['kind'] != 'key' or index in compatible_keys}
        armory = raw.get('armory') or {}
        if not isinstance(armory, dict) or len(armory) > 512:
            raise ValueError('Invalid starting armory')
        for key, entry in armory.items():
            if (not key.isdecimal() or not 0 < int(key) < 65535 or not isinstance(entry, dict) or
                    entry.get('kind') != 'weapon' or not isinstance(entry.get('name'), str) or
                    not 0 < len(entry['name']) < 256):
                raise ValueError('Invalid starting weapon')
        self.armory = {int(key): {'name': entry['name'], 'kind': 'weapon'} for key, entry in armory.items()}
        self.armory_dirty = True
        self.catalog = catalog
        self.catalog_stamp = stamp
        self.write_pricesheet()

    @staticmethod
    def item_metadata(entry):
        result = {}
        for key in ('series', 'position', 'requires_key'):
            if key in entry:
                value = str(entry[key])
                if not value.isdecimal() or int(value) > 65535:
                    raise ValueError('Invalid container metadata')
                result[key] = int(value)
        if entry.get('kind') == 'case':
            drops, keys = entry.get('drops') or {}, entry.get('keys') or {}
            if not isinstance(drops, dict) or not isinstance(keys, dict) or len(drops) > 10000 or len(keys) > 1000:
                raise ValueError('Invalid container contents')
            result['drops'] = {}
            result['keys'] = []
            for definition, details in drops.items():
                if not definition.isdecimal() or not 0 < int(definition) < 65535 or not isinstance(details, dict):
                    raise ValueError('Invalid container reward')
                quality = str(details.get('quality', 6))
                if not quality.isdecimal() or int(quality) > 14:
                    raise ValueError('Invalid container reward quality')
                result['drops'][int(definition)] = int(quality)
            for definition in keys:
                if not definition.isdecimal() or not 0 < int(definition) < 65535:
                    raise ValueError('Invalid container key')
                result['keys'].append(int(definition))
            result.setdefault('requires_key', bool(result['keys']))
        return result

    def import_containers(self):
        path = self.folder/'store_imports.cfg'
        if not path.exists():
            return
        stamp = (path.stat().st_mtime_ns, path.stat().st_size)
        if stamp == self.import_stamp:
            return
        raw = read_cfg(path, 'OfflineImportedContainers', 4 * 1024 * 1024)
        if raw.get('bridge') != self.bridge:
            return
        items = raw.get('items') or {}
        if not isinstance(items, dict) or len(items) > 10000:
            raise ValueError('Invalid imported containers')
        owned = raw.get('owned_weapons') or {}
        if not isinstance(owned, dict) or len(owned) > 20000 or any(
                not key.isdecimal() or not 0 <= int(key) < 65535 or value != '1' for key, value in owned.items()):
            raise ValueError('Invalid owned weapon list')
        # Each Steam ID is copied once. Opening removes only this independent
        # local row; the snapshot and the real Steam inventory remain intact.
        with self.save.db:
            for identity, entry in items.items():
                if (not identity.isdecimal() or not 0 < int(identity) < LOCAL_ITEM_BASE or
                        not isinstance(entry, dict) or entry.get('kind') not in ('case', 'key')):
                    raise ValueError('Invalid imported container')
                definition = str(entry.get('definition', ''))
                if not definition.isdecimal() or not 0 < int(definition) < 65535:
                    raise ValueError('Invalid imported definition')
                if self.save.db.execute('SELECT 1 FROM native_imports WHERE source_id=?', (identity,)).fetchone():
                    continue
                metadata = self.item_metadata(entry)
                metadata['kind'] = entry['kind']
                if entry['kind'] == 'case' and not metadata.get('drops'):
                    continue
                cursor = self.save.db.execute('INSERT INTO inventory(item,quality,created) VALUES(?,?,?)',
                                              ('tf2:' + definition, 'Unique', time.time()))
                row_id = cursor.lastrowid
                self.save.db.execute('INSERT INTO native_item_data VALUES(?,?)', (row_id, json.dumps(metadata)))
                self.save.db.execute('INSERT INTO native_imports VALUES(?,?)', (identity, row_id))
        self.import_stamp = stamp
        self.owned_weapons = {int(key) for key in owned}
        self.owned_ready = raw.get('inventory_ready') == '1' or 'owned_weapons' in raw
        self.armory_dirty = True

    def grant_starting_weapons(self):
        if not self.save.config.get('starting_player_armory', False):
            return
        if not self.armory_dirty or not self.owned_ready or not self.armory:
            return
        db = self.save.db
        try:
            db.execute('BEGIN IMMEDIATE')
            available = {int(row[0][4:]) for row in db.execute("SELECT item FROM inventory WHERE item LIKE 'tf2:%'")}
            available.update(self.owned_weapons)
            granted = []
            for definition, entry in sorted(self.armory.items()):
                if definition in available: continue
                cursor = db.execute('INSERT INTO inventory(item,quality,created) VALUES(?,?,?)',
                                    ('tf2:'+str(definition), 'Unique', time.time()))
                db.execute('INSERT INTO native_item_data VALUES(?,?)',
                           (cursor.lastrowid, json.dumps({**entry, 'source': 'starting_armory'})))
                granted.append(definition)
            if granted:
                self.save._history('native_starting_armory', {'definitions': granted, 'cost': 0})
            db.commit()
        except BaseException:
            db.rollback()
            raise
        self.armory_dirty = False

    def metadata(self, row):
        saved = self.save.db.execute('SELECT data FROM native_item_data WHERE id=?', (row['id'],)).fetchone()
        current = self.catalog.get(int(row['item'][4:]), {}) if row and row['item'].startswith('tf2:') else {}
        if saved:
            data = json.loads(saved['data'])
            # Upgrade cases bought before per-case contents were exported.
            if data.get('kind') == 'case' and not data.get('drops') and current.get('drops') and (
                    not data.get('series') or data.get('series') == current.get('series')):
                return {**current, **data, **{k: current[k] for k in ('drops', 'keys', 'requires_key') if k in current}}
            return data
        return current

    def write_pricesheet(self):
        prices = {kind: self.price(kind) for kind in STORE_CATEGORIES}
        sheet = {
            'offline_bridge': self.bridge,
            'categories': {category: {'label_token': label, 'default': int(kind == 'case')}
                           for kind, (category, label, _) in STORE_CATEGORIES.items()
                           if kind == 'case' or any(item['kind'] == kind for item in self.catalog.values())},
            'inventoryvalvegcpricesheet': {str(price): {'EUR': price} for price in prices.values()},
            'entries': {str(index): {'item_link': item['name'],
                                     'category_tags': STORE_CATEGORIES[item['kind']][0],
                                     'base_price': prices[item['kind']], 'quantity': 1}
                        for index, item in sorted(self.catalog.items())},
            'default_sort_type': 0,
        }
        atomic_cfg(self.folder/'store_prices.cfg', {'prices': sheet})

    def transact(self, request):
        if not isinstance(request, dict):
            raise ValueError('Invalid local purchase')
        request_id = request.get('id', '')
        if request.get('bridge') != self.bridge or not isinstance(request_id, str) or not IDENTITY.fullmatch(request_id):
            raise ValueError('Invalid local purchase identity')
        identity = self.bridge + ':' + request_id
        canonical = json.dumps(request, sort_keys=True)
        db = self.save.db
        try:
            db.execute('BEGIN IMMEDIATE')
            prior = db.execute('SELECT request,result FROM native_receipts WHERE id=?', (identity,)).fetchone()
            if prior:
                if prior['request'] != canonical:
                    raise ValueError('Local request ID was reused for different contents')
                db.commit()
                return json.loads(prior['result'])
            if request.get('action') == 'checkout':
                cart = request.get('cart', {})
                if not isinstance(cart, dict) or not 1 <= len(cart) <= 128:
                    raise ValueError('Корзина пуста или слишком велика')
                lines = []
                for key, quantity in cart.items():
                    if (not isinstance(key, str) or not key.isdecimal() or int(key) not in self.catalog or
                            not isinstance(quantity, str) or not quantity.isdecimal() or not 1 <= int(quantity) <= 100):
                        raise ValueError('Недопустимый предмет или количество')
                    lines.append((int(key), int(quantity)))
                if sum(q for _, q in lines) > 256:
                    raise ValueError('В корзине слишком много предметов')
                cost = sum(self.price(self.catalog[index]['kind']) * quantity for index, quantity in lines)
                if not db.execute('UPDATE profile SET coins=coins-? WHERE id=1 AND coins>=?', (cost, cost)).rowcount:
                    raise ValueError('Недостаточно средств')
                acquired = []
                for index, quantity in lines:
                    for _ in range(quantity):
                        cursor = db.execute('INSERT INTO inventory(item,quality,created) VALUES(?,?,?)',
                                            ('tf2:' + str(index), 'Unique', time.time()))
                        db.execute('INSERT INTO native_item_data VALUES(?,?)',
                                   (cursor.lastrowid, json.dumps(self.catalog[index])))
                        acquired.append(LOCAL_ITEM_BASE + cursor.lastrowid)
                result = {'cost': cost, 'items': acquired, 'message': 'Покупка завершена. Предметы добавлены в рюкзак.'}
            elif request.get('action') == 'open_case':
                result = self.unbox(request)
            else:
                raise ValueError('Unknown local store action')
            db.execute('INSERT INTO native_receipts VALUES(?,?,?)', (identity, canonical, json.dumps(result)))
            self.save._history('native_' + request['action'], result)
            db.commit()
            return result
        except BaseException:
            db.rollback()
            raise

    def unbox(self, request):
        db = self.save.db
        raw = request.get('item', '')
        if not isinstance(raw, str) or not raw.isdecimal():
            raise ValueError('Недопустимый локальный кейс')
        row_id = int(raw) - LOCAL_ITEM_BASE
        row = db.execute('SELECT * FROM inventory WHERE id=?', (row_id,)).fetchone()
        metadata = self.metadata(row) if row else {}
        if metadata.get('kind') != 'case':
            raise ValueError('Этот предмет не является локальным кейсом')
        allowed_keys = metadata.get('keys', [])
        key = None
        if metadata.get('requires_key', True) and not metadata.get('opening_included'):
            key = next((r for r in db.execute("SELECT * FROM inventory WHERE item LIKE 'tf2:%' ORDER BY id")
                        if self.metadata(r).get('kind') == 'key' and int(r['item'][4:]) in allowed_keys), None)
            if key is None:
                raise ValueError('Нужен подходящий локальный ключ именно для этого кейса')
        drops = metadata.get('drops', {})
        if not drops:
            raise ValueError('Содержимое этого кейса не найдено в схеме TF2')
        rng = random.SystemRandom()
        table = self.save.config.get('native_case_table', [{'quality': 'Unique', 'weight': 80},
            {'quality': 'Strange', 'weight': 18}, {'quality': 'Unusual', 'weight': 1, 'particle': 13},
            {'quality': 'Unusual', 'weight': 1, 'particle': 14}])
        if not table or any(e.get('quality') not in ('Unique', 'Strange', 'Unusual') or
                            type(e.get('weight')) not in (int, float) or not 0 < e['weight'] < 1000000 for e in table):
            raise ValueError('Invalid local case table')
        outcome = rng.choices(table, weights=[e['weight'] for e in table])[0]
        definition = int(rng.choice(list(drops)))
        forced = int(drops.get(str(definition), drops.get(definition, 6)))
        quality = {0: 'Normal', 1: 'Genuine', 3: 'Vintage', 5: 'Unusual', 6: 'Unique', 11: 'Strange'}.get(forced)
        quality = outcome['quality'] if forced in (0, 6) or quality is None else quality
        consumed = [row_id] + ([key['id']] if key else [])
        db.executemany('DELETE FROM inventory WHERE id=?', [(value,) for value in consumed])
        db.executemany('DELETE FROM native_item_data WHERE id=?', [(value,) for value in consumed])
        cursor = db.execute('INSERT INTO inventory(item,quality,effect,created) VALUES(?,?,?,?)',
                            ('tf2:' + str(definition), quality,
                             str(outcome['particle']) if quality == 'Unusual' and outcome.get('particle') else None, time.time()))
        return {'items': [LOCAL_ITEM_BASE + cursor.lastrowid], 'message': 'Кейс открыт. Награда добавлена в рюкзак.'}

    def publish(self):
        from .native_profile import sync_profile_snapshot, casual_level
        profile = sync_profile_snapshot(self.save, self.inventory)
        summary = self.save.summary()
        items = {}
        for row in summary['inventory']:
            if not row['item'].startswith('tf2:'):
                continue
            metadata = self.metadata(row)
            items[str(LOCAL_ITEM_BASE + row['id'])] = {
                'definition': row['item'][4:],
                'quality': {'Normal': 0, 'Genuine': 1, 'Vintage': 3, 'Unique': 6,
                            'Strange': 11, 'Unusual': 5}.get(row['quality'], 6),
                'series': metadata.get('series', 0),
                'position': metadata.get('position', 0),
                'opening_included': int(bool(metadata.get('opening_included'))),
                'particle': int(row['effect']) if row['effect'] and row['effect'].isdecimal() else 0,
            }
        hidden = {row['source_id']: 1 for row in self.save.db.execute('SELECT source_id FROM native_imports')}
        imported_xp = profile.get('casual_xp', 0)
        has_casual_rating = profile.get('has_casual_rating', imported_xp > 0)
        casual_xp = min(0xffffffff, imported_xp if has_casual_rating else summary['xp'])
        data = {'coins': summary['coins'], 'xp': summary['xp'], 'casual_xp': casual_xp,
                'casual_level': casual_level(casual_xp), 'items': items, 'hidden_imports': hidden}
        matches = self.save.matches()
        from .timed_drops import status as drop_status
        history = {'OfflineMatchHistory': {
            'bridge': self.bridge, 'coins': summary['coins'], 'xp': summary['xp'],
            'drops': drop_status(self.save),
            'matches': {str(i): match for i, match in enumerate(matches)}}}
        history_digest = hashlib.sha256(json.dumps(history, sort_keys=True).encode()).hexdigest()
        if history_digest != getattr(self, 'history_published', None):
            atomic_cfg(self.folder/'match_history.cfg', history)
            self.history_published = history_digest
        data['items_revision'] = hashlib.sha256(json.dumps([items, hidden], sort_keys=True).encode()).hexdigest()
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
        if digest == self.published:
            return
        data['revision'] = digest
        atomic_cfg(self.inventory/'local_items.cfg', {'OfflineLocalItems': data})
        atomic_cfg(self.folder/'store_state.cfg', {'OfflineStoreState': {'bridge': self.bridge, **data}})
        self.published = digest

    def poll(self):
        if time.monotonic() - self.last_poll < 0.3:
            return
        self.last_poll = time.monotonic()
        try:
            self.load_catalog()
            self.import_containers()
            self.grant_starting_weapons()
            from .timed_drops import grant as grant_timed_drops
            grant_timed_drops(self.save, self.armory)
            request = read_cfg(self.folder/'store_request.cfg', 'OfflineStoreRequest', 64 * 1024)
            if request is not None and not isinstance(request, dict):
                raise ValueError('Invalid local store request')
        except (ValueError, KeyError, OSError) as error:
            logging.warning('Cannot read local store bridge: %s', error)
            self.publish()
            return
        if request and request.get('bridge') == self.bridge and request.get('id') != self.seen:
            self.seen = request.get('id')
            try:
                result = self.transact(request)
                response = {'state': 'complete', **result}
                response['items'] = {str(v): '1' for v in result['items']}
            except ValueError as error:
                response = {'state': 'error', 'message': str(error)}
            self.publish()
            atomic_cfg(self.folder/'store_response.cfg', {'OfflineStoreResponse': {
                'bridge': self.bridge, 'id': self.seen or '', **response}})
        self.publish()
