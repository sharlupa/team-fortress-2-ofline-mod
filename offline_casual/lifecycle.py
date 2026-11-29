"""Recover local server processes by executable location."""
import errno
import os
import signal
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_local = threading.local()
_NAMES = {'srcds_run', 'srcds_run_64', 'srcds_linux', 'srcds_linux64'}


@contextmanager
def file_lock(path, busy):
    with Path(path).open('a+b') as stream:
        try:
            if os.name == 'nt':
                from .windows_process import lock_file
                lock_file(stream)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise
            raise RuntimeError(busy) from None
        yield  # Closing the file releases the kernel lock on both systems.


@contextmanager
def server_operation(root):
    """Serialize preparation/launch/recovery; nested calls in one thread work."""
    key = Path(root).resolve()
    held = getattr(_local, 'held', None)
    if held is None: held = _local.held = set()
    if key in held:
        yield
        return
    with file_lock(key/'.offline-casual-setup.lock',
                   'Эта серверная папка сейчас используется другим процессом подготовки/запуска.'):
        held.add(key)
        try: yield
        finally:
            held.remove(key)


def _process(pid, root):
    proc = Path('/proc')/str(pid)
    try:
        if proc.stat().st_uid != os.getuid(): return None
        fields = (proc/'stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] in ('Z', 'X'): return None
        argv = (proc/'cmdline').read_bytes().split(b'\0')
        argv = [os.fsdecode(arg) for arg in argv if arg]
        if not argv: return None
        # Avoid probing ptrace-protected browser/sandbox processes unrelated to
        # srcds. Bedrock/bind mounts may give the same directory different paths.
        if not any(Path(arg).name in _NAMES for arg in argv[:2]): return None
        if not (proc/'cwd').samefile(root): return None
        raw_exe = os.readlink(proc/'exe')
        exe = Path(raw_exe.removesuffix(' (deleted)'))
        direct = exe.parent.samefile(root) and exe.name in _NAMES
        script = (exe.name in ('sh', 'bash', 'dash', 'ksh') and len(argv) > 1 and
                  (root/argv[1]).resolve().parent.samefile(root) and Path(argv[1]).name in _NAMES)
        if not (direct or script): return None
        return {'pid': pid, 'start_ticks': fields[19], 'executable': raw_exe, 'argv': argv}
    except (FileNotFoundError, ProcessLookupError):
        return None
    except PermissionError as error:
        raise RuntimeError(f'Не удалось проверить собственный процесс {pid}; блокировка сохранена.') from error


def server_processes(root):
    if os.name == 'nt':
        from .windows_process import server_processes as windows_processes
        return windows_processes(root)
    if not sys.platform.startswith('linux'):
        raise RuntimeError('Восстановление процессов поддерживается на Linux и Windows.')
    root = Path(root).resolve()
    result = []
    for proc in Path('/proc').iterdir():
        if proc.name.isdecimal():
            info = _process(int(proc.name), root)
            if info is not None: result.append(info)
    return result


def _remove_marker(root):
    marker = root/'.offline-casual-running'
    if marker.is_symlink():
        raise RuntimeError('Блокировка сервера является ссылкой; она сохранена.')
    if not marker.exists(): return False
    if not marker.is_dir():
        raise RuntimeError('Блокировка сервера имеет неожиданный тип; она сохранена.')
    if any(p.name != 'pid' or p.is_symlink() or not p.is_file() for p in marker.iterdir()):
        raise RuntimeError('В папке блокировки есть посторонние файлы; они сохранены.')
    (marker/'pid').unlink(missing_ok=True)
    marker.rmdir()
    return True


def assert_stopped(root):
    """Call while holding server_operation; recover only a proven stale marker."""
    root = Path(root).resolve()
    marker = root/'.offline-casual-running'
    if os.name != 'nt' and not sys.platform.startswith('linux'):
        if marker.exists(): raise FileExistsError('Остановите сервер перед подготовкой.')
        return False
    processes = server_processes(root)
    if processes:
        pids = ', '.join(str(p['pid']) for p in processes)
        raise FileExistsError(f'Сервер этой папки ещё работает (PID {pids}). Нажмите «Остановить» или выполните offline_casual stop --server "{root}".')
    if os.name == 'nt':
        return _remove_marker(root)
    try:
        pid = int((marker/'pid').read_text())
        if pid > 0 and (Path('/proc')/str(pid)).stat().st_uid != os.getuid():
            raise RuntimeError('PID из блокировки принадлежит другому пользователю; проверить сервер не удалось. Блокировка сохранена.')
    except (FileNotFoundError, ValueError): pass
    return _remove_marker(root)


def _signal_process(info, root, sig):
    # pidfd keeps the target stable even if the PID is reused between checking
    # /proc and signalling. Do not fall back to killing an unverified PID/group.
    if not hasattr(os, 'pidfd_open') or not hasattr(signal, 'pidfd_send_signal'):
        raise RuntimeError('Эта сборка Python не поддерживает безопасную остановку через Linux pidfd.')
    try: fd = os.pidfd_open(info['pid'])
    except ProcessLookupError: return
    try:
        if _process(info['pid'], root) == info:
            try: signal.pidfd_send_signal(fd, sig)
            except ProcessLookupError: pass
    finally: os.close(fd)


def stop_server(root, timeout=8.0, kill_timeout=3.0):
    """Stop verified wrappers/binaries in this server root, including orphans."""
    root = Path(root).resolve()
    with server_operation(root):
        if os.name == 'nt':
            from .windows_process import server_processes as windows_processes
            processes = windows_processes(root, terminate=True, timeout=timeout+kill_timeout)
            return {'stopped_pids': sorted(p['pid'] for p in processes),
                    'stale_lock_removed': assert_stopped(root)}
        stopped = set()
        deadline = time.monotonic()+timeout
        hard_deadline = deadline+kill_timeout
        while True:
            processes = server_processes(root)
            if not processes:
                removed = assert_stopped(root)
                return {'stopped_pids': sorted(stopped), 'stale_lock_removed': removed}
            now = time.monotonic()
            if now >= hard_deadline:
                raise RuntimeError('Некоторые процессы сервера не завершились; блокировка сохранена.')
            for info in processes:
                _signal_process(info, root, signal.SIGKILL if now >= deadline else signal.SIGTERM)
                stopped.add(info['pid'])
            time.sleep(0.1)
