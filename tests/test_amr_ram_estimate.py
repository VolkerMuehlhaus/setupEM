"""The RAM estimate next to "AMR maximum DOF": measured Palace 0.19 and 0.20 runs against it.

The points are the extremes of the 207 runs that the fit in setupEM.py comes from (hpz2, 16 MPI ranks, complex
coarse solve, 2026-12-05): per version and order, the run closest to the upper bound and the largest run.
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from setupEM.setupEM import amr_ram_estimate_gb, amr_ram_note_text, update_amr_ram_estimate  # noqa: E402

# (Palace version, order, degrees of freedom, measured peak RAM in GB summed over ranks, model)
MEASURED = [
    ("0.19", 1, 62591, 4.4, "balun2x1_edgecoupled_do200_w8_s2_mesh5_order1"),
    ("0.19", 1, 345232, 16.3, "balun2x1_edgecoupled_do200_w8_s2_mesh1_order1"),
    ("0.19", 2, 670058, 11.6, "palace_transformer_imn_skin_mesh2"),
    ("0.19", 2, 4531352, 60.4, "palace_balun_amr5"),
    ("0.19", 3, 1706649, 13.7, "c4_frame_ports_mesh200nm_order3"),
    ("0.19", 3, 11111868, 76.7, "c4_frame_ports_mesh50nm_order3"),
    ("0.20", 1, 85692, 2.8, "palace_ind_frame_mesh2_order1"),
    ("0.20", 1, 345232, 6.8, "balun2x1_edgecoupled_do200_w8_s2_mesh1_order1"),
    ("0.20", 2, 1482242, 16.0, "L6n2_with_ports_2um_passi3D_testframe_ground"),
    ("0.20", 2, 4531046, 42.0, "palace_balun_amr5"),
    ("0.20", 3, 11111868, 53.6, "c4_frame_ports_mesh50nm_order3"),
]


@pytest.mark.parametrize("version, order, dof, peak, model", MEASURED)
def test_no_measured_run_lies_above_the_upper_bound(version, order, dof, peak, model):
    typical, upper = amr_ram_estimate_gb(str(dof), order)
    assert peak <= upper, model
    if version == "0.20":                       # typical is Palace 0.20: within 20 %
        assert 0.8 * typical <= peak <= 1.2 * typical, model


def test_order_changes_the_estimate():
    two, one, three = (amr_ram_estimate_gb("2000000", o)[0] for o in (2, 1, 3))
    assert one > two > three
    assert amr_ram_estimate_gb("abc") is None and amr_ram_note_text("") == ""


def test_default_amr_limit_reads_about_18_gb():
    # gds2palace's default AMR maximum, 2 million DOF, at order 2: 0.7 + 8.9 * 2, up to 1.6 + 15 * 2
    assert amr_ram_note_text("2000000") == "~18 GB RAM (up to 32 GB)"


def test_warning_above_the_memory_stop_limit():
    QApplication.instance() or QApplication([])
    label = QLabel()
    update_amr_ram_estimate("2000000", "100", label, order=2)
    assert label.text() == "~18 GB RAM (up to 32 GB)" and "Palace 0.19" in label.toolTip()
    update_amr_ram_estimate("2000000", "24", label, order=2)
    assert label.text().startswith("⚠") and "above 24 GB memory stop limit" in label.text()
    update_amr_ram_estimate("2000000", "24", label, order=3)          # order 3 fits: up to 15.8 GB
    assert not label.text().startswith("⚠")
