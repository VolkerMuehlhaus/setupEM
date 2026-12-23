# Temperature unit of the field viewer for Elmer thermal results: °C by default (or the calling window's preference),
# K, or the rise above the lowest temperature of the model (ΔT). The unit applies to the color scale, the Min/Max
# fields and the markers; the loaded result stays in kelvin.
#
# Run from the repo root:   python -m pytest tests

import os
import sys

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
sys.path.insert(0, HERE)

from test_thermal_results import make_result  # noqa: E402  (result 305..400 K)


class _WindowWithPreference:
    APP_NAME = "setupThermal"

    def __init__(self, unit):
        self._unit = unit

    def temperature_unit(self):
        return self._unit


@pytest.fixture
def viewer(tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from setupEM import field_viewer
    run = str(tmp_path / "run")
    make_result(run)
    vtu = os.path.join(run, "thermal_results_t0001.vtu")
    windows = []

    def open_viewer(main_window=None, **kwargs):
        window = field_viewer.FieldViewerWindow(main_window or field_viewer._StandaloneMainWindow(), [vtu],
                                                "elmer_thermal", off_screen=True, **kwargs)
        windows.append(window)
        return window

    yield open_viewer
    for window in windows:
        window.close()


def drawn(window):
    """(lowest, highest) temperature of the drawn mesh, the color scale title, the Min/Max fields."""
    window._redraw()
    values = np.asarray(window._mesh_actor.mapper.dataset.point_data["temperature"])
    title = next(iter(window.plotter.scalar_bars.keys()))
    return (values.min(), values.max()), title, (float(window.clim_min_edit.text()),
                                                 float(window.clim_max_edit.text()))


def test_celsius_by_default(viewer):
    window = viewer()
    assert window._temp_unit == "C" and window.temp_unit_combo.currentText() == "°C"
    assert not window.temp_unit_row.isHidden()
    data, title, clim = drawn(window)
    assert data == (pytest.approx(305 - 273.15), pytest.approx(400 - 273.15))
    assert title == "temperature [°C]" and window.array_combo.itemText(window.array_combo.currentIndex()) == title
    assert clim == (pytest.approx(31.85), pytest.approx(126.85))
    assert window._full_mesh["temperature"].max() == pytest.approx(400), "the loaded result stays in kelvin"


def test_preference_and_argument(viewer):
    assert viewer(_WindowWithPreference("K"))._temp_unit == "K"
    assert viewer(_WindowWithPreference("C"))._temp_unit == "C"
    assert viewer(_WindowWithPreference("K"), temperature_unit="dT")._temp_unit == "dT"


def test_switching_the_unit_keeps_a_typed_range(viewer):
    window = viewer()
    window.clim_min_edit.setText("50")
    window.clim_max_edit.setText("100")
    window.temp_unit_combo.setCurrentIndex(window.temp_unit_combo.findData("K"))
    data, title, clim = drawn(window)
    assert data == (pytest.approx(305), pytest.approx(400)) and title == "temperature [K]"
    assert clim == (pytest.approx(323.15), pytest.approx(373.15))
    window.temp_unit_combo.setCurrentIndex(window.temp_unit_combo.findData("dT"))
    data, title, clim = drawn(window)
    assert data == (pytest.approx(0), pytest.approx(95)) and title == "temperature ΔT [K]"
    assert window.array_combo.itemText(window.array_combo.currentIndex()) == title, "the Field list says the same"
    assert clim == (pytest.approx(18.15), pytest.approx(68.15))
    window._on_clim_reset_clicked()
    assert drawn(window)[2] == (pytest.approx(0), pytest.approx(95))


def test_markers_in_the_unit(viewer):
    window = viewer()
    assert window._format_marker_value(400.0) == "126.85 °C"
    assert window._value_header() == "Value [°C]"
    window.temp_unit_combo.setCurrentIndex(window.temp_unit_combo.findData("K"))
    assert window._format_marker_value(400.0) == "400.00 K"
