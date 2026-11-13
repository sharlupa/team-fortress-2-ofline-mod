import hashlib
import tempfile
import unittest
from pathlib import Path
from offline_casual.discovery import discover, inspect_profile
from offline_casual.keyvalues import dumps


class DiscoveryTests(unittest.TestCase):
    def test_library_discovery_and_import_are_read_only(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            steam = root/'Steam'; lib = root/'Another Library'
            (steam/'steamapps').mkdir(parents=True)
            game = lib/'steamapps/common/Team Fortress 2'
            (game/'tf/cfg').mkdir(parents=True)
            cfg = game/'tf/cfg/config.cfg'
            cfg.write_text('sensitivity "2.5"\nvolume "0.6"\nrcon_password "NEVER_IMPORT"\nbind f1 "quit"\n')
            (steam/'steamapps/libraryfolders.vdf').write_text(dumps({'libraryfolders': {'1': {'path': str(lib)}}}))
            (lib/'steamapps/appmanifest_440.acf').write_text(dumps({'AppState': {'installdir': 'Team Fortress 2'}}))
            before = hashlib.sha256(cfg.read_bytes()).hexdigest()
            found = discover([steam])
            self.assertEqual(found['installs'], [str(game)])
            imported = inspect_profile(game)
            self.assertEqual(imported['settings'], {'sensitivity': 2.5, 'volume': .6})
            self.assertIn('Steam inventory', imported['unavailable'])
            self.assertNotIn('NEVER_IMPORT', str(imported))
            self.assertEqual(before, hashlib.sha256(cfg.read_bytes()).hexdigest())

    def test_malicious_install_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root/'steamapps').mkdir()
            (root/'steamapps/appmanifest_440.acf').write_text(dumps({'AppState': {'installdir': '../../escape'}}))
            result = discover([root])
            self.assertEqual(result['installs'], [])
            self.assertEqual(len(result['warnings']), 1)


if __name__ == '__main__': unittest.main()
