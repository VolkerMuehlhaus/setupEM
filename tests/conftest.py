"""Every test starts without settings from an earlier one, so the order of the tests doesn't matter."""
import sys
import tempfile

import pytest
from PySide6 import QtCore

# Before a module of the program takes QSettings from PySide6: the tests have their own stored settings, in a folder that
# is deleted at the end. Else the recent files of the tests push those of the user out of the lists, 10 files each.
SETTINGS_FOLDER = tempfile.TemporaryDirectory(prefix="test_settings_", ignore_cleanup_errors=True)


class OwnSettings(QtCore.QSettings):
    def __init__(self, organization, application):
        super().__init__(QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope, organization, application)


QtCore.QSettings.setPath(QtCore.QSettings.IniFormat, QtCore.QSettings.UserScope, SETTINGS_FOLDER.name)
QtCore.QSettings = OwnSettings


@pytest.fixture(autouse=True)
def no_settings_from_an_earlier_test():
    """saved_values is one dictionary per application for the whole process: the program opens one window, the tests
    open many. Only where the module is loaded already: some tests check what an import loads."""
    for name in ("setupEM.setupEM", "setupEM.setupThermal"):
        module = sys.modules.get(name)
        if module is not None:
            module.saved_values.clear()
