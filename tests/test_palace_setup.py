# Simulator > Check Palace Installation...: finding gds2palace's check_palace and install_palace, the commands (WSL
# on Windows), the output window with its install button when no Palace is found, and the menu entry. No Palace is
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

from setupEM import palace_setup  # noqa: E402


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


def test_scripts_found_in_a_wheel_and_in_a_repository_clone(tmp_path):
    wheel = tmp_path / "site-packages" / "gds2palace"
    touch(str(wheel / "scripts" / "check_palace.py"))
    assert palace_setup.find_script("check_palace", str(wheel)) == os.path.normpath(wheel / "scripts" / "check_palace.py")

    clone = tmp_path / "repo" / "workflow" / "gds2palace"
    os.makedirs(clone)
    touch(str(tmp_path / "repo" / "scripts" / "install_palace.py"))
    assert palace_setup.find_script("install_palace", str(clone)) == os.path.normpath(tmp_path / "repo" / "scripts" / "install_palace.py")

    assert palace_setup.find_script("check_palace", str(clone)) is None       # an older gds2palace


def test_smoke_testdata_needs_its_config(tmp_path):
    folder = tmp_path / "testdata" / "palace_smoke"
    os.makedirs(folder)
    assert palace_setup.smoke_testdata(str(tmp_path)) is None
    touch(str(folder / "config.json"))
    assert palace_setup.smoke_testdata(str(tmp_path)) == str(folder)


def test_installed_gds2palace_has_the_scripts():
    if palace_setup.find_script("check_palace") is None:
        pytest.skip("the installed gds2palace is older than 0.13.2")
    assert palace_setup.find_script("install_palace") is not None
    assert palace_setup.smoke_testdata() is not None


def test_check_runs_in_a_wsl_login_shell_with_mnt_paths():
    program, arguments = palace_setup.check_command(r"C:\Program Files\venv\gds2palace\scripts\check_palace.py",
                                                    r"D:\venv\gds2palace\testdata\palace_smoke", wsl=True)
    assert program == "wsl.exe"
    assert arguments[:3] == ["-e", "bash", "-lc"]          # -e: wsl.exe passes the line unchanged
    assert arguments[3] == ("python3 -u '/mnt/c/Program Files/venv/gds2palace/scripts/check_palace.py' "
                            "--testdata /mnt/d/venv/gds2palace/testdata/palace_smoke")


def test_check_and_install_on_linux_use_this_python():
    program, arguments = palace_setup.check_command("/v/check_palace.py", "/v/palace_smoke", wsl=False)
    assert (program, arguments) == (sys.executable, ["-u", "/v/check_palace.py", "--testdata", "/v/palace_smoke"])
    assert palace_setup.install_command("/v/install_palace.py") == (sys.executable, ["-u", "/v/install_palace.py", "--install"])


@pytest.mark.parametrize("code, status", [(0, "Palace is ready."), (1, "The smoke test failed"),
                                          (2, "The check could not run (exit code 2)")])
def test_window_shows_the_output_and_the_result(app, code, status):
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", sys.executable,
                                            ["-c", f"print('Palace 0.20.0 is ready: /x/run_palace'); raise SystemExit({code})"])
    try:
        wait(dialog)
        assert "Palace 0.20.0 is ready" in dialog.output.toPlainText()
        assert dialog.status.text().startswith(status)
        assert not dialog.stop_button.isEnabled()
    finally:
        dialog.close()


def test_window_reports_a_program_that_does_not_start(app):
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", "no-such-program-for-palace", [])
    try:
        end = time.time() + 10
        while dialog.exit_code is None and time.time() < end:
            QApplication.processEvents()
        assert "Could not start" in dialog.status.text()
    finally:
        dialog.close()


def test_stop_ends_a_running_command(app):
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", sys.executable, ["-c", "import time; time.sleep(60)"])
    try:
        assert dialog.process.waitForStarted(10000)
        dialog.stop()
        wait(dialog)
        assert dialog.status.text() == "Stopped."
    finally:
        dialog.close()


NO_PALACE = ["-c", "print('ERROR: no run_palace on PATH. Palace is started through this wrapper script'); "
                   "raise SystemExit(2)"]


def test_no_palace_offers_the_install_button_which_runs_in_the_same_window(app):
    installs = []

    def install():
        installs.append(1)
        return sys.executable, ["-c", "print('palace-solver provides Palace 0.19.0'); print('Palace 0.19.0 is ready')"]
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", sys.executable, NO_PALACE, install=install)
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
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", sys.executable, NO_PALACE, install=lambda: None)
    try:
        wait(dialog)
        dialog.install_button.click()
        assert dialog.install_button.isVisibleTo(dialog) and dialog.exit_code == 2
    finally:
        dialog.close()


def test_failed_install_is_reported(app):
    install = lambda: (sys.executable, ["-c", "print('ERROR: pip install failed'); raise SystemExit(2)"])  # noqa: E731
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", sys.executable, NO_PALACE, install=install)
    try:
        wait(dialog)
        dialog.install_button.click()
        wait(dialog)
        assert dialog.status.text().startswith("Palace could not be installed")
        assert not dialog.install_button.isVisibleTo(dialog)
    finally:
        dialog.close()


def test_no_palace_on_windows_names_the_windows_installer(app):
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", sys.executable, NO_PALACE, install=None)
    try:
        wait(dialog)
        assert not dialog.install_button.isVisibleTo(dialog)
        assert "Windows installer" in dialog.status.text() and "WSL" in dialog.status.text()
    finally:
        dialog.close()


def test_other_check_errors_offer_no_install(app):
    dialog = palace_setup.PalaceSetupDialog("Check", "intro", sys.executable,
                                            ["-c", "print('ERROR: the smoke test model was not found'); raise SystemExit(2)"],
                                            install=lambda: None)
    try:
        wait(dialog)
        assert not dialog.install_button.isVisibleTo(dialog)
    finally:
        dialog.close()


# ---------- the menu entries ----------

@pytest.fixture
def window(monkeypatch, app):
    module = __import__("setupEM.setupEM", fromlist=["MainWindow"])
    monkeypatch.setattr(module, "get_preference", lambda app_name, key, default=None: default)
    module.saved_values.clear()
    w = module.MainWindow()
    yield w
    if getattr(w, "palace_setup_window", None) is not None:
        w.palace_setup_window.close()
    w._script_dirty = False
    w._config_baseline = None
    w.close()


def test_simulator_menu_has_one_entry_for_palace(window):
    texts = [a.text() for a in window.simulator_menu.actions()]
    assert "Check Palace Installation..." in texts
    assert not any(t.startswith("Install") for t in texts)      # installing is offered by the check, when needed


def test_check_entry_opens_the_window_with_the_check_command(monkeypatch, window):
    if palace_setup.find_script("check_palace") is None:
        pytest.skip("the installed gds2palace is older than 0.13.2")
    called = []

    def fake_command(script, testdata, wsl):
        called.append((script, testdata, wsl))
        return sys.executable, ["-c", "print('smoke test stand-in')"]
    monkeypatch.setattr(palace_setup, "check_command", fake_command)
    dialog = window.check_palace_installation()
    wait(dialog)
    assert called[0][2] == (os.name == "nt")
    assert called[0][0].endswith("check_palace.py") and called[0][1].endswith("palace_smoke")
    assert "smoke test stand-in" in dialog.output.toPlainText()
    assert dialog.status.text() == "Palace is ready."


def test_check_entry_names_the_version_when_gds2palace_is_too_old(monkeypatch, window):
    shown = []
    monkeypatch.setattr(palace_setup, "find_script", lambda name, package_dir=None: None)
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda parent, title, text, *a: shown.append(text)))
    assert window.check_palace_installation() is None
    assert "0.13.2" in shown[0] and "pip install -U gds2palace" in shown[0]


def test_install_confirmation_returns_the_command_and_puts_run_palace_on_path(monkeypatch, window):
    asked = []
    monkeypatch.setattr(palace_setup, "find_script", lambda name, package_dir=None: "/v/install_palace.py")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda parent, title, text, *a: asked.append(text) or QMessageBox.Yes))
    monkeypatch.setenv("PATH", "")
    assert window._confirm_palace_install() == (sys.executable, ["-u", "/v/install_palace.py", "--install"])
    assert "palace-solver" in asked[0] and palace_setup.default_bin_dir() in asked[0]
    assert os.environ["PATH"].split(os.pathsep)[0] == palace_setup.default_bin_dir()


def test_install_declined(monkeypatch, window):
    monkeypatch.setattr(palace_setup, "find_script", lambda name, package_dir=None: "/v/install_palace.py")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda parent, title, text, *a: QMessageBox.No))
    assert window._confirm_palace_install() is None
