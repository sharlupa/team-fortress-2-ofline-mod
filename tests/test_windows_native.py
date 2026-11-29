"""Exercise Windows provisioning and process recovery without Steam."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from offline_casual.lifecycle import file_lock, server_processes, stop_server
from offline_casual.native_client import prepare_native_mod
from offline_casual.native_server import prepare_native_server
from offline_casual.session import maps, plan
from offline_casual.setup_runtime import SetupError, extract_archive


class WindowsArchiveTests(unittest.TestCase):
    def test_windows_addon_zip_rejects_paths_with_drives_or_streams(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('../escape', 'C:/escape', 'addons/example:stream', 'addons\\escape'):
                with self.subTest(name=name):
                    archive = root/'addon.zip'
                    with zipfile.ZipFile(archive, 'w') as package:
                        entry = zipfile.ZipInfo(name)
                        entry.filename = name
                        package.writestr(entry, 'fixture')
                    with self.assertRaises(SetupError):
                        extract_archive(archive, root/'out')


@unittest.skipUnless(os.name == 'nt', 'Windows SDK runtime layout and Win32 process APIs')
class WindowsNativeTests(unittest.TestCase):
    def test_prepare_client_and_server_in_separate_paths(self):
        with tempfile.TemporaryDirectory(prefix='TF2 test ') as folder:
            root = Path(folder).resolve()
            retail, runtime, sdk, state = (root/p for p in ('Retail TF2', 'Steam SDK', 'sdk', 'save'))
            fixture_map = retail/'tf/maps/ctf_2fort.bsp'
            fixture_map.parent.mkdir(parents=True)
            fixture_map.write_bytes(b'retail map')
            (runtime/'bin/x64').mkdir(parents=True)
            for relative in ('srcds_win64.exe', 'bin/x64/engine.dll', 'bin/x64/dedicated.dll'):
                (runtime/relative).write_bytes(relative.encode())
            outputs = sdk/'game/mod_tf'
            (outputs/'bin/x64').mkdir(parents=True)
            (outputs/'steam.inf').write_text('ClientVersion=2000\n')
            (outputs/'bin/x64/client.dll').write_bytes(b'client fixture')
            (outputs/'bin/x64/server.dll').write_bytes(b'server fixture')
            navbot = root/'navbot.zip'
            with zipfile.ZipFile(navbot, 'w') as package:
                package.writestr('addons/sourcemod/extensions/x64/navbot.ext.2.tf2.dll', b'navbot fixture')
            lock = root/'windows.json'
            lock.write_text(json.dumps({'addons': []}))
            mod = prepare_native_mod(state, retail, runtime, sdk)
            self.assertEqual((mod/'bin/x64/client.dll').read_bytes(), b'client fixture')
            self.assertIn(retail.as_posix()+'/tf', (mod/'gameinfo.txt').read_text())
            server = state/'runtime/native-server'
            with patch('offline_casual.native_server.WINDOWS_LOCK', lock), \
                 patch('offline_casual.native_server.WINDOWS_NAVBOT', navbot):
                for _ in range(2):
                    self.assertEqual(prepare_native_server(
                        server, state, retail, sdk=sdk, sdk_runtime=runtime, engine=runtime), server)
            self.assertEqual((server/'tf/bin/x64/server.dll').read_bytes(), b'server fixture')
            self.assertEqual([m['name'] for m in maps(server)], ['ctf_2fort'])
            self.assertEqual(plan(server, 'ctf_2fort', 'low', 2)['map'], 'ctf_2fort')
            self.assertEqual(list((retail/'tf').iterdir()), [fixture_map.parent])

    def test_busy_lock_released_after_owner_exits(self):
        with tempfile.TemporaryDirectory() as folder:
            lock = Path(folder)/'lock'
            repo = Path(__file__).resolve().parents[1]
            code = ('from pathlib import Path; import sys; sys.path.insert(0, "."); '
                    'from offline_casual.lifecycle import file_lock; '
                    'lock = file_lock(Path(sys.argv[1]), "busy"); lock.__enter__()')
            with file_lock(lock, 'busy'):
                result = subprocess.run([sys.executable, '-c', code, str(lock)], cwd=repo,
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('RuntimeError: busy', result.stderr)
            subprocess.run([sys.executable, '-c', code, str(lock)], cwd=repo, check=True)

    def test_stale_server_marker_never_signals_unrelated_pid(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            marker = root/'.offline-casual-running'
            marker.mkdir()
            (marker/'pid').write_text(str(os.getpid()))
            self.assertEqual(stop_server(root), {'stopped_pids': [], 'stale_lock_removed': True})

    def test_only_the_selected_server_executable_is_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            processes = []
            try:
                for name in ('selected', 'other'):
                    server = root/name
                    server.mkdir()
                    executable = server/'srcds_win64.exe'
                    shutil.copyfile(os.environ['COMSPEC'], executable)
                    process = subprocess.Popen([executable, '/d', '/c', 'pause'], cwd=server,
                                               stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
                    processes.append(process)
                deadline = time.monotonic()+5
                while not server_processes(root/'selected') and time.monotonic() < deadline:
                    time.sleep(0.05)
                result = stop_server(root/'selected')
                self.assertEqual(result['stopped_pids'], [processes[0].pid])
                self.assertEqual(processes[0].wait(timeout=5), 0)
                self.assertIsNone(processes[1].poll())
            finally:
                for process in processes:
                    if process.poll() is None:
                        process.kill()
                    process.wait()
                    process.stdin.close()


if __name__ == '__main__':
    unittest.main()
