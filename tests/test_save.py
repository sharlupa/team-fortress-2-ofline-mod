import json
import random
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from offline_casual.storage import Save


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name)/'profile.sqlite3'
        self.save = Save(self.path)

    def tearDown(self):
        self.save.close()
        self.temp.cleanup()

    def test_failed_unbox_keeps_consumables_and_balance(self):
        self.save.buy('case')
        before = self.save.summary()
        with self.assertRaises(ValueError): self.save.open_case()
        self.assertEqual(self.save.summary(), before)

    def test_unbox_survives_restart(self):
        self.save.buy('case'); self.save.buy('key')
        reward = self.save.open_case(random.Random(12))
        self.save.close(); self.save = Save(self.path)
        result = self.save.summary()
        self.assertEqual(result['coins'], 425)
        self.assertEqual(len(result['inventory']), 1)
        self.assertEqual(result['inventory'][0]['quality'], reward['quality'])

    def test_rng_failure_rolls_back_transaction(self):
        class BrokenRng:
            def choices(self, *args, **kwargs): raise RuntimeError('entropy failure')
        self.save.buy('case'); self.save.buy('key')
        before = self.save.summary()
        with self.assertRaises(RuntimeError): self.save.open_case(BrokenRng())
        self.assertEqual(before, self.save.summary())

    def test_concurrent_buy_does_not_overspend(self):
        def buy(_):
            save = Save(self.path)
            try:
                save.buy('plain_hat')
                return True
            except ValueError: return False
            finally: save.close()
        with ThreadPoolExecutor(max_workers=6) as pool:
            successes = list(pool.map(buy, range(12)))
        self.assertEqual(sum(successes), 5)
        self.assertEqual(self.save.summary()['coins'], 0)
        self.assertEqual(len(self.save.summary()['inventory']), 5)

    def test_concurrent_unbox_consumes_once(self):
        self.save.buy('key'); self.save.buy('case')
        def unbox(_):
            save = Save(self.path)
            try: save.open_case(); return True
            except ValueError: return False
            finally: save.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(unbox, range(4))), 1)
        self.assertEqual(len(self.save.summary()['inventory']), 1)

    def test_duplicate_events_and_partial_write(self):
        log = Path(self.temp.name)/'events.jsonl'
        line = json.dumps({'id': 'match1:1', 'kind': 'capture'})
        log.write_text(line)
        self.assertEqual(self.save.ingest(log), 0)
        with log.open('a') as f: f.write('\n')
        self.assertEqual(self.save.ingest(log), 1)
        self.assertEqual(self.save.ingest(log), 0)
        log.write_text(line+'\n')
        self.assertEqual(self.save.ingest(log), 0)
        self.assertEqual(self.save.summary()['xp'], 30)

    def test_rotated_journal_replays_without_double_reward(self):
        log = Path(self.temp.name)/'events.jsonl'
        first = json.dumps({'id': 'a:1', 'kind': 'kill'})+'\n'
        second = json.dumps({'id': 'b:1', 'kind': 'win'})+'\n'
        log.write_text(first)
        self.assertEqual(self.save.ingest(log), 1)
        log.rename(log.with_suffix('.old'))
        log.write_text(first+second)
        self.assertEqual(self.save.ingest(log), 1)
        self.assertEqual(self.save.summary()['xp'], 58)

    def test_crash_corruption_does_not_block_later_rewards(self):
        log = Path(self.temp.name)/'events.jsonl'
        log.write_text('{"id":"partial\n\n[]\n'+json.dumps({'id': 'valid:1', 'kind': 'kill'})+'\n')
        with self.assertLogs(level='WARNING'):
            self.assertEqual(self.save.ingest(log), 1)
        self.assertEqual(self.save.summary()['xp'], 8)
        self.assertEqual(self.save.ingest(log), 0)

    def test_backup_contains_wal_and_full_profiles(self):
        self.save.reward({'id': 'test:1', 'kind': 'win'})
        pool = self.save.pool()
        backup = self.path.with_name('backup.sqlite3')
        self.save.backup(backup)
        copy = Save(backup)
        self.assertEqual(copy.summary(), self.save.summary())
        self.assertEqual(copy.pool(seed=999), pool)
        copy.close()
        with self.assertRaises(ValueError): self.save.backup(backup)

    def test_export_is_independent_and_never_overwrites(self):
        output = Path(self.temp.name)/'export.json'
        self.save.put('test', 'value')
        self.save.export(output)
        self.assertEqual(json.loads(output.read_text())['settings']['test'], 'value')
        with self.assertRaises(FileExistsError): self.save.export(output)

    def test_future_save_version_is_rejected(self):
        self.save.db.execute('PRAGMA user_version=9')
        with self.assertRaises(ValueError): Save(self.path)

    def test_unknown_product_and_reward_are_rejected(self):
        before = self.save.summary()
        with self.assertRaises(ValueError): self.save.buy('steam_wallet')
        with self.assertRaises(ValueError): self.save.reward({'id': '1', 'kind': 'made_up'})
        self.assertEqual(before, self.save.summary())

    def test_initial_level_is_local_and_validated(self):
        self.save.set_level(42)
        self.assertEqual(self.save.summary()['level'], 42)
        self.assertEqual(self.save.summary()['coins'], 500)
        with self.assertRaises(ValueError): self.save.set_level(0)

    def test_concurrent_pool_initialization_preserves_one_pool(self):
        def pool(seed):
            save = Save(self.path)
            try: return save.pool(seed=seed)
            finally: save.close()
        with ThreadPoolExecutor(max_workers=4) as executor:
            pools = list(executor.map(pool, range(4)))
        self.assertTrue(all(p == pools[0] for p in pools))
        self.assertEqual(len(pools[0]), 512)

    def test_legacy_pool_grows_and_preserves_saved_profiles(self):
        from offline_casual.profiles import generate_pool
        old = generate_pool(440, 256)
        for profile in old:
            profile['name'] = f'Copper_{profile["id"]:03d}'
        old[1]['name'] = 'My regular teammate'
        with self.save.db:
            self.save.db.executemany('INSERT INTO bot_profiles VALUES(?,?)',
                                     ((p['id'], json.dumps(p)) for p in old))
        new = self.save.pool()
        self.assertEqual(len(new), 512)
        self.assertEqual(len({p['name'].casefold() for p in new}), 512)
        self.assertEqual(new[1], old[1])
        self.assertNotEqual(new[0]['name'], old[0]['name'])
        self.assertEqual({**new[0], 'name': old[0]['name']}, old[0])
        self.assertEqual(self.save.pool(seed=999), new)


if __name__ == '__main__': unittest.main()
