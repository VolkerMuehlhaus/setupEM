"""Stackup preview: metals at the top or bottom edge of a dielectric, and outside of all dielectrics."""
from pathlib import Path

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QPen

from gds2palace import stackup_reader
from setupEM import setup_common as engine

HEIGHT = 1290
PCB = Path(engine.__file__).parents[1] / "examples" / "pcb_lowpass" / "pcb_ro4003.xml"

# a die upside down: EPI on top of SiO2, Activ at the upper edge of SiO2, backside metal on top of everything
FLIPPED = """<?xml version="1.0"?>
<Stackup schemaVersion="3.0">
  <Materials>
    <Material Name="Metal" Type="Conductor" Conductivity="2e7" Color="39bfff" />
    <Material Name="SiO2" Type="Dielectric" Permittivity="4.1" DielectricLossTangent="0" Color="fffcad" />
    <Material Name="EPI" Type="Semiconductor" Permittivity="11.9" DielectricLossTangent="0" Conductivity="5" Color="294fff" />
    <Material Name="AIR" Type="Dielectric" Permittivity="1" DielectricLossTangent="0" Color="d0d0d0" />
  </Materials>
  <ELayers LengthUnit="um">
    <Dielectrics>
      <Dielectric Name="EPI" Material="EPI" Thickness="3.75" />
      <Dielectric Name="SiO2" Material="SiO2" Thickness="5" />
    </Dielectrics>
    <Layers>
      <Layer Name="Metal1" Type="conductor" Zmin="1" Zmax="2" Material="Metal" Layer="8" />
      <Layer Name="Cont" Type="via" Zmin="2" Zmax="4.6" Material="Metal" Layer="6" />
      <Layer Name="RES" Type="sheet" Zmin="4.6" Zmax="4.6" Material="PEC" Layer="12" />
      <Layer Name="Activ" Type="conductor" Zmin="4.6" Zmax="{activ_top}" Material="Metal" Layer="1" />
      <Layer Name="LBE" Type="dielectric" Reference="RES" ReferenceEdge="Top" Zmin="0.4" Zmax="{lbe_top}" Material="AIR" Layer="157" />
      <Layer Name="BACK" Type="sheet" Zmin="{back}" Zmax="{back}" Material="PEC" Layer="251" />
    </Layers>
  </ELayers>
</Stackup>
"""


def preview(path):
    materials, dielectrics, metals = stackup_reader.read_substrate(str(path))
    calls, entries = engine.compute_stackup_layout(
        materials, dielectrics, metals, 1020, HEIGHT,
        dielectric_color_fn=lambda m: engine.epsilon_to_color(m.eps, 95),
        dielectric_label_fn=engine.default_stackup_dielectric_label,
        metal_label_fn=engine.default_stackup_metal_label,
        via_label_suffix_fn=lambda metal, material: "", metal_color_fn=lambda m: None)
    return calls, {e["key"]: e["rect"] for e in entries}


def flipped(tmp_path, activ_top="5", lbe_top="4.15", back="8.75"):
    path = tmp_path / "flipped.xml"
    path.write_text(FLIPPED.format(activ_top=activ_top, lbe_top=lbe_top, back=back), encoding="utf-8")
    return preview(path)


def texts(calls):
    return [args[2] for method, args in calls if method == "drawText"]


def red_texts(calls):
    found, pen = [], None
    for method, args in calls:
        if method == "setPen":
            pen = args[0]
        elif method == "drawText" and isinstance(pen, QPen) and pen.color().getRgb()[:3] == (220, 0, 0):
            found.append(args[2])
    return found


def ticks(calls):
    """the short vertical lines that mark a layer reaching past the top of the drawing"""
    return [args for method, args in calls if method == "drawLine" and args[0] == args[2] and args[1] - args[3] == 8]


@pytest.mark.parametrize("noise", ["", "0000000000001"])
def test_metal_at_the_top_edge(tmp_path, noise):
    """Rounding noise from a chain of References is no overlap: the same drawing as without it."""
    calls, boxes = flipped(tmp_path, "5.0" + noise, "4.15" + noise, "8.75" + noise)
    assert red_texts(calls) == [] and ticks(calls) == []
    assert "-0µm" not in texts(calls)
    # Activ fills its row up to the edge, the sheet beside it stays at the lower end of the row
    assert abs(boxes["Activ"].top() - boxes["SiO2"].top()) <= 1
    assert abs(boxes["Activ"].bottom() - boxes["RES"].bottom()) <= 1
    assert abs(boxes["Cont"].top() - boxes["Activ"].bottom()) <= 1
    # the backside metal is on top of EPI, and inside the canvas
    assert abs(boxes["BACK"].bottom() - boxes["EPI"].top()) <= 1
    assert boxes["BACK"].top() > 0


def test_layer_far_above_its_reference_metal_is_a_normal_box(tmp_path):
    """LBE refers to a sheet it does not touch: not drawn as a passivation on that metal."""
    calls, boxes = flipped(tmp_path)
    assert "LBE (157)" in texts(calls)
    assert abs(boxes["LBE"].top() - boxes["EPI"].top()) <= 1
    assert abs(boxes["LBE"].bottom() - boxes["EPI"].bottom()) <= 1


def test_a_real_overlap_is_still_shown(tmp_path):
    calls, boxes = flipped(tmp_path, activ_top="6.5")
    assert "-1.5µm" in red_texts(calls)
    assert boxes["Activ"].top() < boxes["SiO2"].top() - 5
    assert ticks(calls) == []
    # a tenth of a nanometer is an overlap, too: it would give bad mesh cells
    calls, _ = flipped(tmp_path, activ_top="5.0001")
    assert "-0.0001µm" in red_texts(calls)


def test_layer_that_reaches_past_the_top_is_cut(tmp_path):
    calls, _ = flipped(tmp_path, activ_top="20")
    assert len(ticks(calls)) == 3


@pytest.mark.skipif(not PCB.is_file(), reason="needs src/examples (not in the wheel): run from the source tree")
def test_metal_outside_the_dielectrics():
    """Printed circuit board: copper on top of and below the only dielectric."""
    calls, boxes = preview(PCB)
    top, board, bottom = boxes["Top"], boxes["RO4003"], boxes["Bottom"]
    assert abs(top.bottom() - board.top()) <= 1 and abs(bottom.top() - board.bottom()) <= 1
    assert 0 < top.top() < top.bottom() - 10 and bottom.top() + 10 < bottom.bottom() < HEIGHT
    assert red_texts(calls) == [] and ticks(calls) == []
    for method, args in calls:
        if method == "drawText" and isinstance(args[0], QRect):
            assert 0 <= args[0].top() and args[0].bottom() <= HEIGHT, args


def test_no_negative_zero():
    assert engine.format_um(-1e-13) == "0µm"
    assert engine.format_um(-0.0001) == "-0.0001µm"
