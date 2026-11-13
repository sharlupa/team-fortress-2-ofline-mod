import json
import tempfile
import unittest
from pathlib import Path
from offline_casual.support import support_report, cache_tf2_data


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.game = self.root/'game'
        (self.game/'tf/scripts/items').mkdir(parents=True)
        (self.game/'tf/steam.inf').write_text('PatchVersion=123\nappID=440\npassword=PRIVATE_SENTINEL\n')
        (self.game/'tf/cfg').mkdir()
        (self.game/'tf/cfg/config.cfg').write_text('rcon_password OTHER_PRIVATE_SENTINEL')

    def tearDown(self):
        self.temp.cleanup()

    def test_report_reads_only_whitelisted_data(self):
        result = support_report(tf2=self.game/'tf')
        self.assertEqual(result['tf2']['steam_version'], {'PatchVersion': '123', 'appID': '440'})
        self.assertNotIn('PRIVATE_SENTINEL', json.dumps(result))
        self.assertFalse(result['server']['selected'])

    def test_missing_store_and_schema_are_not_fabricated(self):
        result = cache_tf2_data(self.game, self.root/'cache')
        self.assertEqual(result['files'], {})
        self.assertEqual(len(result['missing']), 2)
        self.assertFalse(result['live_store_data'])

    def test_snapshot_preserves_source_and_does_not_claim_live_prices(self):
        schema = self.game/'tf/scripts/items/items_game.txt'
        schema.write_text('"items_game" {"items" {}}')
        before = schema.read_bytes()
        result = cache_tf2_data(self.game, self.root/'cache')
        entry = result['files']['items_game.txt']
        self.assertEqual((self.root/'cache'/entry['file']).read_bytes(), before)
        self.assertEqual(schema.read_bytes(), before)
        self.assertFalse(result['live_store_data'])
        self.assertTrue(Path(result['manifest_path']).exists())
        with self.assertRaises(ValueError): cache_tf2_data(self.game, self.game/'tf/cache')
