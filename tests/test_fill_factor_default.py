# The File tab's "Correction for via array cross section" (settings['fill_factor_correction']) is enabled by default:
# for a new model and for a settings file without the setting (a KLayout EM export), and in the script setupEM's
# script writer makes from such a file. A model script keeps what it runs with: without the setting, gds2palace runs
# it without the correction, so it imports as disabled.
# Needs the sibling repo gds2palace_ihp_sg13g2 (GDS and stackup); skipped without it.
#
# Run from the repo root:   python -m pytest tests/test_fill_factor_default.py

import json
import os
import shutil
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
G2P = os.path.join(HERE, "..", "..", "gds2palace_ihp_sg13g2")
GDS = os.path.join(G2P, "workflow", "inductor_500pH_with_ports.gds")
XML = os.path.join(G2P, "XML_stackup", "legacy", "SG13G2_200um.xml")
pytestmark = pytest.mark.skipif(not (os.path.isfile(GDS) and os.path.isfile(XML)),
                                reason="needs gds2palace_ihp_sg13g2 next to this repo")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "generated_setupEM_palace.py")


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


def shown(win):
    return win.file_tab.fill_factor_box.currentText()


def write_config(tmp_path, **more):
    shutil.copy(GDS, tmp_path / "chip_em.gds")
    saved = {"unit": 1e-06, "GdsFile": "chip_em.gds", "SubstrateFile": os.path.abspath(XML),
             "cellname": "", "purpose": [0], "fstart": 0.0, "fstop": 7.0, "fstep": 1.0}
    saved.update(more)
    path = tmp_path / "export.simcfg"
    path.write_text(json.dumps({"application": "setupEM", "data_format": "1.0", "saved_values": saved,
                                "ports": []}), encoding="utf-8")
    return str(path)


def write_script(tmp_path, fill_factor_line):
    """setupEM's own script, with its fill_factor_correction line replaced (None: removed)."""
    gds = tmp_path / "chip_em.gds"
    shutil.copy(GDS, gds)
    text = (open(FIXTURE, encoding="utf-8").read()
            .replace("settings['GdsFile'] = 'inductor_500pH_with_ports.gds'",
                     f"settings['GdsFile'] = {str(gds).replace(os.sep, '/')!r}")
            .replace("settings['SubstrateFile'] = '../XML_stackup/legacy/SG13G2_200um.xml'",
                     f"settings['SubstrateFile'] = {os.path.abspath(XML).replace(os.sep, '/')!r}"))
    old = "settings['fill_factor_correction'] = False\n"
    assert old in text
    text = text.replace(old, "" if fill_factor_line is None else fill_factor_line + "\n")
    path = tmp_path / "chip_em.py"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_new_model_has_it_enabled(win):
    assert shown(win) == "enabled"
    from setupEM import setupEM
    win.save_all_tabs()
    assert setupEM.saved_values["fill_factor_correction"] is True


def test_settings_file_without_it_enables_it(win, tmp_path):
    win.load_configuration_from_file(write_config(tmp_path))
    assert shown(win) == "enabled"


def test_settings_file_with_its_own_value_keeps_it(win, tmp_path):
    win.load_configuration_from_file(write_config(tmp_path, fill_factor_correction=False))
    assert shown(win) == "disabled"


@pytest.mark.parametrize("line, expected", [(None, "disabled"),
                                            ("settings['fill_factor_correction'] = True", "enabled"),
                                            ("settings['fill_factor_correction'] = False", "disabled")])
def test_a_script_keeps_what_it_runs_with(win, tmp_path, line, expected):
    """A script without the setting runs without the correction in gds2palace: importing it doesn't switch it on."""
    win.load_configuration_from_file(write_script(tmp_path, line))
    assert shown(win) == expected


def test_script_writer_enables_it_for_a_settings_file_without_it():
    from setupEM import script_writer
    assert script_writer.READ_DEFAULTS["fill_factor_correction"] is True
    values = {"GdsFile": "chip_em.gds", "SubstrateFile": "stack.xml", "cellname": "", "purpose": [0],
              "fstart": 0.0, "fstop": 7.0, "fstep": 1.0, "refined_cellsize": 2.0, "margin": 50.0}
    text = script_writer.em_script_text(values, script_writer.ports_from_struct([]), False)
    assert "settings['fill_factor_correction'] = True" in text.splitlines()
