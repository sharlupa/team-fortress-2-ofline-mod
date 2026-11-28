import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from offline_casual.keyvalues import parse
from offline_casual.native_profile import ensure_local_profile, snapshot_rating, sync_profile_snapshot, casual_level
from offline_casual.storage import Save


def varint(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128); value >>= 7
    return bytes(result) + bytes([value])


def rating_snapshot(owner, xp):
    item = b'\x08'+varint(owner & 0xffffffff)+b'\x10\x05\x18'+varint(xp)
    group = b'\x08'+varint(2007)+b'\x12'+varint(len(item))+item
    return b'\x09'+owner.to_bytes(8, 'little')+b'\x12'+varint(len(group))+group+b'\x19'+(1).to_bytes(8, 'little')


class NativeProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.save = Save(self.root/'save.sqlite3'); self.inventory = self.root/'inventory'; self.inventory.mkdir()

    def tearDown(self):
        self.save.close(); self.temp.cleanup()

    def test_fresh_local_identity_and_empty_cache_survive_restart_without_steam(self):
        with patch('subprocess.Popen') as start:
            owner = ensure_local_profile(self.inventory)
            original = (self.inventory/'inventory.bin').read_bytes()
            self.assertEqual(owner, ensure_local_profile(self.inventory))
        start.assert_not_called()
        self.assertEqual(snapshot_rating(original, owner), 0)
        result = sync_profile_snapshot(self.save, self.inventory)
        self.assertFalse(result['imported'])
        self.assertEqual(parse((self.inventory/'owner.cfg').read_text())['OfflineInventoryOwner']['source'], 'local')
        self.assertTrue(parse((self.inventory/'owner.cfg').read_text())['OfflineInventoryOwner']['steamid'].startswith('0x'))

    def test_legacy_decimal_local_identity_is_migrated_without_changing_the_snapshot(self):
        owner = ensure_local_profile(self.inventory)
        snapshot = (self.inventory/'inventory.bin').read_bytes()
        (self.inventory/'owner.cfg').write_text('"OfflineInventoryOwner" { "steamid" "'+str(owner)+'" "source" "local" }')
        self.assertEqual(ensure_local_profile(self.inventory), owner)
        parsed = parse((self.inventory/'owner.cfg').read_text())['OfflineInventoryOwner']
        self.assertEqual(parsed['steamid'], f'0x{owner:016X}')
        self.assertEqual((self.inventory/'inventory.bin').read_bytes(), snapshot)

    def test_import_updates_only_the_baseline_and_preserves_local_progress_and_coins(self):
        owner = ensure_local_profile(self.inventory)
        with self.save.db:
            self.save.db.execute('UPDATE profile SET xp=250,coins=10000')
        path = self.inventory/'inventory.bin'; path.write_bytes(rating_snapshot(owner, 18000))
        first = sync_profile_snapshot(self.save, self.inventory)
        self.assertEqual(first['casual_xp'], 18000)
        self.assertEqual(sync_profile_snapshot(self.save, self.inventory), first)
        path.write_bytes(rating_snapshot(owner, 19000))
        self.assertEqual(sync_profile_snapshot(self.save, self.inventory)['casual_xp'], 19000)
        self.assertEqual(self.save.summary()['xp'], 250)
        self.assertEqual(self.save.summary()['coins'], 10000)

    def test_bad_or_other_owner_snapshot_cannot_replace_saved_level(self):
        owner = ensure_local_profile(self.inventory)
        path = self.inventory/'inventory.bin'; path.write_bytes(rating_snapshot(owner, 18000))
        saved = sync_profile_snapshot(self.save, self.inventory)
        for broken in (rating_snapshot(owner+1, 999999), b'\x12\xff', b'\x00', b''):
            path.write_bytes(broken)
            with self.assertLogs(level='WARNING'):
                self.assertEqual(sync_profile_snapshot(self.save, self.inventory), saved)
            self.assertEqual(self.save.get('native_profile_import'), saved)
            self.assertEqual(path.read_bytes(), rating_snapshot(owner, 18000))

    def test_empty_refresh_without_a_backup_keeps_level_purchases_and_local_progress(self):
        owner = ensure_local_profile(self.inventory)
        path = self.inventory/'inventory.bin'; path.write_bytes(rating_snapshot(owner, 18000))
        saved = sync_profile_snapshot(self.save, self.inventory)
        self.save.buy('key')
        before = self.save.summary()
        (self.inventory/'inventory.last-good.bin').unlink()
        path.write_bytes(b'')
        with self.assertLogs(level='WARNING'):
            self.assertEqual(sync_profile_snapshot(self.save, self.inventory), saved)
        self.assertEqual(self.save.summary(), before)
        self.assertEqual(snapshot_rating(path.read_bytes(), owner), 0)
        self.assertTrue(list(self.inventory.glob('inventory.rejected-*.bin')))

    def test_casual_level_uses_valve_step_costs_and_prestige(self):
        self.assertEqual(casual_level(0), 1)
        self.assertEqual(casual_level(749), 1)
        self.assertEqual(casual_level(750), 2)
        self.assertEqual(casual_level(750*25), 26)
        self.assertEqual(casual_level(468640), 159)
        self.assertEqual(casual_level(2**32-1), 1200)

    def test_refresh_without_rating_keeps_last_casual_xp(self):
        owner = ensure_local_profile(self.inventory)
        path = self.inventory/'inventory.bin'
        path.write_bytes(rating_snapshot(owner, 484590))
        self.assertTrue(sync_profile_snapshot(self.save, self.inventory)['has_casual_rating'])
        # A subscription carrying an item group without any Casual rating.
        path.write_bytes(b'\x09' + owner.to_bytes(8, 'little') + b'\x12\x02\x08\x01')
        profile = sync_profile_snapshot(self.save, self.inventory)
        self.assertTrue(profile['has_casual_rating'])
        self.assertEqual(profile['casual_xp'], 484590)


if __name__ == '__main__': unittest.main()
