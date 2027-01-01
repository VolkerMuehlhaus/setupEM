# Help > Version information (version_window.py) and the update (update.py). Nothing is installed and PyPI is not asked.
#
# Run from the repo root:   python -m pytest tests

import json
import os
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from PySide6.QtCore import QProcess  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QWidget  # noqa: E402

import setupEM  # noqa: E402
from setupEM import setupEM as em, setupThermal as thermal, update, version_window  # noqa: E402

HAVE = {"setupEM": "0.9.0", "gds2palace": "0.8.0", "gds_prepare_for_EM": "1.10.1"}
LATEST = {**HAVE, "setupEM": "0.10.0"}
NEW = ["setupEM==0.10.0"]


def test_newer_versions():
    assert update.newer(HAVE, {**LATEST, "gds2palace": "0.8.1"}) == NEW + ["gds2palace==0.8.1"]
    assert update.newer({"setupEM": "0.10.0"}, {"setupEM": "0.9.0"}) == []
    assert update.newer(HAVE, {}) == [] and update.newer(HAVE, {"setupEM": None}) == []


@pytest.mark.parametrize("info, expected", [
    ({"version": "0.2.0", "requires_python": ">=3.9"}, "0.2.0"), ({"version": "0.2.0", "requires_python": None}, "0.2.0"),
    ({"version": "0.2.0", "requires_python": ">=4"}, None), ({"version": "0.2.0", "yanked": True}, None)])
def test_newest_version_that_this_python_can_use(monkeypatch, info, expected):
    import requests
    answer = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"info": info})
    monkeypatch.setattr(requests, "get", lambda address, timeout: answer)
    assert update.newest("setupEM") == expected


def test_no_update_of_a_working_copy(monkeypatch, tmp_path):
    sources = {}
    monkeypatch.setattr(update.importlib.metadata, "distribution",
                        lambda name: SimpleNamespace(read_text=lambda file: sources.get(name)))
    monkeypatch.setattr(update.sysconfig, "get_path", lambda name: str(tmp_path))
    assert update.why_not() == ""
    sources["gds2palace"] = json.dumps({"url": "file:///x", "dir_info": {"editable": True}})
    assert "repository: gds2palace." in update.why_not()
    sources["gds2palace"] = json.dumps({"url": "file:///x.whl", "archive_info": {}})
    assert update.why_not() == ""
    monkeypatch.setattr(update.os, "access", lambda folder, mode: False)
    assert update.why_not() == update.NOT_WRITABLE


def test_installed_versions_are_the_running_ones():
    assert update.installed()["setupEM"] == setupEM.__version__ and set(update.OWN) <= set(update.installed())


# ---------------------------------------------------------------- the update itself

@pytest.fixture
def commands(monkeypatch):
    """The commands that the update runs; fails: pip ends with an error"""
    done = SimpleNamespace(run=[], started=[], fails=False)

    def run(line, **_):
        done.run.append(line[1:])
        return SimpleNamespace(returncode=int(done.fails))
    monkeypatch.setattr(update.subprocess, "run", run)
    monkeypatch.setattr(update.subprocess, "Popen", lambda line, **_: done.started.append(line))
    return done


@pytest.mark.parametrize("program, name, script", [
    ("setupEM", "coil.simcfg", False), ("setupThermal", "pa.tsimcfg", False), ("setupEM", "coil.py", True)])
def test_the_program_starts_again_with_its_model(commands, tmp_path, program, name, script):
    model = tmp_path / "model.py"
    model.write_text("{}")
    line = update.command(NEW, program, (str(model), script))
    assert update.main(line[3:]) == 0       # without python -u update.py
    assert commands.run[0][:3] == ["-m", "pip", "install"] and commands.run[0][-1] == NEW[0]
    started = " ".join(commands.started[0])
    assert program in started and started.endswith(f"-simcfg {model}" + " --continue-with-script" * script)
    model.unlink()
    update.main(line[3:])
    assert "-simcfg" not in commands.started[1]


def test_a_failed_update_starts_nothing_and_keeps_its_window(commands, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr("builtins.input", lambda text: asked.append(text))
    commands.fails = True
    assert update.main(["--pause", *NEW]) == 1
    assert not commands.started and asked and "see above" in capsys.readouterr().out


def test_the_program_part_needs_no_package():
    """pip replaces the packages while it runs"""
    done = subprocess.run([sys.executable, "-I", "-S", update.__file__, "--help"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="Windows locks running programs")
def test_windows_waits_for_all_windows(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(update.sysconfig, "get_path", lambda name: str(tmp_path))
    program = tmp_path / "stackupEditor.exe"
    shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "ping.exe"), program)
    running = subprocess.Popen([str(program), "-n", "3", "127.0.0.1"], stdout=subprocess.DEVNULL)
    assert update.is_running(running.pid) and update.programs_in_use() == ["stackupEditor"]
    update.wait_until_closed(running.pid, patience=0)
    assert running.poll() is not None and not update.is_running(running.pid)
    assert "Still open: stackupEditor" in capsys.readouterr().out


# ---------------------------------------------------------------- the window

class Main(QWidget):
    APP_NAME = "setupThermal"
    running, saved, closes = False, True, True

    def __init__(self):
        super().__init__()
        self.create_model_tab = SimpleNamespace(process_running=lambda: self.running)

    def closeEvent(self, event):
        event.setAccepted(self.closes)

    def confirm_model_without_file(self):
        return self.saved

    def model_to_reopen(self):
        return "pa.tsimcfg", False


@pytest.fixture
def open_window(monkeypatch):
    app = QApplication.instance() or QApplication([])
    main = Main()

    def open_it(latest, reason="", have=HAVE):
        def newest(name):
            if latest is None:
                raise OSError("no internet")
            return latest[name]
        monkeypatch.setattr(update, "installed", lambda: dict(have))
        monkeypatch.setattr(update, "newest", newest)
        monkeypatch.setattr(update, "why_not", lambda: reason)
        window = version_window.VersionWindow(main)
        window.look_up.join(10)
        app.processEvents()
        return window
    open_it.main = main
    yield open_it
    main.closes = True
    main.close()


@pytest.mark.parametrize("latest, reason, text, button", [
    (HAVE, "", "up to date", False), (LATEST, "", "newer version", True),
    (LATEST, "installed from a folder", "from a folder", False), (None, "", "could not be reached", False)])
def test_what_the_window_says(open_window, latest, reason, text, button):
    window = open_window(latest, reason)
    assert text in window.status.text() and window.update_button.isHidden() != button
    assert "Palace" not in " ".join(label.text() for label in window.findChildren(QLabel)), "not installed with pip"


@pytest.mark.parametrize("latest, packages", [(HAVE, []), (LATEST, NEW)])
def test_a_newer_palace_is_shown_but_not_updated(open_window, latest, packages):
    window = open_window({**latest, "palace-solver": "0.20.0"}, have={**HAVE, "palace-solver": "0.19.0"})
    assert window.newest_labels["palace-solver"].text() == "0.20.0" and version_window.NEW_PALACE in window.status.text()
    assert window.packages == packages and window.update_button.isHidden() == (not packages)


def test_the_window_gets_the_height_of_its_text(open_window):
    """The warning of Qt about a first height that is too small comes only with real windows on Windows, not here"""
    window = open_window(HAVE)
    window.status.setText("Looking for newer versions ...")
    window.adjustSize()
    window.show()
    QApplication.processEvents()
    low = window.height()
    window.show_newest(LATEST)
    assert window.height() == window.layout().totalHeightForWidth(window.width()) > low


def test_the_button(open_window, monkeypatch):
    main, started, told = open_window.main, [], []
    monkeypatch.setattr(version_window, "run_update", lambda *what: started.append(what))
    monkeypatch.setattr(QMessageBox, "information", lambda *what: told.append(what[-1]))
    window = open_window(LATEST)
    main.show()
    for name in ("running", "saved", "closes"):     # a simulation; Cancel at the question about a new model, or at Exit's
        setattr(main, name, not getattr(main, name))
        window.start_update()
        setattr(main, name, not getattr(main, name))
    assert not started and told == [version_window.RUNNING]
    window.start_update()
    assert started == [(NEW, "setupThermal", ("pa.tsimcfg", False))]


@pytest.mark.parametrize("code", [0, 1])
def test_the_window_on_linux(monkeypatch, code):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(version_window.update, "WINDOWS", False)
    monkeypatch.setattr(version_window.update, "command",
                        lambda *what: [sys.executable, "-c", f"import time; print('hello'); time.sleep(1); raise SystemExit({code})"])
    window = version_window.run_update(NEW, "setupEM", None)
    assert window.process.waitForStarted(10000)
    window.close()
    assert window.isVisible(), "stays open while pip works"
    end = time.time() + 30
    while window.exit_code is None and time.time() < end:
        app.processEvents()
        time.sleep(0.02)
    if code:
        assert window.exit_code == 1 and window.process.state() == QProcess.NotRunning
        assert "hello" in window.output.toPlainText() and "did not work" in window.status.text()
        window.close()
        assert not window.isVisible()
    else:
        assert window.exit_code == 0 and not window.isVisible()


# ---------------------------------------------------------------- the model that is open

@pytest.fixture(params=[em, thermal], ids=["setupEM", "setupThermal"])
def program(request):
    QApplication.instance() or QApplication([])
    windows = []
    request.param.saved_values.clear()      # one for all windows of a process, an earlier test may have filled it

    def start(*arguments):
        windows.append(request.param.open_main_window(request.param.parse_arguments(list(arguments))))
        return windows[-1]
    start.module = request.param
    yield start
    for window in windows:
        window.confirm_unsaved_script = lambda: True
        window.close()


def test_a_new_model_is_not_lost(program, monkeypatch, tmp_path):
    asked, answer = [], [QMessageBox.Cancel]
    monkeypatch.setattr(QMessageBox, "question", lambda *what: asked.append(what[2]) or answer[0])
    main = program()
    assert main.model_to_reopen() is None and main.confirm_model_without_file() and not asked, "nothing in it"
    main.file_tab.set_gds_file(str(tmp_path / "coil.gds"))
    assert not main.confirm_model_without_file() and len(asked) == 1
    answer[0] = QMessageBox.Discard
    assert main.confirm_model_without_file()
    answer[0] = QMessageBox.Save
    path = tmp_path / ("model." + main.CONFIG_SUFFIX)
    monkeypatch.setattr(main, "save_ask_filenamefile", lambda: main._write_config(str(path), keep_other_keys=False))
    assert main.confirm_model_without_file() and main.model_to_reopen() == (str(path), False)
    count = len(asked)
    assert main.confirm_model_without_file() and len(asked) == count, "it has a file now"
    assert program("-simcfg", str(path)).model_to_reopen() == (str(path), False)


def test_a_script_is_edited_in_place_again(program, monkeypatch, tmp_path):

    script = tmp_path / "model.py"
    opened = []
    script.write_text("")
    monkeypatch.setattr(program.module.MainWindow, "load_configuration_from_file",
                        lambda self, path, **options: opened.append((path, options)))
    monkeypatch.setattr(program.module.MainWindow, "_in_place_problem", lambda self, path: "")
    main = program("-simcfg", str(script), "--continue-with-script")
    assert opened == [(str(script), {"in_place": True})]
    main.script_model = SimpleNamespace(path=str(script), tool="palace")
    assert main.model_to_reopen() == (str(script), True)
    main.script_model = None
    with pytest.raises(SystemExit):
        program.module.parse_arguments(["--continue-with-script"])


def test_a_running_simulation_counts(program):
    tab = program().create_model_tab
    assert not tab.process_running()
    tab._piece_runner = {}
    assert tab.process_running()
    tab._piece_runner = None


def test_both_programs_have_the_window():
    assert em.MainWindow.show_version is thermal.MainWindow.show_version
