# setupEM's Simulator > Check Solver Installation... and setupThermal's Tools > Check Elmer Installation...:
# finding gds2palace's check_palace, check_elmer and install_palace, the commands (Palace in WSL on Windows, Elmer
# native), the output window with its install button when no Palace is found, and the menu entries. No solver is
# run: the window runs stand-in Python commands.
#
# Run from the repo root:   python -m pytest tests

import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from PySide6.QtCore import QProcess  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from setupEM import solver_check  # noqa: E402

NEW_GDS2PALACE = solver_check.find_script("check_elmer") is not None


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait(dialog, seconds=30):
    end = time.time() + seconds
    while dialog.process.state() != QProcess.NotRunning or dialog.exit_code is None:
        QApplication.processEvents()
        if time.time() > end:
            raise TimeoutError("the command did not finish")
        time.sleep(0.02)
    QApplication.processEvents()


def touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("")


def dialog_for(arguments, **kwargs):
    return solver_check.SolverCheckDialog("Check", "intro", sys.executable, arguments, **kwargs)


# ---------- finding the scripts and the test data ----------

def test_scripts_found_in_a_wheel_and_in_a_repository_clone(tmp_path):
    wheel = tmp_path / "site-packages" / "gds2palace"
    touch(str(wheel / "scripts" / "check_palace.py"))
    assert solver_check.find_script("check_palace", str(wheel)) == os.path.normpath(wheel / "scripts" / "check_palace.py")

    clone = tmp_path / "repo" / "workflow" / "gds2palace"
    os.makedirs(clone)
    touch(str(tmp_path / "repo" / "scripts" / "check_elmer.py"))
    assert solver_check.find_script("check_elmer", str(clone)) == os.path.normpath(tmp_path / "repo" / "scripts" / "check_elmer.py")

    assert solver_check.find_script("check_palace", str(clone)) is None       # an older gds2palace


def test_smoke_testdata_needs_its_config_or_expected_results(tmp_path):
    palace = tmp_path / "testdata" / "palace_smoke"
    elmer = tmp_path / "testdata" / "elmer_smoke"
    os.makedirs(palace)
    os.makedirs(elmer)
    assert solver_check.smoke_testdata("palace_smoke", str(tmp_path)) is None
    touch(str(palace / "config.json"))
    touch(str(elmer / "expected.json"))
    assert solver_check.smoke_testdata("palace_smoke", str(tmp_path)) == str(palace)
    assert solver_check.smoke_testdata("elmer_smoke", str(tmp_path)) == str(elmer)


def test_installed_gds2palace_has_the_scripts():
    if not NEW_GDS2PALACE:
        pytest.skip("the installed gds2palace is older than 0.13.2")
    for name in ("check_palace", "install_palace", "check_elmer"):
        assert solver_check.find_script(name) is not None, name
    assert solver_check.smoke_testdata("palace_smoke") is not None
    assert solver_check.smoke_testdata("elmer_smoke") is not None


# ---------- the commands ----------

def test_palace_check_runs_in_a_wsl_login_shell_with_mnt_paths():
    program, arguments = solver_check.check_command(r"C:\Program Files\venv\gds2palace\scripts\check_palace.py",
                                                    r"D:\venv\gds2palace\testdata\palace_smoke", wsl=True)
    assert program == "wsl.exe"
    assert arguments[:3] == ["-e", "bash", "-lc"]          # -e: wsl.exe passes the line unchanged
    assert arguments[3] == ("python3 -u '/mnt/c/Program Files/venv/gds2palace/scripts/check_palace.py' "
                            "--testdata /mnt/d/venv/gds2palace/testdata/palace_smoke")


def test_native_checks_and_install_use_this_python():
    program, arguments = solver_check.check_command("/v/check_palace.py", "/v/palace_smoke", wsl=False)
    assert (program, arguments) == (sys.executable, ["-u", "/v/check_palace.py", "--testdata", "/v/palace_smoke"])
    program, arguments = solver_check.check_command("/v/check_elmer.py", "/v/elmer_smoke", wsl=False,
                                                    extra=("--thermal-only",))
    assert arguments == ["-u", "/v/check_elmer.py", "--testdata", "/v/elmer_smoke", "--thermal-only"]
    assert solver_check.install_command("/v/install_palace.py") == (sys.executable, ["-u", "/v/install_palace.py", "--install"])


# ---------- the window ----------

@pytest.mark.parametrize("code, status", [(0, "Palace is ready."), (1, "The smoke test failed"),
                                          (2, "The check could not run (exit code 2)")])
def test_window_shows_the_output_and_the_result(app, code, status):
    dialog = dialog_for(["-c", f"print('Palace 0.20.0 is ready: /x/run_palace'); raise SystemExit({code})"])
    try:
        wait(dialog)
        assert "Palace 0.20.0 is ready" in dialog.output.toPlainText()
        assert dialog.status.text().startswith(status)
        assert not dialog.stop_button.isEnabled()
    finally:
        dialog.close()


def test_window_reports_a_program_that_does_not_start(app):
    dialog = solver_check.SolverCheckDialog("Check", "intro", "no-such-program-for-palace", [])
    try:
        end = time.time() + 10
        while dialog.exit_code is None and time.time() < end:
            QApplication.processEvents()
        assert "Could not start" in dialog.status.text()
    finally:
        dialog.close()


def test_stop_ends_a_running_command(app):
    dialog = dialog_for(["-c", "import time; time.sleep(60)"])
    try:
        assert dialog.process.waitForStarted(10000)
        dialog.stop()
        wait(dialog)
        assert dialog.status.text() == "Stopped."
    finally:
        dialog.close()


NO_PALACE = ["-c", "print('ERROR: no run_palace on PATH. Palace is started through this wrapper script'); "
                   "raise SystemExit(2)"]
NO_ELMER = ["-c", "print('ERROR: Elmer not found: ElmerSolver and ElmerGrid is missing.'); raise SystemExit(2)"]


def test_no_palace_offers_the_install_button_which_runs_in_the_same_window(app):
    installs = []

    def install():
        installs.append(1)
        return sys.executable, ["-c", "print('palace-solver provides Palace 0.19.0'); print('Palace 0.19.0 is ready')"]
    dialog = dialog_for(NO_PALACE, missing_text=solver_check.PALACE_MISSING_LINUX, install=install)
    try:
        wait(dialog)
        assert dialog.install_button.isVisibleTo(dialog)
        assert dialog.status.text().startswith("No Palace found. Install it without sudo")
        dialog.install_button.click()
        wait(dialog)
        assert installs == [1]
        assert not dialog.install_button.isVisibleTo(dialog)
        out = dialog.output.toPlainText()
        assert "no run_palace on PATH" in out and "Palace 0.19.0 is ready" in out     # one window, both runs
        assert dialog.status.text() == "Palace is ready."
    finally:
        dialog.close()


def test_install_declined_keeps_the_button(app):
    dialog = dialog_for(NO_PALACE, missing_text=solver_check.PALACE_MISSING_LINUX, install=lambda: None)
    try:
        wait(dialog)
        dialog.install_button.click()
        assert dialog.install_button.isVisibleTo(dialog) and dialog.exit_code == 2
    finally:
        dialog.close()


def test_failed_install_is_reported(app):
    install = lambda: (sys.executable, ["-c", "print('ERROR: pip install failed'); raise SystemExit(2)"])  # noqa: E731
    dialog = dialog_for(NO_PALACE, missing_text=solver_check.PALACE_MISSING_LINUX, install=install)
    try:
        wait(dialog)
        dialog.install_button.click()
        wait(dialog)
        assert dialog.status.text().startswith("Palace could not be installed")
        assert not dialog.install_button.isVisibleTo(dialog)
    finally:
        dialog.close()


def test_no_palace_on_windows_names_the_windows_installer(app):
    dialog = dialog_for(NO_PALACE)
    try:
        wait(dialog)
        assert not dialog.install_button.isVisibleTo(dialog)
        assert "Windows installer" in dialog.status.text() and "WSL" in dialog.status.text()
    finally:
        dialog.close()


def test_no_elmer_names_the_elmer_installer_without_a_button(app):
    dialog = dialog_for(NO_ELMER, solver="Elmer", missing_mark=solver_check.NO_ELMER,
                        missing_text=solver_check.ELMER_MISSING)
    try:
        wait(dialog)
        assert not dialog.install_button.isVisibleTo(dialog)
        assert "elmerfem.org" in dialog.status.text() and "ELMER_HOME" in dialog.status.text()
    finally:
        dialog.close()


def test_elmer_ready(app):
    dialog = dialog_for(["-c", "print('Elmer 26.2 is ready for thermal and EM models')"], solver="Elmer",
                        missing_mark=solver_check.NO_ELMER, missing_text=solver_check.ELMER_MISSING)
    try:
        wait(dialog)
        assert dialog.status.text() == "Elmer is ready."
    finally:
        dialog.close()


def test_other_check_errors_offer_no_install(app):
    dialog = dialog_for(["-c", "print('ERROR: the smoke test model was not found'); raise SystemExit(2)"],
                        missing_text=solver_check.PALACE_MISSING_LINUX, install=lambda: None)
    try:
        wait(dialog)
        assert not dialog.install_button.isVisibleTo(dialog)
    finally:
        dialog.close()


# ---------- the menu entries ----------

def open_main_window(monkeypatch, module_name):
    module = __import__(module_name, fromlist=["MainWindow"])
    monkeypatch.setattr(module, "get_preference", lambda app_name, key, default=None: default)
    module.saved_values.clear()
    return module.MainWindow()


def close_main_window(w):
    if getattr(w, "solver_check_window", None) is not None:
        w.solver_check_window.close()
    w._script_dirty = False
    w._config_baseline = None
    w.close()


@pytest.fixture
def window(monkeypatch, app):
    w = open_main_window(monkeypatch, "setupEM.setupEM")
    yield w
    close_main_window(w)


@pytest.fixture
def thermal_window(monkeypatch, app):
    w = open_main_window(monkeypatch, "setupEM.setupThermal")
    yield w
    close_main_window(w)


def fake_check(monkeypatch):
    called = []

    def fake_command(script, testdata, wsl, extra=()):
        called.append((script, testdata, wsl, tuple(extra)))
        return sys.executable, ["-c", "print('check stand-in')"]
    monkeypatch.setattr(solver_check, "check_command", fake_command)
    return called


def test_setupem_simulator_menu_has_one_check_entry(window):
    texts = [a.text() for a in window.simulator_menu.actions()]
    assert "Check Solver Installation..." in texts
    assert not any(t.startswith("Install") or "Palace Installation" in t for t in texts)


def test_check_follows_the_selected_solver(monkeypatch, window):
    if not NEW_GDS2PALACE:
        pytest.skip("the installed gds2palace is older than 0.13.2")
    called = fake_check(monkeypatch)
    window.check_solver_action.trigger()
    wait(window.solver_check_window)
    script, testdata, wsl, extra = called[-1]
    assert script.endswith("check_palace.py") and testdata.endswith("palace_smoke") and wsl == (os.name == "nt")
    assert window.solver_check_window.windowTitle() == "Check Palace Installation"
    assert window.solver_check_window.status.text() == "Palace is ready."

    window.setElmerMode()
    window.check_solver_action.trigger()
    wait(window.solver_check_window)
    script, testdata, wsl, extra = called[-1]
    assert script.endswith("check_elmer.py") and testdata.endswith("elmer_smoke") and not wsl and extra == ()
    assert window.solver_check_window.windowTitle() == "Check Elmer Installation"
    assert window.solver_check_window.status.text() == "Elmer is ready."


def test_setupthermal_checks_the_thermal_model_only(monkeypatch, thermal_window):
    if not NEW_GDS2PALACE:
        pytest.skip("the installed gds2palace is older than 0.13.2")
    called = fake_check(monkeypatch)
    thermal_window.check_elmer_action.trigger()
    wait(thermal_window.solver_check_window)
    script, testdata, wsl, extra = called[-1]
    assert script.endswith("check_elmer.py") and not wsl and extra == ("--thermal-only",)


def test_check_names_the_version_when_gds2palace_is_too_old(monkeypatch, window):
    shown = []
    monkeypatch.setattr(solver_check, "find_script", lambda name, package_dir=None: None)
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda parent, title, text, *a: shown.append(text)))
    assert window.check_solver_installation("Elmer") is None
    assert "check_elmer" in shown[0] and "0.13.2" in shown[0] and "pip install -U gds2palace" in shown[0]


def test_install_confirmation_returns_the_command_and_puts_run_palace_on_path(monkeypatch, window):
    asked = []
    monkeypatch.setattr(solver_check, "find_script", lambda name, package_dir=None: "/v/install_palace.py")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda parent, title, text, *a: asked.append(text) or QMessageBox.Yes))
    monkeypatch.setenv("PATH", "")
    assert window._confirm_palace_install() == (sys.executable, ["-u", "/v/install_palace.py", "--install"])
    assert "palace-solver" in asked[0] and solver_check.default_bin_dir() in asked[0]
    assert os.environ["PATH"].split(os.pathsep)[0] == solver_check.default_bin_dir()


def test_install_declined(monkeypatch, window):
    monkeypatch.setattr(solver_check, "find_script", lambda name, package_dir=None: "/v/install_palace.py")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda parent, title, text, *a: QMessageBox.No))
    assert window._confirm_palace_install() is None
