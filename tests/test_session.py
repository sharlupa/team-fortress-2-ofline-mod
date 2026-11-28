import json
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from offline_casual import keyvalues
from offline_casual.profiles import generate_pool, difficulty_config, pool_config
from offline_casual.session import (check_server, install, uninstall, plan, launch,
                                    clear_lock, terminate_server, maps, client_executable, server_executable)
from offline_casual.storage import Save
from offline_casual.cli import ready


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.server = self.root/'dedicated'
        (self.server/'tf/maps').mkdir(parents=True)
        self.exe = self.server/('srcds_win64.exe' if os.name == 'nt' else 'srcds_run_64')
        self.exe.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
        self.exe.chmod(0o755)
        (self.server/'tf/maps/koth_viaduct.bsp').write_bytes(b'fixture, not a real BSP')
        self.plugin = self.root/'plugin.smx'; self.plugin.write_bytes(b'fixture plugin')
        self.save = Save(self.root/'save.sqlite3')

    def tearDown(self):
        self.save.close(); self.temp.cleanup()

    def test_real_client_install_is_refused(self):
        (self.server/'tf_win64.exe').touch()
        with self.assertRaises(ValueError): install(self.server, self.save, plugin=self.plugin)
        self.assertFalse((self.server/'.offline-casual-install.json').exists())

    def test_nested_server_is_refused(self):
        with self.assertRaises(ValueError): check_server(self.server, self.root)

    def test_server_tf_folder_or_executable_is_normalized(self):
        self.assertEqual(check_server(self.server/'tf'), self.server)
        self.assertEqual(check_server(self.exe), self.server)
        self.assertEqual(maps(self.server/'tf')[0]['name'], 'koth_viaduct')

    @unittest.skipIf(os.name == 'nt', 'Linux architecture selection')
    def test_x64_wrapper_wins_over_legacy_script_and_direct_binary(self):
        (self.server/'srcds_run').write_text('#!/bin/sh\nexit 99\n')
        (self.server/'srcds_linux64').touch()
        self.assertEqual(server_executable(self.server), self.exe)
        # A legacy file selection is normalized to the root, not executed.
        self.assertEqual(check_server(self.server/'srcds_run'), self.server)

    @unittest.skipIf(os.name == 'nt', 'Linux architecture selection')
    def test_legacy_only_server_is_rejected(self):
        self.exe.rename(self.server/'srcds_run')
        with self.assertRaisesRegex(ValueError, '64-битный'):
            check_server(self.server)

    @unittest.skipIf(os.name == 'nt', 'POSIX process fixture, not a TF2 runtime test')
    def test_direct_x64_fallback_has_library_path_and_keeps_parent_environment(self):
        self.exe.unlink()
        direct = self.server/'srcds_linux64'
        direct.write_text('#!/bin/sh\nprintf "OC_LIBRARY_PATH=%s\\n" "$LD_LIBRARY_PATH"\n')
        direct.chmod(0o755)
        (self.server/'srcds_run').touch()
        install(self.server, self.save, plugin=self.plugin)
        with patch.dict(os.environ, {'LD_LIBRARY_PATH': '/parent/runtime'}):
            process, lock = launch(self.server, plan(self.server, 'koth_viaduct'), self.root/'state')
            try:
                process.wait(timeout=5)
                log = (self.root/'state/server.log').read_text()
                self.assertIn(str(direct), log)
                self.assertIn(f'OC_LIBRARY_PATH={self.server}/bin/linux64:{self.server}/bin:/parent/runtime', log)
                self.assertEqual(os.environ['LD_LIBRARY_PATH'], '/parent/runtime')
            finally:
                if process.poll() is None: terminate_server(process); process.wait(timeout=5)
                clear_lock(lock)

    def test_missing_server_has_real_installation_instructions(self):
        with self.assertRaisesRegex(ValueError, 'SteamCMD'):
            check_server(self.root/'not-installed')

    def test_client_tf_subfolder_cannot_bypass_isolation(self):
        (self.server/'tf_linux64').touch()
        with self.assertRaises(ValueError):
            check_server(self.server/'tf')

    def test_client_folder_is_validated_before_starting_a_process(self):
        client = self.root/'Team Fortress 2'
        (client/'tf').mkdir(parents=True)
        exe = client/('tf_win64.exe' if os.name == 'nt' else 'tf_linux64')
        exe.touch()
        self.assertEqual(client_executable(client/'tf'), exe)
        self.assertEqual(client_executable(exe), exe)
        with self.assertRaises(ValueError): client_executable(self.server)

    def test_client_tf_selection_still_protects_whole_client_tree(self):
        client = self.root/'client'
        (client/'tf').mkdir(parents=True)
        server = client/'nested-server'
        (server/'tf').mkdir(parents=True)
        (server/self.exe.name).touch()
        with self.assertRaises(ValueError): check_server(server, client/'tf')

    def test_separate_server_in_same_steam_library_is_allowed(self):
        steamapps = self.root/'Steam/steamapps'
        server = steamapps/'common/TF2 Dedicated'
        (server/'tf').mkdir(parents=True)
        (server/self.exe.name).touch()
        manifest = steamapps/'appmanifest_440.acf'
        manifest.write_text(keyvalues.dumps({'AppState': {'installdir': 'Team Fortress 2'}}))
        self.assertEqual(check_server(server), server.resolve())
        manifest.write_text(keyvalues.dumps({'AppState': {'installdir': 'TF2 Dedicated'}}))
        with self.assertRaises(ValueError): check_server(server)

    def test_install_is_repeatable_uninstall_keeps_modified_and_user_data(self):
        installed = install(self.server, self.save, plugin=self.plugin)
        self.assertEqual(install(self.server, self.save, plugin=self.plugin), installed)
        changed = self.server/installed[1]; changed.write_text('user modification')
        unrelated = self.server/'tf/cfg/user.cfg'
        unrelated.parent.mkdir(); unrelated.write_text('sensitivity 3')
        retained = uninstall(self.server)
        self.assertIn(installed[1], retained)
        self.assertEqual(changed.read_text(), 'user modification')
        self.assertTrue(unrelated.exists())
        self.assertTrue(self.save.path.exists())

    def test_installer_refuses_foreign_file(self):
        destination = self.server/'tf/addons/sourcemod/plugins/offline_casual.smx'
        destination.parent.mkdir(parents=True); destination.write_text('foreign')
        with self.assertRaises(ValueError): install(self.server, self.save, plugin=self.plugin)
        self.assertEqual(destination.read_text(), 'foreign')

    @unittest.skipIf(os.name == 'nt', 'POSIX symlink fixture')
    def test_installer_refuses_symlink_escape(self):
        (self.server/'tf/addons').symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError): install(self.server, self.save, plugin=self.plugin)
        self.assertFalse((self.root/'sourcemod').exists())

    def test_invalid_map_and_limits(self):
        for name in ('../koth_viaduct', 'koth_viaduct;quit', 'koth_viaduct\nquit', 'absent_map'):
            with self.assertRaises(ValueError): plan(self.server, name)
        for minimum, maximum in ((0, 4), (8, 3), (2, 99)):
            with self.assertRaises(ValueError): plan(self.server, 'koth_viaduct', minimum=minimum, maximum=maximum)

    def test_population_varies_inside_requested_range(self):
        rng = random.Random(440)
        samples = [plan(self.server, 'koth_viaduct', minimum=6, maximum=18, rng=rng)['initial'] for _ in range(100)]
        self.assertGreater(len(set(samples)), 10)
        self.assertTrue(all(6 <= s <= 18 for s in samples))

    def test_map_hint_is_not_certification(self):
        self.assertEqual(maps(self.server)[0]['verification'], 'untested')

    @unittest.skipIf(os.name == 'nt', 'POSIX process fixture, not a TF2 runtime test')
    def test_launch_binds_loopback_insecure_and_excludes_overlapping_sessions(self):
        self.exe.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\nsleep .5\n')
        install(self.server, self.save, plugin=self.plugin)
        settings = plan(self.server, 'koth_viaduct')
        process, lock = launch(self.server, settings, self.root/'state')
        try:
            with self.assertRaises(FileExistsError): launch(self.server, settings, self.root/'state')
            process.wait(timeout=5)
            arguments = (self.root/'state/server.log').read_text().splitlines()
            self.assertIn('-insecure', arguments)
            self.assertEqual(arguments[arguments.index('-ip')+1], '127.0.0.1')
            self.assertEqual(arguments[arguments.index('+sv_lan')+1], '1')
            self.assertEqual(arguments[arguments.index('+sv_cheats')+1], '1')
            self.assertEqual(arguments[arguments.index('+net_usesocketsforloopback')+1], '1')
        finally:
            if process.poll() is None: terminate_server(process); process.wait(timeout=5)
            clear_lock(lock)


class ConfigTests(unittest.TestCase):
    def test_client_waits_for_real_population_and_matching_session(self):
        status = {'session': 'a', 'nav_loaded': '1', 'target': '8', 'bots': '0'}
        self.assertFalse(ready(status, 'a'))
        status['bots'] = '7'
        self.assertTrue(ready(status, 'a'))
        self.assertFalse(ready(status, 'b'))
        status['nav_loaded'] = '0'
        self.assertFalse(ready(status, 'a'))

    def test_profiles_are_reproducible_and_unique(self):
        pool = generate_pool(440)
        self.assertEqual(pool, generate_pool(440))
        self.assertNotEqual(pool, generate_pool(441))
        self.assertEqual(len({p['name'].casefold() for p in pool}), 512)
        self.assertTrue(all(len(p['name'].encode('utf-8')) <= 31 for p in pool))
        self.assertGreater(len({p['preferred_class'] for p in pool}), 8)

    def test_bot_style_is_exported_and_missing_style_uses_objective_default(self):
        modern, legacy = generate_pool(440, 32)[:2]
        modern['style'] = 'social'
        legacy.pop('style')
        exported = pool_config([modern, legacy])['OfflineCasualProfiles']
        self.assertEqual(exported[str(modern['id'])]['style'], 'social')
        self.assertEqual(exported[str(legacy['id'])]['style'], 'objective')

    def test_rare_spy_keeps_configured_identity_and_fixed_loadout(self):
        pool = generate_pool(440)
        settings = {'name': 'Клоун Шпион', 'chance_per_10000': 0}
        profiles = pool_config(pool, use_player_names=True, rare_spy=settings)['OfflineCasualProfiles']
        self.assertEqual(len(profiles), 513)
        spy = profiles['rare_spy']
        self.assertEqual(spy['name'], settings['name'])
        self.assertEqual(spy['chance_per_10000'], 0)
        self.assertEqual(spy['class'], 'spy')
        self.assertEqual(list(spy['loadouts']), ['8'])
        self.assertEqual(spy['loadouts']['8']['weapons'].split(','), ['61', '735', '1071', '59'])
        with self.assertRaises(ValueError):
            pool_config(pool, rare_spy={**settings, 'name': pool[0]['name']})

    def test_each_bot_has_stable_compatible_kits_after_a_class_switch(self):
        from offline_casual.profiles import CLASSES, ARCHETYPES, class_loadouts
        pool = generate_pool(440)
        config = pool_config(pool)['OfflineCasualProfiles']
        varied_stock = 0
        for profile in pool:
            kits = config[str(profile['id'])]['loadouts']
            self.assertEqual(kits, class_loadouts(profile))
            self.assertEqual(set(kits), {str(i) for i in range(1,10)})
            for class_id, role in enumerate(CLASSES,1):
                kit = kits[str(class_id)]
                pair = (kit['archetype'], list(map(int,kit['weapons'].split(','))))
                self.assertIn(pair, ARCHETYPES[role])
                if role == profile['preferred_class']:
                    if profile['archetype'] != 'stock':
                        self.assertEqual(pair, (profile['archetype'], profile['weapons']))
                    elif pair[0] != 'stock':
                        varied_stock += 1
                    self.assertEqual(kit['weapons'], config[str(profile['id'])]['weapons'])
        self.assertGreater(varied_stock, 0)

    def test_skill_changes_reaction_and_decisions(self):
        groups = list(difficulty_config()['BotDifficultyProfiles'].values())
        self.assertTrue(all(float(a['minrecognitiontime']) > float(b['minrecognitiontime']) for a,b in zip(groups, groups[1:])))
        self.assertGreater(groups[-1]['teamwork'], groups[0]['teamwork'])
        self.assertGreater(groups[-1]['game_awareness'], groups[0]['game_awareness'])
        self.assertGreaterEqual(float(groups[-1]['minrecognitiontime']), .20)

    def test_market_gardener_kit_is_reserved_for_experienced_profiles(self):
        from offline_casual.profiles import class_loadouts
        pool = generate_pool(440, 512)
        gardeners = [profile for profile in pool if class_loadouts(profile)['3']['archetype'] == 'gardener']
        self.assertTrue(gardeners)
        self.assertTrue(all(profile['skill'] >= 8 for profile in gardeners))

    def test_keyvalues_roundtrip_and_rejects_malformed(self):
        text = keyvalues.dumps(pool_config(generate_pool(440)))
        parsed = keyvalues.parse(text)
        self.assertEqual(len(parsed['OfflineCasualProfiles']), 512)
        for invalid in ('"a" {', '"a" "unterminated', '"a" "x" "a" "y"', '#include evil', '}'):
            with self.assertRaises(ValueError): keyvalues.parse(invalid)


if __name__ == '__main__': unittest.main()
