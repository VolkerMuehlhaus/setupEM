# A Preferences dialog that was shown must not crash the program at exit. With PySide6 6.12 (Python 3.14) a
# PreferencesDialog that stays a child of the main window until the interpreter shuts down corrupts the heap
# while the main window's widgets are destroyed: segfault or "corrupted double-linked list" after merely
# opening and cancelling File > Preferences. MainWindow.open_preferences_dialog() deletes the dialog after
# exec() instead. The crash happens at interpreter shutdown, so the check needs its own process.
#
# Run from the repo root:   python -m pytest tests

import os
import subprocess
import sys
import textwrap

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "src")

SCRIPT = textwrap.dedent("""
    import faulthandler, sys
    faulthandler.enable()
    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtWidgets import QApplication
    QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, sys.argv[1])  # not the user's settings
    import setupEM.{module} as app_module

    def cancel_preferences():
        QApplication.activeModalWidget().reject()

    def open_and_close(win):
        QTimer.singleShot(300, cancel_preferences)
        win.open_preferences_dialog()
        print("preferences closed", flush=True)
        QTimer.singleShot(300, win.close)

    open_main_window = app_module.open_main_window
    def open_main_window_and_preferences(args):
        win = open_main_window(args)
        QTimer.singleShot(300, lambda: open_and_close(win))
        return win
    app_module.open_main_window = open_main_window_and_preferences
    sys.argv = ["{module}"]
    app_module.main()
""")


@pytest.mark.parametrize("module", ["setupEM", "setupThermal"])
@pytest.mark.parametrize("attempt", [1, 2])  # without the fix about 9 of 10 runs crashed
def test_exit_after_preferences_dialog(tmp_path, module, attempt):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=SRC)
    result = subprocess.run([sys.executable, "-c", SCRIPT.format(module=module), str(tmp_path)],
                            capture_output=True, text=True, timeout=120, env=env)
    assert "preferences closed" in result.stdout, result.stdout + result.stderr
    assert result.returncode == 0, f"exit code {result.returncode}\n{result.stderr[-3000:]}"
