########################################################################
#
# Copyright 2026 Volker Muehlhaus and IHP PDK Authors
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
"""Help > Version information: the installed versions, the newest ones on PyPI, and a button that updates setupEM.

PyPI is asked when this window opens, in a thread, and at no other time. What can be updated and how: update.py.
The same window for setupEM and setupThermal, which come in one package.
"""

import os
import subprocess
import sys
import threading

from PySide6.QtCore import QObject, QProcess, Qt, Signal
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QGridLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout)

if __package__ in (None, ""):
    import update
    from solver_check import SolverCheckDialog
else:
    from . import update
    from .solver_check import SolverCheckDialog

LABELS = {"palace-solver": "Palace (palace-solver)"}
OFFLINE = "PyPI could not be reached, so the newest versions are not known. Is there an internet connection?"
RUNNING = "A simulation, meshing or Model Fit is still running. Update when it is finished."
NEW_PALACE = ("There is a newer Palace. It is not updated from here: run the installation script of gds2palace again to get "
              "it.")


class Answer(QObject):
    """Brings the versions from the thread to the window. No parent: the window may be closed before the answer comes."""
    ready = Signal(dict)


class VersionWindow(QDialog):
    def __init__(self, main_window):
        super().__init__(main_window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Version information")
        self.main_window = main_window
        self.have = update.installed()
        self.packages = []

        layout = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setHorizontalSpacing(30)
        for column, text in enumerate(("", "Installed", "Newest")):
            grid.addWidget(QLabel(f"<b>{text}</b>"), 0, column)
        self.newest_labels = {}
        rows = update.OWN + update.OPTIONAL + tuple(name for name in update.SHOWN if name in self.have)
        for row, name in enumerate(rows, start=1):
            grid.addWidget(QLabel(LABELS.get(name, name)), row, 0)
            version = QLabel(self.have.get(name, "not installed"))
            version.setTextInteractionFlags(Qt.TextSelectableByMouse)
            grid.addWidget(version, row, 1)
            self.newest_labels[name] = QLabel("..." if name in self.have else "")
            grid.addWidget(self.newest_labels[name], row, 2)
        grid.setColumnStretch(2, 1)
        layout.addLayout(grid)

        self.status = QLabel("Looking for newer versions ...")
        python = QLabel(f"Python {sys.version.split()[0]} in {sys.prefix}")
        python.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for label in (self.status, python):
            label.setWordWrap(True)
            label.setMinimumWidth(440)
            layout.addWidget(label)
        layout.addStretch(1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(self.close)
        self.update_button = QPushButton("Update and restart")
        self.update_button.clicked.connect(self.start_update)
        buttons.addButton(self.update_button, QDialogButtonBox.ActionRole)
        self.update_button.setVisible(False)        # after addButton(), which shows it
        layout.addWidget(buttons)

        answer = Answer()
        answer.ready.connect(self.show_newest)
        self.look_up = threading.Thread(target=self._ask, args=(answer, list(self.have)), daemon=True)
        self.look_up.start()

    @staticmethod
    def _ask(answer, names):
        latest = {}
        try:
            for name in names:
                latest[name] = update.newest(name)
        except Exception:       # no internet, a proxy, an answer that is no JSON: all the same for the user
            latest = {}
        answer.ready.emit(latest)

    def show_newest(self, latest):
        for name in self.have:
            self.newest_labels[name].setText(latest.get(name) or "unknown")
        self.packages = update.newer({name: self.have[name] for name in self.have if name not in update.SHOWN}, latest)
        reason = update.why_not()
        if not latest:
            text = OFFLINE
        elif reason:
            text = reason
        elif not self.packages:
            text = "Everything is up to date." if not self.new_palace(latest) else "setupEM is up to date."
        else:
            program = self.main_window.APP_NAME
            text = (f"There is a newer version. The update closes {program}, installs the new version from PyPI and starts "
                    f"{program} again. The solvers stay as they are. Let all simulations finish first.")
            self.update_button.setVisible(True)
        if self.new_palace(latest):
            text += "\n\n" + NEW_PALACE
        self.status.setText(text)
        self._fit_height()

    def _fit_height(self):
        """adjustSize() for the wrapped texts: it asks for a height that is too small for them first, and Qt then
        prints a warning on Windows."""
        layout = self.layout()
        layout.invalidate()
        width = self.sizeHint().width()
        self.resize(width, layout.totalHeightForWidth(width))

    def new_palace(self, latest):
        return bool(update.newer({name: self.have[name] for name in update.SHOWN if name in self.have}, latest))

    def start_update(self):
        window = self.main_window
        if window.create_model_tab.process_running():
            QMessageBox.information(self, "Update", RUNNING)
            return
        packages = list(self.packages)
        # a model without a file would be gone after the restart; then the question of Exit about unsaved changes
        if not window.confirm_model_without_file() or not window.close():
            return
        run_update(packages, window.APP_NAME, window.model_to_reopen())


def run_update(packages, program, model):
    """setupEM or setupThermal has just closed its window: update it and start it again."""
    if update.WINDOWS:
        subprocess.Popen(update.command(packages, program, model, own_window=True), cwd=os.path.expanduser("~"),
                         creationflags=subprocess.CREATE_NEW_CONSOLE)
        return None
    app = QApplication.instance()
    app.setQuitOnLastWindowClosed(False)        # the main window is closed already, the next one not there yet
    window = UpdateWindow(packages, program, model)
    window.show()
    app.setQuitOnLastWindowClosed(True)
    app.update_window = window                  # keeps it alive
    return window


class UpdateWindow(SolverCheckDialog):
    """Linux: shows the update while it runs, and closes when the new setupEM starts."""

    def __init__(self, packages, program, model):
        python, *arguments = update.command(packages, program, model)
        super().__init__(f"Update {program}", f"{program} is updated. It starts again by itself.", python, arguments,
                         solver=program)
        self.stop_button.setVisible(False)      # half an update would be worse than none
        self.close_button.setEnabled(False)

    def _finished(self, exit_code, exit_status):
        self._read_output()
        self.exit_code = exit_code
        self.close_button.setEnabled(True)
        if exit_code == 0 and exit_status == QProcess.NormalExit:
            self.close()
        else:
            self._set_status("The update did not work: see the output above.", "red")

    def _error(self, error):
        super()._error(error)
        self.close_button.setEnabled(self.process.state() == QProcess.NotRunning)

    def reject(self):       # the Escape key
        self.close()

    def closeEvent(self, event):
        # without the one of QDialog, which calls reject() and so close() again
        event.setAccepted(self.process.state() == QProcess.NotRunning)
