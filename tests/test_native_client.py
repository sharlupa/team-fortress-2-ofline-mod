import hashlib
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from offline_casual.native_client import prepare_native_mod
from offline_casual.native_server import prepare_native_server


class NativeClientIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.client = self.root/'Steam TF2'
        self.config = self.client/'tf/cfg/config.cfg'
        self.config.parent.mkdir(parents=True)
        self.original = 'sensitivity "2.5"\ntf_training_has_prompted_for_training "2"\nrcon_password "private-fixture"\n'
        self.config.write_text(self.original)
        self.sdk = self.root/'sdk'
        outputs = self.sdk/'game/mod_tf'
        (outputs/'bin/linux64').mkdir(parents=True)
        (outputs/'steam.inf').write_text('ClientVersion=2000\n')
        for name in ('client.so', 'server.so'):
            (outputs/'bin/linux64'/name).write_bytes(b'nonexecutable fixture')
        self.state, self.engine = self.root/'save', self.root/'engine'

    def tearDown(self): self.temp.cleanup()

    def test_native_client_uses_server_game_name_and_independent_preferences(self):
        mod = prepare_native_mod(self.state, self.client, self.engine, self.sdk)
        self.assertEqual(mod.name, 'tf')
        self.assertNotEqual(mod, self.client/'tf')
        self.assertEqual(self.config.read_text(), self.original)
        imported = (mod/'cfg/config.cfg').read_text()
        self.assertIn('sensitivity "2.5"', imported)
        self.assertIn('tf_training_has_prompted_for_training "2"', imported)
        self.assertNotIn('private-fixture', imported)
        self.assertTrue((mod/'cfg/autoexec.cfg').is_file())
        self.assertIn(str(self.state/'native-inventory'), (mod/'gameinfo.txt').read_text())
        self.assertIn('"OC_INVENTORY"', (mod/'gameinfo.txt').read_text())
        from offline_casual.keyvalues import parse
        candidates = parse((mod/'offline_casual/armory_candidates.cfg').read_text())['OfflineArmoryCandidates']['items']
        self.assertTrue({'30','59','60','416','142','131'} <= candidates.keys())
        (mod/'cfg/config.cfg').write_text('sensitivity "4"\n')
        prepare_native_mod(self.state, self.client, self.engine, self.sdk)
        self.assertEqual((mod/'cfg/config.cfg').read_text(), 'sensitivity "4"\n')

    def test_native_mod_does_not_follow_a_symlink_into_the_steam_client(self):
        self.state.mkdir()
        (self.state/'native-client').symlink_to(self.client, target_is_directory=True)
        with self.assertRaises(ValueError):
            prepare_native_mod(self.state, self.client, self.engine, self.sdk)
        self.assertEqual(self.config.read_text(), self.original)

    def test_modified_owned_binary_is_retained(self):
        mod = prepare_native_mod(self.state, self.client, self.engine, self.sdk)
        binary = mod/'bin/linux64/client.so'
        binary.write_bytes(b'local user change')
        with self.assertRaises(ValueError):
            prepare_native_mod(self.state, self.client, self.engine, self.sdk)
        self.assertEqual(binary.read_bytes(), b'local user change')

    def test_inventory_mount_cannot_escape_into_steam(self):
        self.state.mkdir()
        (self.state/'native-inventory').symlink_to(self.client/'tf', target_is_directory=True)
        with self.assertRaises(ValueError):
            prepare_native_mod(self.state, self.client, self.engine, self.sdk)
        self.assertEqual(self.config.read_text(), self.original)

    def test_native_server_cannot_use_the_original_client_directory(self):
        with self.assertRaises(ValueError):
            prepare_native_server(self.client, self.state, self.client, sdk=self.sdk, engine=self.engine)

    def test_bundled_native_server_installs_pinned_addon_without_downloading(self):
        server = self.state/'runtime/native-server'
        bundled_addons = self.root/'bundled-addons'
        bundled_addons.mkdir()
        (self.engine/'bin/linux64').mkdir(parents=True)
        launcher = self.engine/'srcds_linux64'
        launcher.write_bytes(b'launcher fixture')
        (self.engine/'bin/linux64/engine_srv.so').write_bytes(b'engine fixture')
        archive = bundled_addons/'addon.tar.gz'
        addon = self.root/'fixture.smx'
        addon.write_bytes(b'addon fixture')
        with tarfile.open(archive, 'w:gz') as tar:
            tar.add(addon, 'addons/sourcemod/plugins/fixture.smx')
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        bundled_archive = archive.rename(bundled_addons/(digest+'.tar.gz'))
        lock_file = self.root/'runtime.json'
        lock_file.write_text(json.dumps({'addons': [{'name': 'fixture', 'sha256': digest}]}))
        with patch('offline_casual.native_server.LOCK_FILE', lock_file), \
             patch('offline_casual.native_server.download_asset') as download, \
             patch('offline_casual.native_server.run_steamcmd') as steamcmd:
            def prepare():
                return prepare_native_server(server, self.state, self.client, sdk=self.sdk,
                                             sdk_runtime=self.engine, engine=self.engine,
                                             bundled_addons=bundled_addons)

            self.assertEqual(prepare(), server)
            installed = server/'tf/addons/sourcemod/plugins/fixture.smx'
            self.assertEqual(installed.read_bytes(), addon.read_bytes())
            self.assertFalse((self.state/'downloads').exists())

            installed.unlink()
            bundled_archive.write_bytes(b'broken archive')
            with self.assertRaisesRegex(RuntimeError, 'отсутствует или повреждён'):
                prepare()

            (self.engine/'bin/linux64/engine_srv.so').unlink()
            with self.assertRaisesRegex(RuntimeError, 'отсутствует движок'):
                prepare()
            download.assert_not_called()
            steamcmd.assert_not_called()


if __name__ == '__main__': unittest.main()
