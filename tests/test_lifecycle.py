"""Real Linux processes and pidfds; fixtures are NOT TF2 binaries."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from offline_casual.lifecycle import server_operation, assert_stopped, server_processes, stop_server


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux /proc and pidfd tests')
class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.server = self.root/'server'; (self.server/'tf/maps').mkdir(parents=True)
        shutil.copyfile(shutil.which('sleep'), self.server/'srcds_linux64')
        (self.server/'srcds_linux64').chmod(0o755)
        self.marker = self.server/'.offline-casual-running'
        self.children = []

    def tearDown(self):
        try: stop_server(self.server, timeout=.1, kill_timeout=2)
        finally:
            for p in self.children:
                if p.poll() is None: p.kill()
                p.wait(timeout=3)
            self.temp.cleanup()

    def start(self, name='srcds_linux64', cwd=None, ignore_term=False):
        if ignore_term:
            command = [sys.executable, '-c', 'import os,signal,sys; signal.signal(signal.SIGTERM,signal.SIG_IGN); os.execv(sys.argv[1],[sys.argv[1],"30"])', str(self.server/name)]
        else: command = [str(self.server/name), '30']
        p = subprocess.Popen(command, cwd=cwd or self.server, start_new_session=True)
        self.children.append(p)
        for _ in range(100):
            if any(x['pid'] == p.pid for x in server_processes(self.server)): break
            time.sleep(.01)
        return p

    def marker_pid(self, pid):
        self.marker.mkdir(exist_ok=True); (self.marker/'pid').write_text(str(pid))

    def test_stale_marker_is_recovered(self):
        self.marker_pid(2147483647)
        with server_operation(self.server): self.assertTrue(assert_stopped(self.server))
        self.assertFalse(self.marker.exists())

    def test_pid_reuse_does_not_target_unrelated_live_process(self):
        unrelated = subprocess.Popen([shutil.which('sleep'), '30'], cwd=self.server)
        self.children.append(unrelated); self.marker_pid(unrelated.pid)
        result = stop_server(self.server, timeout=.1)
        self.assertEqual(result['stopped_pids'], [])
        self.assertIsNone(unrelated.poll())
        self.assertFalse(self.marker.exists())

    def test_live_server_blocks_preparation_and_can_be_stopped_from_another_launcher(self):
        p = self.start(); self.marker_pid(p.pid)
        with server_operation(self.server):
            with self.assertRaisesRegex(FileExistsError, str(p.pid)): assert_stopped(self.server)
        result = stop_server(self.server, timeout=.2)
        self.assertIn(p.pid, result['stopped_pids'])
        p.wait(timeout=2)
        self.assertFalse(self.marker.exists())

    def test_prepare_cannot_write_packages_while_server_is_alive(self):
        p = self.start(); self.marker_pid(p.pid)
        from offline_casual.setup_runtime import prepare_server
        with patch('offline_casual.setup_runtime.download_asset', side_effect=AssertionError('must not install')):
            with self.assertRaisesRegex(FileExistsError, str(p.pid)):
                prepare_server(self.server, self.root/'state', lock={'addons': []})

    def test_server_without_marker_is_still_found_and_stopped(self):
        p = self.start()
        with self.assertRaises(FileExistsError): assert_stopped(self.server)
        stop_server(self.server, timeout=.2); p.wait(timeout=2)

    def test_replaced_binary_does_not_hide_a_running_server(self):
        p = self.start(); self.marker_pid(p.pid)
        (self.server/'srcds_linux64').unlink()
        shutil.copyfile(shutil.which('sleep'), self.server/'srcds_linux64')
        (self.server/'srcds_linux64').chmod(0o755)
        self.assertIn(p.pid, [x['pid'] for x in server_processes(self.server)])
        stop_server(self.server, timeout=.2); p.wait(timeout=2)

    def test_surviving_child_is_found_after_wrapper_exits(self):
        wrapper = self.server/'srcds_run_64'
        wrapper.write_text('#!/bin/sh\n./srcds_linux64 30 &\necho $! > child.pid\n')
        wrapper.chmod(0o755)
        p = subprocess.Popen([str(wrapper)], cwd=self.server, start_new_session=True)
        self.children.append(p); self.marker_pid(p.pid); p.wait(timeout=2)
        child = int((self.server/'child.pid').read_text())
        self.assertIn(child, [x['pid'] for x in server_processes(self.server)])
        result = stop_server(self.server, timeout=.2)
        self.assertIn(child, result['stopped_pids'])
        self.assertFalse(server_processes(self.server))

    def test_term_resistant_server_is_killed(self):
        p = self.start(ignore_term=True); self.marker_pid(p.pid)
        result = stop_server(self.server, timeout=.15, kill_timeout=2)
        p.wait(timeout=2)
        self.assertIn(p.pid, result['stopped_pids'])
        self.assertEqual(p.returncode, -9)

    def test_same_binary_with_other_cwd_is_not_stopped(self):
        p = subprocess.Popen([str(self.server/'srcds_linux64'), '30'], cwd=self.root)
        self.children.append(p); self.marker_pid(p.pid)
        self.assertEqual(stop_server(self.server)['stopped_pids'], [])
        self.assertIsNone(p.poll())

    def test_start_time_change_cannot_signal_reused_pid(self):
        p = self.start()
        from offline_casual.lifecycle import _signal_process
        info = server_processes(self.server)[0]
        with patch('offline_casual.lifecycle._process', return_value=dict(info, start_ticks='different')):
            _signal_process(info, self.server, 15)
        self.assertIsNone(p.poll())

    def test_mutation_lock_blocks_another_process(self):
        script = 'from pathlib import Path; from offline_casual.lifecycle import server_operation; import sys\nwith server_operation(Path(sys.argv[1])): pass'
        with server_operation(self.server):
            with server_operation(self.server): pass
            result = subprocess.run([sys.executable, '-c', script, str(self.server)], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('другим процессом', result.stderr)

    def test_stale_marker_does_not_delete_unknown_files(self):
        self.marker_pid(2147483647); (self.marker/'note').write_text('keep')
        with self.assertRaisesRegex(RuntimeError, 'посторонние'): assert_stopped(self.server)
        self.assertEqual((self.marker/'note').read_text(), 'keep')
        (self.marker/'note').unlink()

    def test_cli_stop_recovers_default_server_from_new_process(self):
        p = self.start(); self.marker_pid(p.pid)
        result = subprocess.run([sys.executable, '-m', 'offline_casual', '--state', str(self.root/'state'),
                                 'stop', '--server', str(self.server)], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(str(p.pid), result.stdout); p.wait(timeout=2)


if __name__ == '__main__': unittest.main()
