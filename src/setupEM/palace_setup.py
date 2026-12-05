########################################################################
#
# Copyright 2025-2026 Volker Muehlhaus and IHP PDK Authors
#
# Licensed under the GNU General Public License, Version 3.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    https://www.gnu.org/licenses/gpl-3.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
########################################################################

"""
palace_setup.py

Simulator > Check Palace Installation...: runs gds2palace's check_palace (the smoke test: a small
thru line through run_palace and combine_snp, compared with stored values) and shows its output in a
window. When the check finds no Palace, the window offers the one install route for this machine: on
Linux a button that runs gds2palace's install_palace (Palace from the pip package palace-solver, no
sudo), on Windows the Windows installer, which installs Palace in WSL. Both scripts come with
gds2palace 0.13.2 and newer.

The scripts are run as files of the installed gds2palace, not with python -m gds2palace.scripts.X:
an editable install of gds2palace can't import gds2palace.scripts, and in WSL there is no gds2palace
at all. On Windows the check runs in WSL with WSL's python3 (check_palace needs only the standard
library), the test data is passed by its /mnt path, and run_palace and combine_snp are the ones on
the PATH of a WSL login shell, as for a real run.
"""

import importlib.util
import os
import shlex
import sys

from PySide6.QtCore import QProcess, QProcessEnvironment, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

SCRIPTS_MIN_VERSION = "0.13.2"   # first gds2palace with check_palace and install_palace



def gds2palace_dir():
    """The folder of the installed gds2palace package, or None."""
    try:
        spec = importlib.util.find_spec("gds2palace")
    except (ImportError, ValueError):
        return None
    if spec is None or not spec.submodule_search_locations:
        return None
    return list(spec.submodule_search_locations)[0]


def find_script(name, package_dir=None):
    """The path of gds2palace's scripts/<name>.py, or None. In a wheel the scripts are in the package
    (gds2palace/scripts/), in a repository clone (editable install) next to workflow/gds2palace."""
    package_dir = package_dir or gds2palace_dir()
    if package_dir is None:
        return None
    for candidate in (os.path.join(package_dir, "scripts", name + ".py"),
                      os.path.join(package_dir, "..", "..", "scripts", name + ".py")):
        if os.path.isfile(candidate):
            return os.path.normpath(candidate)
    return None


def smoke_testdata(package_dir=None):
    """The folder of the smoke test model that ships with gds2palace, or None."""
    package_dir = package_dir or gds2palace_dir()
    if package_dir is None:
        return None
    folder = os.path.join(package_dir, "testdata", "palace_smoke")
    return folder if os.path.isfile(os.path.join(folder, "config.json")) else None


def windows_to_wsl_path(win_path):
    """C:\\Users\\... -> /mnt/c/Users/... (the same conversion as the run of a model)."""
    win_path = win_path.strip()
    if not win_path or ":" not in win_path:
        return win_path
    drive, rest = win_path.split(":", 1)
    return f"/mnt/{drive.lower()}/{rest.replace(chr(92), '/').lstrip('/')}"


def check_command(script, testdata, wsl):
    """(program, arguments) that run the smoke test. In WSL: a login shell, so that run_palace and
    combine_snp are found as for a real run, and -e, so that wsl.exe passes the line unchanged."""
    if wsl:
        line = (f"python3 -u {shlex.quote(windows_to_wsl_path(script))}"
                f" --testdata {shlex.quote(windows_to_wsl_path(testdata))}")
        return "wsl.exe", ["-e", "bash", "-lc", line]
    return sys.executable, ["-u", script, "--testdata", testdata]


def default_bin_dir():
    """Where install_palace writes run_palace: the venv's bin folder, else ~/.local/bin (its own rule)."""
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return os.path.join(sys.prefix, "bin")
    return os.path.join(os.path.expanduser("~"), ".local", "bin")


def install_command(script):
    """(program, arguments) that install Palace from palace-solver into this Python environment."""
    return sys.executable, ["-u", script, "--install"]


# check_palace's message when there is no Palace at all (exit code 2)
NO_PALACE = "no run_palace on PATH"


class PalaceSetupDialog(QDialog):
    """Runs the check and shows its output; own top-level window, non-modal, like Simplify GDS.

    When the check finds no run_palace, the window says how to get Palace on this machine. With
    `install` (Linux), a button runs install_palace in the same window: `install()` asks the user
    and returns (program, arguments), or None. Without it (Windows), the window names the
    Windows installer, which installs Palace in WSL."""

    def __init__(self, title, intro, program, arguments, install=None, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(title)
        self.resize(820, 560)
        self.exit_code = None
        self._install = install
        self._installing = False

        layout = QVBoxLayout(self)
        intro_label = QLabel(intro)
        intro_label.setWordWrap(True)
        layout.addWidget(intro_label)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        font.setStyleHint(QFont.Monospace)
        self.output.setFont(font)
        layout.addWidget(self.output, 1)

        self.status = QLabel("Running ...")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.install_button = QPushButton("Install Palace without sudo (pip package palace-solver)")
        self.install_button.setVisible(False)
        self.install_button.clicked.connect(self._start_install)
        buttons.addWidget(self.install_button)
        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self.stop)
        buttons.addWidget(self.stop_button)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(env)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._error)
        self._start(program, arguments)

    def _start(self, program, arguments):
        self.exit_code = None
        self.status.setText("Running ...")
        self.status.setStyleSheet("")
        self.stop_button.setEnabled(True)
        self.output.appendPlainText("> " + " ".join([program] + [shlex.quote(a) for a in arguments]) + "\n")
        self.process.start(program, arguments)

    def _read_output(self):
        text = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        self.output.moveCursor(self.output.textCursor().MoveOperation.End)
        self.output.insertPlainText(text.replace("\r\n", "\n"))
        self.output.ensureCursorVisible()

    def _set_status(self, text, color):
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {color}; font-weight: bold;")
        self.stop_button.setEnabled(False)

    def _finished(self, exit_code, exit_status):
        self._read_output()
        self.exit_code = exit_code
        if exit_status == QProcess.CrashExit:
            self._set_status("Stopped.", "red")
        elif exit_code == 0:
            self._set_status("Palace is ready.", "green")
        elif exit_code == 1:
            self._set_status("The smoke test failed: see the output above.", "red")
        elif exit_code == 2 and not self._installing and NO_PALACE in self.output.toPlainText():
            self._no_palace()
        elif exit_code == 2 and self._installing:
            self._set_status("Palace could not be installed: see the output above.", "red")
        else:
            self._set_status(f"The check could not run (exit code {exit_code}): see the output above.", "red")

    def _no_palace(self):
        if self._install is None:
            self._set_status("No Palace found in WSL. The Windows installer of gds2palace installs it there "
                             "(scripts/install_windows in the gds2palace repository).", "red")
            return
        self._set_status("No Palace found. Install it without sudo, from the pip package palace-solver, with the "
                         "button below. On a machine with sudo, the Linux installer of gds2palace can install the "
                         "Apptainer container instead (scripts/install_linux).", "red")
        self.install_button.setVisible(True)

    def _start_install(self):
        command = self._install()
        if command is None:
            return
        self.install_button.setVisible(False)
        self._installing = True
        self.output.appendPlainText("")
        self._start(*command)

    def _error(self, error):
        if error == QProcess.FailedToStart:
            self.exit_code = -1
            self._set_status(f"Could not start {self.process.program()}: {self.process.errorString()}", "red")

    def stop(self):
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.process.waitForFinished(3000)

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)
