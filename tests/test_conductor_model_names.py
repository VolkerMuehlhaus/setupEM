# The Mesh and Boundaries tab offers the conductor models of the installed gds2palace
# (simulation_setup.CONDUCTOR_MODELS). Each one needs its name for designers and its line in the tooltip:
# a model that setupEM doesn't know yet would be listed under its bare setting value, without explanation
# (as 'hybrid' of gds2palace 0.18.0 was in setupEM 0.27.0).
#
# Run from the repo root:   python -m pytest tests/test_conductor_model_names.py

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

ALL_MODELS = ("surface", "hybrid", "solve_inside", "solve_inside_skin")
NAMES = {"surface": "Surface impedance (fastest)", "hybrid": "Hybrid (by trace width, experimental)",
         "solve_inside": "Solve inside (volume mesh)", "solve_inside_skin": "Solve inside + skin layers"}


def mesh_tab(monkeypatch, models):
    """The Mesh tab of a new window, as with a gds2palace that offers these conductor models."""
    QApplication.instance() or QApplication([])
    from setupEM import setupEM
    monkeypatch.setattr(setupEM, "GDS2PALACE_CONDUCTOR_MODELS", tuple(models))
    window = setupEM.MainWindow()
    return window, window.mesh_tab


def close(window):
    window._script_dirty = False
    window._config_baseline = None
    window.close()
    QApplication.instance().processEvents()


@pytest.mark.parametrize("models", [ALL_MODELS, ("surface", "solve_inside", "solve_inside_skin")],
                         ids=["with hybrid", "gds2palace 0.17"])
def test_every_conductor_model_has_its_name_and_tooltip_line(monkeypatch, models):
    window, tab = mesh_tab(monkeypatch, models)
    try:
        box = tab.conductor_model_box
        assert [box.itemData(index) for index in range(box.count())] == list(models)
        assert [box.itemText(index) for index in range(box.count())] == [NAMES[model] for model in models]
        lines = box.toolTip().split("\n")
        for model in ALL_MODELS:
            start = NAMES[model].split(" (")[0] + ":"
            assert any(line.startswith(start) for line in lines) == (model in models), start
    finally:
        close(window)


def test_installed_gds2palace_offers_no_model_without_a_name(monkeypatch):
    from setupEM import setupEM
    window, tab = mesh_tab(monkeypatch, setupEM.GDS2PALACE_CONDUCTOR_MODELS or ("surface", "solve_inside"))
    try:
        box = tab.conductor_model_box
        unnamed = [box.itemText(index) for index in range(box.count()) if box.itemText(index) == box.itemData(index)]
        assert not unnamed, f"conductor models without a name in setupEM: {unnamed}"
    finally:
        close(window)


def test_hybrid_is_saved_and_loaded(monkeypatch):
    from setupEM import setupEM
    window, tab = mesh_tab(monkeypatch, ALL_MODELS)
    try:
        box = tab.conductor_model_box
        box.setCurrentIndex(box.findData("hybrid"))
        assert tab.save_values() is not False
        assert setupEM.saved_values["conductor_model"] == "hybrid"
        box.setCurrentIndex(0)
        tab.load_values()
        assert box.currentData() == "hybrid"
    finally:
        close(window)
