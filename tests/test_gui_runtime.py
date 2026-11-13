import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from offline_casual.cli import main
from offline_casual.gui_runtime import GuiUnavailable, diagnose_gui, load_tk, run_gui


class GuiRuntimeTests(unittest.TestCase):
    def test_missing_linked_library_is_actionable(self):
        failure = ImportError('libtk8.6.so: cannot open shared object file: No such file or directory')
        with patch('offline_casual.gui_runtime.import_module', side_effect=failure):
            with self.assertRaises(GuiUnavailable) as caught:
                load_tk()
        message = str(caught.exception)
        self.assertIn('libtk8.6.so', message)
        self.assertIn('brl which python3', message)
        self.assertIn('pacman -S tk', message)
        self.assertIn(sys.executable, message)

    def test_absent_tkinter_module_also_has_help(self):
        with patch('offline_casual.gui_runtime.import_module', side_effect=ModuleNotFoundError("No module named '_tkinter'")):
            with self.assertRaises(GuiUnavailable) as caught:
                load_tk()
        self.assertIn('python3-tk', str(caught.exception))

    def test_cli_has_no_traceback_on_missing_tk(self):
        with tempfile.TemporaryDirectory() as folder:
            errors = io.StringIO()
            with patch('offline_casual.gui_runtime.import_module', side_effect=ImportError('libtk8.6.so missing')):
                with redirect_stderr(errors), self.assertLogs(level='ERROR'):
                    with self.assertRaises(SystemExit) as caught:
                        main(['--state', folder, 'gui'])
            self.assertEqual(caught.exception.code, 2)
            self.assertIn('libtk8.6.so', errors.getvalue())
            self.assertNotIn('Traceback', errors.getvalue())

    def test_diagnosis_does_not_claim_display_readiness(self):
        fake_tk = SimpleNamespace(TkVersion=8.6, TclVersion=8.6)
        with patch('offline_casual.gui_runtime.import_module', return_value=fake_tk), patch('offline_casual.gui_runtime.shutil.which', return_value=None):
            result = diagnose_gui()
        self.assertTrue(result['tk_available'])
        self.assertIn('не проверялась', result['note'])

    def test_no_display_has_a_separate_error(self):
        class TclError(Exception): pass
        tk = SimpleNamespace(TclError=TclError)
        def failed_run(state): raise TclError('no display name and no $DISPLAY environment variable')
        app = SimpleNamespace(run=failed_run)
        with patch('offline_casual.gui_runtime.import_module', side_effect=[tk, app]):
            with self.assertRaises(GuiUnavailable) as caught:
                run_gui(Path('.'))
        self.assertIn('графического сеанса', str(caught.exception))
        self.assertNotIn('pacman -S tk', str(caught.exception))

    def test_real_module_entrypoint_with_broken_tk_keeps_cli_usable(self):
        # Reproduce the loader failure in a fresh Python without uninstalling any
        # system library. The blocker intercepts the actual _tkinter import.
        root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder/'sitecustomize.py').write_text('''
import sys
class BlockTk:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == '_tkinter':
            raise ImportError('libtk8.6.so: cannot open shared object file: No such file or directory')
sys.meta_path.insert(0, BlockTk())
''')
            env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(folder), str(root))))
            command = [sys.executable, '-m', 'offline_casual', '--state', str(folder/'state')]
            gui = subprocess.run([*command, 'gui'], cwd=folder, env=env, text=True, capture_output=True)
            self.assertEqual(gui.returncode, 2)
            self.assertIn('libtk8.6.so', gui.stderr)
            self.assertNotIn('Traceback', gui.stderr)
            profile = subprocess.run([*command, 'profile'], cwd=folder, env=env, text=True, capture_output=True)
            self.assertEqual(profile.returncode, 0, profile.stderr)
            self.assertIn('"coins": 500', profile.stdout)


if __name__ == '__main__': unittest.main()
