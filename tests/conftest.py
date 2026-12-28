"""Every test starts without settings from an earlier one, so the order of the tests doesn't matter."""
import sys

import pytest


@pytest.fixture(autouse=True)
def no_settings_from_an_earlier_test():
    """saved_values is one dictionary per application for the whole process: the program opens one window, the tests
    open many. Only where the module is loaded already: some tests check what an import loads."""
    for name in ("setupEM.setupEM", "setupEM.setupThermal"):
        module = sys.modules.get(name)
        if module is not None:
            module.saved_values.clear()
