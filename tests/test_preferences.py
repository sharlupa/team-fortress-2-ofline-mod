import tempfile
import unittest
from pathlib import Path
from offline_casual.preferences import commands, filtered, import_preferences, render


class PreferencesTests(unittest.TestCase):
    def test_source_quotes_comments_and_backslash_binding_roundtrip(self):
        source = 'bind "\\" "-right"\nbind "SPACE" "+jump; -jump" // comment\nname "a // b"\n'
        parsed = commands(source)
        self.assertEqual(parsed[0], ['bind', '\\', '-right'])
        self.assertEqual(parsed[1], ['bind', 'SPACE', '+jump; -jump'])
        self.assertEqual(parsed[2], ['name', 'a // b'])
        self.assertEqual(commands(render(parsed)), parsed)

    def test_autoexec_keeps_jump_loop_and_custom_key_bindings(self):
        source = '''alias jump_stop ""
alias jump_loop "+jump; wait 6; -jump; wait 6; jump_next"
alias +spamjump "alias jump_next jump_loop; jump_loop"
alias -spamjump "alias jump_next jump_stop; -jump"
alias jump_next jump_stop
bind SPACE +spamjump
bind KP_END "load_itempreset 1"
bind o spamjump_toggle
'''
        accepted, skipped = filtered(source)
        self.assertFalse(skipped)
        self.assertEqual(accepted, commands(source))

    def test_secrets_and_automatic_connections_are_not_preferences(self):
        source = 'rcon_password "private-value"\npassword "other-private-value"\nconnect example.test\nexec remote.cfg\nalias bad "rcon_password private-value"\nviewmodel_fov 120\nfov_desired 90\n'
        accepted, _ = filtered(source)
        self.assertEqual(accepted, [['viewmodel_fov', '120'], ['fov_desired', '90']])

    def test_existing_mod_is_migrated_once_with_backups_and_source_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            client, mod = root/'client', root/'mod'
            source, target = client/'tf/cfg', mod/'cfg'
            source.mkdir(parents=True)
            target.mkdir(parents=True)
            original = 'viewmodel_fov "120"\nfov_desired "90"\ncl_crosshair_file "crosshair5"\nbind SPACE +spamjump\n'
            (source/'config.cfg').write_text(original)
            (source/'autoexec.cfg').write_text('alias +spamjump "+jump"\nbind o "toggle volume 0 1"\n')
            previous = 'sensitivity "8"\nviewmodel_fov "54"\n'
            (target/'config.cfg').write_text(previous)
            report = import_preferences(client, mod)
            settings = {v[0]: v[1] for v in commands((target/'config.cfg').read_text()) if len(v) == 2}
            self.assertEqual(settings['viewmodel_fov'], '120')
            self.assertEqual(settings['fov_desired'], '90')
            self.assertEqual(settings['cl_crosshair_file'], 'crosshair5')
            self.assertEqual((target/'config.cfg.before-tf2-import').read_text(), previous)
            self.assertEqual((source/'config.cfg').read_text(), original)
            self.assertEqual(report['files']['autoexec.cfg']['commands'], 2)
            (target/'config.cfg').write_text('viewmodel_fov "110"\n')
            import_preferences(client, mod)
            self.assertEqual((target/'config.cfg').read_text(), 'viewmodel_fov "110"\n')

    def test_backup_symlink_does_not_overwrite_other_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/'client/tf/cfg').mkdir(parents=True)
            (root/'mod/cfg').mkdir(parents=True)
            (root/'client/tf/cfg/config.cfg').write_text('viewmodel_fov 120\n')
            (root/'mod/cfg/config.cfg').write_text('viewmodel_fov 54\n')
            protected = root/'protected'
            (root/'mod/cfg/config.cfg.before-tf2-import').symlink_to(protected)
            with self.assertRaises(ValueError):
                import_preferences(root/'client', root/'mod')
            self.assertFalse(protected.exists())


if __name__ == '__main__': unittest.main()
