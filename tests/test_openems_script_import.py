# Import from *.py model with an openEMS script: it is read from its text and never run, because running it would
# simulate. Also: a model script is UTF-8, whatever the encoding of Windows is.
#
# Run from the repo root:   python -m pytest tests/test_openems_script_import.py

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from setupEM import setup_common  # noqa: E402
from setupEM.script_model import ScriptModel  # noqa: E402

HEAD = """from gds2openEMS import *
settings = {}
settings['unit'] = 1e-6
settings['margin'] = 70
settings['fstart'] = 0e9
settings['fstop'] = 110e9
settings['refined_cellsize'] = 2
simulation_ports = simulation_setup.all_simulation_ports()
simulation_ports.add_port(simulation_setup.simulation_port(portnumber=1, voltage=1, port_Z0=50, source_layernum=201, target_layername='TopMetal2', direction='x'))
"""
# all in one call: the script itself doesn't import openEMS
RUN_ALL = HEAD + "simulation_setup.runOpenEMS ([1], settings)\n"
# step by step, with a quote whose UTF-8 bytes the Windows encoding (cp1252) doesn't have
STEP_BY_STEP = "# \u201cquoted\u201d\n" + HEAD + """from openEMS import openEMS
FDTD = openEMS(EndCriteria=1e-4)
FDTD = simulation_setup.setupSimulation ([1], FDTD=FDTD, settings=settings)
simulation_setup.runSimulation ([1], FDTD=FDTD, settings=settings)
"""
PALACE = "# \u201cquoted\u201d, runSimulation() is not used here\n" + HEAD.replace("gds2openEMS", "gds2palace") + \
    "simulation_setup.create_palace ([1], settings)\n"


@pytest.fixture
def win(monkeypatch):
    app = QApplication.instance() or QApplication([])
    for name, answer in (("information", QMessageBox.Ok), ("warning", QMessageBox.Ok),
                         ("question", QMessageBox.Yes)):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, answer=answer, **k: answer))
    from setupEM.setupEM import MainWindow
    window = MainWindow()
    yield window
    window._script_dirty = False
    window._config_baseline = None
    window.close()
    app.processEvents()


def write(tmp_path, text):
    path = tmp_path / "line.py"
    path.write_text(text, encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("text", (RUN_ALL, STEP_BY_STEP), ids=("runOpenEMS", "step_by_step"))
def test_an_openems_script_is_read_and_not_run(win, tmp_path, monkeypatch, text):
    monkeypatch.setattr(setup_common, "probe_script", lambda path: pytest.fail("the import ran the script"))
    path = write(tmp_path, text)
    assert ScriptModel.from_file(path).tool == "openems"
    assert "openEMS" in win._in_place_problem(path)
    win.load_configuration_from_file(path)
    assert win.saved_values["fstop"] == 110 and win.saved_values["refined_cellsize"] == 2
    # the new model gets its own name, the script is protected
    assert win.saved_values["model_basename"] == "line_new"
    assert os.path.normcase(win.protected_source_model_path) == os.path.normcase(path)
    with open(path, encoding="utf-8") as f:
        assert f.read() == text


def test_a_palace_script_with_special_characters(win, tmp_path):
    path = write(tmp_path, PALACE)
    assert not setup_common.is_openems_model_script(path)
    assert ScriptModel.from_file(path).tool == "palace"
    assert setup_common.detect_model_script_kind(path) == setup_common.MODEL_KIND_EM
    win.load_configuration_from_file(path)
    assert win.saved_values["fstop"] == 110 and win.saved_values["model_basename"] == "line"
