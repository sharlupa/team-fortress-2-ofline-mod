"""Identify Windows dedicated servers by the full image path of a live handle."""
import ctypes
import errno
import msvcrt
from ctypes import wintypes
from pathlib import Path


def lock_file(stream):
    lock = ctypes.WinDLL('kernel32', use_last_error=True).LockFile
    lock.restype = wintypes.BOOL
    lock.argtypes = (wintypes.HANDLE,) + (wintypes.DWORD,) * 4
    if not lock(msvcrt.get_osfhandle(stream.fileno()), 0, 0, 1, 0):
        error = ctypes.get_last_error()
        if error == 33:  # ERROR_LOCK_VIOLATION
            raise BlockingIOError(errno.EACCES, 'File is locked')
        raise ctypes.WinError(error)


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ('size', wintypes.DWORD), ('usage', wintypes.DWORD), ('pid', wintypes.DWORD),
        ('heap', ctypes.c_size_t), ('module', wintypes.DWORD), ('threads', wintypes.DWORD),
        ('parent', wintypes.DWORD), ('priority', wintypes.LONG), ('flags', wintypes.DWORD),
        ('executable', wintypes.WCHAR * 260),
    ]


def server_processes(root, *, terminate=False, timeout=0):
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)

    def api(name, result, *arguments):
        function = getattr(kernel, name)
        function.restype = result
        function.argtypes = arguments
        return function

    handle, dword, boolean = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    snapshot = api('CreateToolhelp32Snapshot', handle, dword, dword)
    first = api('Process32FirstW', boolean, handle, ctypes.POINTER(ProcessEntry))
    next_entry = api('Process32NextW', boolean, handle, ctypes.POINTER(ProcessEntry))
    open_process = api('OpenProcess', handle, dword, boolean, dword)
    query_image = api('QueryFullProcessImageNameW', boolean, handle, dword,
                      wintypes.LPWSTR, ctypes.POINTER(dword))
    end_process = api('TerminateProcess', boolean, handle, wintypes.UINT)
    wait = api('WaitForSingleObject', dword, handle, dword)
    close = api('CloseHandle', boolean, handle)
    root = Path(root).resolve()
    executable = root/'srcds_win64.exe'
    try:
        marked_pid = int((root/'.offline-casual-running/pid').read_text())
    except (FileNotFoundError, ValueError):
        marked_pid = None

    processes = []
    snapshot_handle = snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if snapshot_handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = ProcessEntry()
        entry.size = ctypes.sizeof(entry)
        more = first(snapshot_handle, ctypes.byref(entry))
        while more:
            if entry.executable.lower() == executable.name:
                # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
                process = open_process(0x00101000 | int(terminate), False, entry.pid)
                if process:
                    try:
                        path = ctypes.create_unicode_buffer(32768)
                        size = dword(len(path))
                        if not query_image(process, 0, path, ctypes.byref(size)):
                            error = ctypes.get_last_error()
                            if wait(process, 0) != 0:
                                raise ctypes.WinError(error)
                        elif Path(path.value).resolve() == executable and wait(process, 0) != 0:
                            if terminate:
                                if not end_process(process, 0):
                                    error = ctypes.get_last_error()
                                    if wait(process, 0) != 0:
                                        raise ctypes.WinError(error)
                                if wait(process, round(timeout * 1000)) != 0:
                                    raise RuntimeError(f'Сервер PID {entry.pid} не завершился.')
                            processes.append({'pid': entry.pid, 'executable': path.value})
                    finally:
                        close(process)
                elif entry.pid == marked_pid and ctypes.get_last_error() != 87:
                    raise ctypes.WinError(ctypes.get_last_error())
            more = next_entry(snapshot_handle, ctypes.byref(entry))
        if ctypes.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        close(snapshot_handle)
    return processes
