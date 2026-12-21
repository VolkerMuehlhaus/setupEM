# GUI test (offscreen): the temperature unit of setupThermal (File > Preferences > Units, °C by default). The
# constant-temperature boundaries are shown and typed in that unit; the .tsimcfg file and the model script keep
# kelvin, so loading and saving a file gives the same file in either unit. Changing the preference converts the
# table. The conversion helpers of setup_common are checked too.
#
# Run from the repo root:   python -m pytest tests

import json
import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from setupEM import setup_common  # noqa: E402
from test_thermal_powers import LAYERS, XML, app, export, open_window  # noqa: E402,F401  (fixtures)

BOUNDARY = len(LAYERS)          # the row of the constant-temperature boundary (300 K) in the export


def test_conversions():
    assert setup_common.format_temperature(300, "C") == "26.85"
    assert setup_common.format_temperature(300, "K") == "300"
    assert setup_common.unit_to_kelvin("26.85", "C") == 300.0
    assert setup_common.unit_to_kelvin("25", "C") == 298.15
    assert setup_common.convert_temperature_text("300", "K", "C") == "26.85"
    assert setup_common.convert_temperature_text("26.85", "C", "K") == "300"
    assert setup_common.convert_temperature_text("", "K", "C") == ""
    assert setup_common.convert_temperature_text("abc", "K", "C") == "abc"
    assert setup_common.temperature_unit_label("C") == "\u00b0C"


def window_in(monkeypatch, export, unit):
    import setupEM.setupThermal as setupthermal
    monkeypatch.setattr(setupthermal.MainWindow, "temperature_unit", lambda self: unit)
    win, setupthermal, shown = open_window(monkeypatch, export)
    return win, setupthermal


def close(win):
    win._script_dirty = False
    win._config_baseline = None
    win.close()


def boundary_text(win):
    return win.thermal_tab.thermalobjectslist.item(BOUNDARY, 4).text()


def saved_temperature(win, setupthermal):
    assert win.thermal_tab.save_values()
    return [o.temp for o in setupthermal.thermal_objects.objects if o.type == "constanttemp"]


@pytest.mark.skipif(not os.path.isfile(XML), reason="needs gds2palace_ihp_sg13g2 next to this repo")
@pytest.mark.parametrize("unit, shown", [("C", "26.85"), ("K", "300.0")])   # K: as in the file
def test_boundary_in_the_unit_file_in_kelvin(app, monkeypatch, export, unit, shown):
    win, setupthermal = window_in(monkeypatch, export, unit)
    try:
        tab = win.thermal_tab
        assert boundary_text(win) == shown
        label = setup_common.temperature_unit_label(unit)
        assert tab.thermalobjectslist.horizontalHeaderItem(4).text() == f"Const. Temp ({label})"
        assert label in tab.temp_label.text()
        assert saved_temperature(win, setupthermal) == [300.0]
        assert not win.config_has_unsaved_changes(), "a file opened and saved again is the same"
    finally:
        close(win)


@pytest.mark.skipif(not os.path.isfile(XML), reason="needs gds2palace_ihp_sg13g2 next to this repo")
def test_typed_celsius_is_saved_in_kelvin(app, monkeypatch, export):
    win, setupthermal = window_in(monkeypatch, export, "C")
    try:
        win.thermal_tab.thermalobjectslist.item(BOUNDARY, 4).setText("25")
        assert saved_temperature(win, setupthermal) == [298.15]
        written = export.parent / "written.tsimcfg"
        win._write_config(str(written), keep_other_keys=False)
        temps = [o["temp"] for o in json.loads(written.read_text())["thermal"] if o["type"] == "constanttemp"]
        assert temps == [298.15]
    finally:
        close(win)


@pytest.mark.skipif(not os.path.isfile(XML), reason="needs gds2palace_ihp_sg13g2 next to this repo")
def test_changing_the_preference_converts_the_table(app, monkeypatch, export):
    win, setupthermal = window_in(monkeypatch, export, "C")
    try:
        tab = win.thermal_tab
        tab.temp_edit.setText("25")
        tab.set_temperature_unit("K")
        assert boundary_text(win) == "300" and tab.temp_edit.text() == "298.15"
        assert tab.thermalobjectslist.horizontalHeaderItem(4).text() == "Const. Temp (K)"
        assert saved_temperature(win, setupthermal) == [300.0]
        tab.set_temperature_unit("C")
        assert boundary_text(win) == "26.85" and tab.temp_edit.text() == "25"
    finally:
        close(win)

