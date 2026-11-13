"""Provisioning tests use explicit miniature file/process fixtures, not TF2."""
import hashlib
import io
import json
import os
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from offline_casual.keyvalues import dumps
from offline_casual.setup_runtime import (SetupError, SetupCancelled, prepare_server,
    extract_archive, download_asset, run_steamcmd, default_server)


@unittest.skipUnless(sys.platform.startswith('linux'), 'Automatic setup currently targets Linux')
class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root/'state'
        self.server = default_server(self.state)
        self.archive = self.root/'addon.tar.gz'
        self.gamedata = 'tf/addons/sourcemod/gamedata/funcommands.games.txt'
        with tarfile.open(self.archive, 'w:gz') as tar:
            for name, data in [
                ('addons/sourcemod/extensions/x64/fixture.so', b'explicit test fixture, not an executable'),
                (self.gamedata.removeprefix('tf/'), b'"Games" { "#default" { } }\n'),
            ]:
                item = tarfile.TarInfo(name)
                item.size = len(data); item.mode = 0o644
                tar.addfile(item, io.BytesIO(data))
        self.asset = {'name': 'fixture', 'version': 'test', 'url': 'https://example.invalid/test.tar.gz',
                      'sha256': hashlib.sha256(self.archive.read_bytes()).hexdigest()}
        self.lock = {'server_app': 232250, 'addons': [self.asset]}

    def tearDown(self):
        self.temp.cleanup()

    def downloaded_server(self):
        (self.server/'tf/maps').mkdir(parents=True, exist_ok=True)
        (self.server/'srcds_run_64').write_text('fixture only')
        (self.server/'steamapps').mkdir(exist_ok=True)
        (self.server/'steamapps/appmanifest_232250.acf').write_text(dumps({'AppState': {'appid': '232250', 'StateFlags': '4'}}))

    def succeed(self, command, log, notify, cancel):
        self.assertEqual(command[command.index('+login')+1], 'anonymous')
        self.assertIn('+app_info_update', command)
        self.assertEqual(command[command.index('+force_install_dir')+1], str(self.server))
        self.downloaded_server()
        return 0, "Success! App '232250' fully installed."

    def provision(self, runner=None, **kwargs):
        with patch('offline_casual.setup_runtime.shutil.which', return_value='/fixture/steamcmd'), \
             patch('offline_casual.setup_runtime.download_asset', return_value=self.archive):
            return prepare_server(self.server, self.state, lock=self.lock, runner=runner or self.succeed, **kwargs)

    def test_retries_the_uploaded_missing_configuration_error(self):
        attempts = []
        def runner(command, log, notify, cancel):
            attempts.append(command)
            if len(attempts) == 1:
                return 0, "Connecting anonymously to Steam Public...OK\nERROR! Failed to install app '232250' (Missing configuration)"
            return self.succeed(command, log, notify, cancel)
        self.assertEqual(self.provision(runner), self.server)
        self.assertEqual(len(attempts), 2)
        record = json.loads((self.server/'.offline-casual-runtime.json').read_text())
        self.assertEqual(record['status'], 'ready')
        self.assertTrue((self.server/'tf/addons/sourcemod/plugins/offline_casual.smx').exists())

    def test_missing_configuration_never_becomes_fake_success(self):
        calls = []
        def runner(*args):
            calls.append(1)
            return 0, "ERROR! Failed to install app '232250' (Missing configuration)"
        with self.assertRaisesRegex(SetupError, 'трижды'):
            self.provision(runner)
        self.assertEqual(len(calls), 3)
        self.assertEqual(json.loads((self.server/'.offline-casual-runtime.json').read_text())['status'], 'incomplete')

    def test_success_text_without_installed_files_is_rejected(self):
        with self.assertRaises(SetupError):
            self.provision(lambda *args: (0, "Success! App '232250' fully installed."))

    def test_second_launch_is_offline_and_does_not_run_steamcmd(self):
        self.provision()
        with patch('offline_casual.setup_runtime.download_asset', side_effect=AssertionError('network requested')):
            result = prepare_server(self.server, self.state, lock=self.lock,
                                    runner=lambda *args: self.fail('SteamCMD must not run'))
        self.assertEqual(result, self.server)

    def test_stale_running_marker_is_recovered_before_offline_reuse(self):
        self.provision()
        marker = self.server/'.offline-casual-running'; marker.mkdir()
        (marker/'pid').write_text('2147483647')
        with patch('offline_casual.setup_runtime.download_asset', side_effect=AssertionError('network requested')):
            self.assertEqual(prepare_server(self.server, self.state, lock=self.lock), self.server)
        self.assertFalse(marker.exists())

    def test_existing_client_and_unrelated_nonempty_folder_are_preserved(self):
        game = self.root/'client'; game.mkdir()
        (game/'tf_linux64').write_bytes(b'original')
        with self.assertRaises(SetupError): prepare_server(game, self.state, lock=self.lock)
        self.assertEqual((game/'tf_linux64').read_bytes(), b'original')
        unrelated = self.root/'documents'; unrelated.mkdir()
        (unrelated/'note.txt').write_text('keep')
        with self.assertRaises(SetupError): prepare_server(unrelated, self.state, lock=self.lock)
        self.assertEqual((unrelated/'note.txt').read_text(), 'keep')

    def test_modified_addon_is_not_overwritten(self):
        self.provision()
        file = self.server/'tf/addons/sourcemod/extensions/x64/fixture.so'
        file.write_bytes(b'user modification')
        with self.assertRaisesRegex(SetupError, 'посторонний'):
            self.provision()
        self.assertEqual(file.read_bytes(), b'user modification')

    def test_owned_gamedata_change_does_not_reinstall_or_access_network(self):
        self.provision()
        file = self.server/self.gamedata
        original = file.read_bytes()
        file.write_bytes(b'"Games" { "#default" { "Keys" { "fixture" "updated" } } }\n')
        with patch('offline_casual.setup_runtime.download_asset', side_effect=AssertionError('network requested')):
            self.assertEqual(prepare_server(self.server, self.state, lock=self.lock,
                             runner=lambda *args: self.fail('SteamCMD must not run')), self.server)
        record = json.loads((self.server/'.offline-casual-runtime.json').read_text())
        self.assertEqual(record['files'][self.gamedata], hashlib.sha256(original).hexdigest())
        self.assertEqual(record['preserved_gamedata'][self.gamedata], hashlib.sha256(file.read_bytes()).hexdigest())
        self.assertIn(b'updated', file.read_bytes())

    def test_owned_gamedata_survives_recovery_from_the_reported_conflict(self):
        self.provision()
        file = self.server/self.gamedata; file.write_bytes(b'local updated gamedata fixture')
        manifest = self.server/'.offline-casual-runtime.json'
        record = json.loads(manifest.read_text()); record['status'] = 'incomplete'
        record['last_error'] = 'reported gamedata conflict fixture'
        manifest.write_text(json.dumps(record))
        messages = []
        self.assertEqual(self.provision(notify=messages.append), self.server)
        self.assertEqual(file.read_bytes(), b'local updated gamedata fixture')
        self.assertEqual(json.loads(manifest.read_text())['status'], 'ready')
        self.assertNotIn('last_error', json.loads(manifest.read_text()))
        self.assertTrue(any('Сохранена локальная gamedata' in message for message in messages))

    def test_unowned_gamedata_is_not_silently_adopted(self):
        self.downloaded_server()
        file = self.server/self.gamedata; file.parent.mkdir(parents=True)
        file.write_bytes(b'pre-existing unrelated gamedata')
        with self.assertRaisesRegex(SetupError, 'посторонний'):
            self.provision()
        self.assertEqual(file.read_bytes(), b'pre-existing unrelated gamedata')

    def test_owned_gamedata_symlink_cannot_escape_server(self):
        self.provision()
        file = self.server/self.gamedata; file.unlink()
        outside = self.root/'outside.txt'; outside.write_bytes(b'keep outside')
        file.symlink_to(outside)
        with self.assertRaisesRegex(SetupError, 'выходит'):
            self.provision()
        self.assertEqual(outside.read_bytes(), b'keep outside')

    def test_gamedata_change_does_not_allow_modified_binaries(self):
        self.provision()
        (self.server/self.gamedata).write_bytes(b'updated gamedata')
        binary = self.server/'tf/addons/sourcemod/extensions/x64/fixture.so'
        binary.write_bytes(b'modified binary fixture')
        with self.assertRaisesRegex(SetupError, 'посторонний'):
            self.provision()
        self.assertEqual(binary.read_bytes(), b'modified binary fixture')

    def test_removed_manager_is_restored_on_next_play(self):
        self.provision()
        from offline_casual.session import uninstall
        self.assertEqual(uninstall(self.server), [])
        self.provision()
        self.assertTrue((self.server/'tf/addons/sourcemod/plugins/offline_casual.smx').is_file())

    def test_modified_manager_is_preserved_and_blocks_launch(self):
        self.provision()
        file = self.server/'tf/addons/sourcemod/plugins/offline_casual.smx'
        file.write_bytes(b'user modification')
        with self.assertRaisesRegex(ValueError, 'modified'):
            self.provision()
        self.assertEqual(file.read_bytes(), b'user modification')

    def test_cancelled_first_attempt_can_be_retried(self):
        cancel = threading.Event(); cancel.set()
        with self.assertRaises(SetupCancelled): self.provision(cancel=cancel)
        cancel.clear()
        self.assertEqual(self.provision(cancel=cancel), self.server)

    def test_unrelated_private_steamcmd_directory_is_preserved(self):
        tool = self.state/'runtime/steamcmd'; tool.mkdir(parents=True)
        note = tool/'note.txt'; note.write_text('keep')
        self.lock['steamcmd'] = self.asset
        with patch('offline_casual.setup_runtime.shutil.which', return_value=None), \
             patch('offline_casual.setup_runtime.download_asset', return_value=self.archive):
            with self.assertRaisesRegex(SetupError, 'посторонние'):
                prepare_server(self.server, self.state, lock=self.lock)
        self.assertEqual(note.read_text(), 'keep')

    def test_low_disk_space_can_be_retried_after_space_is_freed(self):
        usage = type('Usage', (), {'free': 1})()
        with patch('offline_casual.setup_runtime.shutil.disk_usage', return_value=usage):
            with self.assertRaisesRegex(SetupError, '20 ГиБ'): self.provision()
        self.assertEqual(self.provision(), self.server)

    def test_archive_traversal_and_symlinks_are_rejected_before_extracting(self):
        for name, kind in [('../escape', tarfile.REGTYPE), ('link', tarfile.SYMTYPE)]:
            archive = self.root/'bad.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                entry = tarfile.TarInfo(name); entry.type = kind; entry.linkname = '../../escape'
                tar.addfile(entry)
            with self.assertRaises(SetupError): extract_archive(archive, self.root/'stage')
            self.assertFalse((self.root/'escape').exists())

    def test_checksum_mismatch_is_not_installed(self):
        class Response(io.BytesIO): headers = {'Content-Length': '3'}
        asset = dict(self.asset, sha256='0'*64)
        with patch('offline_casual.setup_runtime.urllib.request.urlopen', return_value=Response(b'bad')):
            with self.assertRaisesRegex(SetupError, 'сумма'): download_asset(asset, self.root/'cache', lambda x: None)
        self.assertFalse((self.root/'cache'/('0'*64+'.tar.gz')).exists())

    def test_cached_packages_do_not_access_network(self):
        cache = self.root/'cache'; cache.mkdir()
        expected = cache/(self.asset['sha256']+'.tar.gz')
        expected.write_bytes(self.archive.read_bytes())
        with patch('offline_casual.setup_runtime.urllib.request.urlopen', side_effect=AssertionError('network')):
            self.assertEqual(download_asset(self.asset, cache, lambda x: None), expected)

    def test_cancel_interrupts_a_silent_child_process(self):
        cancel = threading.Event()
        timer = threading.Timer(.2, cancel.set); timer.start()
        start = time.monotonic()
        try:
            with self.assertRaises(SetupCancelled):
                run_steamcmd([sys.executable, '-c', 'import time; time.sleep(30)'],
                             self.root/'run.log', lambda x: None, cancel)
        finally:
            timer.cancel()
        self.assertLess(time.monotonic()-start, 5)


if __name__ == '__main__': unittest.main()
