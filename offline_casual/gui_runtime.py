"""Optional GUI dependency checks; importing the CLI never requires Tk."""
import os
import shutil
import subprocess
import sys
from importlib import import_module


class GuiUnavailable(RuntimeError):
    """An actionable system dependency / Tk startup error."""


def _dependency_message(error):
    return (
        'Не удалось загрузить Tk — системную библиотеку графического интерфейса.\n'
        f'Python: {sys.executable}\n'
        f'Причина: {error}\n'
        'Установите Tk для этого интерпретатора средствами его дистрибутива:\n'
        '  Arch: sudo pacman -S tk\n'
        '  Debian/Ubuntu: sudo apt install python3-tk\n'
        '  Fedora: sudo dnf install python3-tkinter\n'
        'Bedrock Linux: brl which python3 покажет stratum. Установите пакет в этой\n'
        'stratum и запускайте Python через strat ИМЯ_STRATUM python3.\n'
        'Проверка библиотек: python3 -c "import tkinter; print(tkinter.TkVersion)"\n'
        'Tk не устанавливается командой pip install tkinter. Подробнее: docs/INSTALL.ru.md.'
    )


def load_tk():
    try:
        return import_module('tkinter')
    except (ImportError, OSError) as error:
        # _tkinter may exist while its linked libtk/libtcl is absent, as on a
        # minimal Arch stratum. Testing find_spec('tkinter') alone misses this.
        raise GuiUnavailable(_dependency_message(error)) from error


def diagnose_gui():
    report = {'python': sys.executable, 'python_version': sys.version.split()[0]}
    if shutil.which('brl'):
        try:
            result = subprocess.run(['brl', 'which', str(os.getpid())],
                                    capture_output=True, text=True, timeout=3, check=False)
            if result.returncode == 0:
                report['bedrock_stratum'] = result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        tk = load_tk()
    except GuiUnavailable as error:
        report.update(tk_available=False, error=str(error))
    else:
        report.update(tk_available=True, tk_version=str(tk.TkVersion),
                      tcl_version=str(tk.TclVersion),
                      note='Библиотеки загрузились; доступность дисплея и шрифтов не проверялась.')
    return report


def run_gui(state, auto_play=False):
    tk = load_tk()
    # Keep application import failures visible; they are not missing Tk libraries.
    app = import_module('.gui', package=__package__)
    try:
        if auto_play: app.run(state, auto_play=True)
        else: app.run(state)
    except tk.TclError as error:
        raise GuiUnavailable(
            f'Tk загрузился, но графический интерфейс не смог запуститься: {error}\n'
            'Если ошибка упоминает DISPLAY, запустите приложение из терминала\n'
            'графического сеанса с доступом к X11/XWayland.\n'
            'Если ошибка упоминает init.tcl или tk.tcl, проверьте согласованность\n'
            'Python/Tcl/Tk в одной stratum. Не подставляйте библиотеки другой версии.\n'
            'Диагностика: python3 -m offline_casual diagnose-gui'
        ) from error
