# The Result Viewer's "Feed lines" view: for a model with port walls, combine_snp writes <model>_deembedding.json next
# to the calibrated result. The viewer plots the feed lines' impedance, effective permittivity and loss from it, and
# shows the calibration's own warnings in every display mode.
#
# Run from the repo root:   python -m pytest tests

import json
import os
import sys

import numpy as np
import pytest
import skrf as rf

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from setupEM import result_viewer as rv  # noqa: E402

FREQ = [1.0, 2.0, 3.0, 4.0, 5.0]


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def line(mode="single", z0=50.0, n_eff=2.0, loss=0.5):
    return {"mode": mode, "Z0_ohm": None if z0 is None else [z0 + k for k in range(len(FREQ))],
            "n_eff": [n_eff] * len(FREQ), "loss_dB_per_mm": [loss] * len(FREQ)}


def wall(side, ports, lines, doubtful=()):
    return {"side": side, "ports": ports, "frequencies_GHz": FREQ, "line": lines,
            "calibration_doubtful": list(doubtful)}


def model(tmp_path, name, walls, kinds=("", "_deembedded")):
    """A model's output folder with result files of the kinds given and, with walls, its calibration report."""
    out = tmp_path / "palace_model" / f"{name}_data" / "output" / name
    out.mkdir(parents=True)
    net = rf.Network(frequency=rf.Frequency(1, 5, 5, "GHz"), s=np.zeros((5, 2, 2)) + 0.1, z0=50)
    for kind in kinds:
        net.write_touchstone(str(out / f"{name}{kind}"))
    if walls is not None:
        (out / f"{name}_deembedding.json").write_text(json.dumps({"port_walls": walls}))
    return out


def viewer_for(tmp_path, checked=None):
    viewer = rv.ResultViewerWindow(rv._StandaloneMainWindow(str(tmp_path)))
    if checked is not None:
        viewer._checked_paths = {p for p in viewer._master_files if os.path.basename(p) in checked}
        viewer.redraw_plot()
    return viewer


def test_report_of_a_result_file(tmp_path):
    out = model(tmp_path, "amp", [wall("xmin", [1], [line()])], kinds=("", "_deembedded", "_dc_deembedded"))
    report = str(out / "amp_deembedding.json")
    assert rv.deembedding_info_of(str(out / "amp_deembedded.s2p")) == report
    assert rv.deembedding_info_of(str(out / "amp.s2p")) == report                # through its de-embedded file
    assert rv.deembedding_info_of(str(out / "amp_dc_deembedded.s2p")) is None    # no amp_dc_deembedding.json here
    assert rv.deembedding_info_of("") is None


def test_read_feed_lines(tmp_path):
    walls = [wall("xmin", [1], [line()]),
             wall("xmax", [2], [line()]),                                             # same line as xmin: merged
             wall("ymin", [3, 4], [line("common", 30.0, 2.1), line("differential", 90.0, 1.9)], ["port is not a shunt"]),
             wall("ymax", [5, 6, 7], [line("mode 1", None, 2.2)])]                    # three lines: no Z0
    out = model(tmp_path, "amp", walls)
    curves, doubtful = rv.read_feed_lines(str(out / "amp_deembedding.json"))
    assert [c["label"] for c in curves] == ["xmin, port 1 + xmax, port 2", "ymin, ports 3+4, common",
                                            "ymin, ports 3+4, differential", "ymax, ports 5+6+7, mode 1"]
    assert doubtful == ["ymin: port is not a shunt"]
    assert curves[0]["z0"][-1] == 54.0 and curves[0]["eps_eff"][0] == 4.0 and curves[0]["loss"][0] == 0.5
    assert curves[3]["z0"] is None and curves[3]["eps_eff"][0] == pytest.approx(4.84)
    assert rv.feed_value_at(curves[0], "feed_z0", 1.5) == pytest.approx(50.5)
    assert rv.feed_value_at(curves[0], "feed_z0", 9.0) is None                    # outside the frequency range
    assert rv.feed_value_at(curves[3], "feed_z0", 2.0) is None                    # no Z0


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '{"port_walls": [{"side": "xmin", "line": [{"mode": "single"}]}]}',
                                  '{"port_walls": [{"side": "xmin", "ports": [1], "frequencies_GHz": [1, 2]}]}'])
def test_unusable_report_gives_nothing(tmp_path, text):
    path = tmp_path / "x_deembedding.json"
    path.write_text(text)
    assert rv.read_feed_lines(str(path)) == ([], [])
    assert rv.read_feed_lines(str(tmp_path / "missing.json")) == ([], [])


def test_feed_view_needs_a_report(app, tmp_path):
    model(tmp_path, "plain", None)
    viewer = viewer_for(tmp_path, {"plain.s2p", "plain_deembedded.s2p"})
    assert not viewer.feed_radio.isEnabled()
    assert viewer.smith_mode == "phase"
    viewer.close()


def test_feed_view_plots_the_lines_once_per_model(app, tmp_path):
    model(tmp_path, "amp", [wall("xmin", [1], [line()]), wall("xmax", [2], [line(z0=60.0)])])
    model(tmp_path, "plain", None)
    viewer = viewer_for(tmp_path, {"amp.s2p", "amp_deembedded.s2p", "plain.s2p"})
    assert viewer.feed_radio.isEnabled()
    viewer.feed_radio.setChecked(True)
    assert viewer.smith_mode == "feed" and not viewer.param_group.isEnabled()
    axes = viewer.figure.axes
    assert [ax.get_ylabel() for ax in axes] == ["Line impedance Z0 (ohm)", "Effective permittivity", "Loss (dB/mm)"]
    assert [len(ax.lines) for ax in axes] == [2, 2, 2]     # raw and de-embedded share the report: two walls, once
    labels = [label for _, _, _, label in viewer._marker_feed]
    assert len(labels) == 2 and labels[0].endswith(": xmin, port 1") and labels[1].endswith(": xmax, port 2")
    assert list(axes[0].lines[1].get_ydata()) == [60.0, 61.0, 62.0, 63.0, 64.0]

    # marker: a line on each subplot and one table row per curve
    viewer._set_marker(2.5)
    table = viewer.marker_table
    assert table.rowCount() == 2 and table.columnCount() == 4
    assert [table.horizontalHeaderItem(c).text() for c in range(4)] == ["@ 2.5 GHz", "Z0 (Ω)", "eps_eff", "Loss (dB/mm)"]
    assert [table.item(1, c).text() for c in (1, 2, 3)] == ["61.500", "4.000", "0.500"]
    viewer._step_marker(1)
    assert viewer._marker_f_ghz == 3.0

    # the results with a report unchecked: back to dB + Phase, the button disabled
    viewer._checked_paths = {p for p in viewer._master_files if os.path.basename(p) == "plain.s2p"}
    viewer.redraw_plot()
    assert viewer.smith_mode == "phase" and viewer.phase_radio.isChecked()
    assert not viewer.feed_radio.isEnabled() and viewer.param_group.isEnabled()
    viewer.close()


def test_line_without_z0_is_left_out_of_the_impedance_plot_only(app, tmp_path):
    model(tmp_path, "amp", [wall("xmin", [1, 2, 3], [line("mode 1", None), line("mode 2", None, 2.5)])])
    viewer = viewer_for(tmp_path, {"amp_deembedded.s2p"})
    viewer.feed_radio.setChecked(True)
    assert [len(ax.lines) for ax in viewer.figure.axes] == [0, 2, 2]
    viewer._set_marker(2.0)
    assert viewer.marker_table.item(0, 1).text() == "—" and viewer.marker_table.item(1, 2).text() == "6.250"
    viewer.close()


def test_doubtful_calibration_is_shown_in_every_view(app, tmp_path):
    model(tmp_path, "amp", [wall("xmin", [1], [line()], ["port is not a pure shunt element"])])
    viewer = viewer_for(tmp_path, {"amp.s2p", "amp_deembedded.s2p"})
    assert viewer.smith_mode == "phase"
    text = viewer.warning_label.text()
    assert "Calibration doubtful" in text and "xmin: port is not a pure shunt element" in text
    assert text.count("Calibration doubtful") == 1
    viewer.feed_radio.setChecked(True)
    assert "Calibration doubtful" in viewer.warning_label.text()
    # only the raw result checked: its calibration is not what is shown
    viewer._checked_paths = {p for p in viewer._master_files if os.path.basename(p) == "amp.s2p"}
    viewer.phase_radio.setChecked(True)
    viewer.redraw_plot()
    assert "Calibration doubtful" not in viewer.warning_label.text()
    viewer.close()
