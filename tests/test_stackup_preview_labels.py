"""Stackup preview: the labels of metal and sheet rows keep clear of the via boxes that pass their row."""
from PySide6.QtCore import QRect

from gds2palace import stackup_reader, utilities
from setupEM import setup_common as engine


def preview(name, path=None):
    materials, dielectrics, metals = stackup_reader.read_substrate(path or utilities.get_stackup_path(name))
    calls, entries = engine.compute_stackup_layout(
        materials, dielectrics, metals, 1020, 1290,
        dielectric_color_fn=lambda m: engine.epsilon_to_color(m.eps, 95),
        dielectric_label_fn=engine.default_stackup_dielectric_label,
        metal_label_fn=engine.default_stackup_metal_label,
        via_label_suffix_fn=lambda metal, material: "", metal_color_fn=lambda m: None)
    boxes = {e["key"]: e["rect"] for e in entries if e["kind"] == "layer"}
    texts = {}
    for method, args in calls:
        if method == "drawText" and isinstance(args[0], QRect):
            texts[args[2]] = args[0]
    return metals, boxes, texts


def test_row_labels_keep_clear_of_passing_vias():
    """Cont passes the row of the resistor sheets, and LBE the row of BACKSIDEGND: no label of these rows
    starts inside a via box."""
    metals, boxes, texts = preview("SG13G2_FEM_200um.xml")
    lanes = [boxes[m.name] for m in metals.metals if (m.is_via or m.is_dielectric) and m.name in boxes]
    rows = [m.name for m in metals.metals if not (m.is_via or m.is_dielectric)]
    checked = 0
    for text, rect in texts.items():
        name = text.split(" (")[0].rstrip("…")
        if not any(row.startswith(name) for row in rows) or not name:
            continue
        checked += 1
        for lane in lanes:
            passes = lane.top() < rect.bottom() - 2 and rect.top() < lane.bottom() - 2
            assert not (passes and lane.left() <= rect.left() < lane.right()), (text, rect, lane)
    assert checked >= 10
    # the sheet whose slot Cont passes is still labelled, right of the box
    assert texts["RSIL"].left() >= boxes["Cont"].right()


def test_drawn_dielectric_at_a_metals_level_is_in_its_row(tmp_path):
    """Field oxide drawn with the z range of Activ: a box in the Activ row, between Activ and SUBGND, not a box in
    a via lane on top of them."""
    with open(utilities.get_stackup_path("SG13G2_FEM_200um.xml"), encoding="utf-8") as f:
        text = f.read()
    material = '<Material Name="Activ"'
    row = '<Layer Name="LBE"'
    assert text.count(material) == 1 and text.count(row) == 1
    text = text.replace(material, '<Material Name="FOX" Type="Dielectric" Permittivity="3.95" '
                                  'DielectricLossTangent="0" />\n    ' + material)
    text = text.replace(row, '<Layer Name="FOX_below_RES" Type="dielectric" Reference="EPI" Material="FOX" '
                             'Layer="315" Zmin="0" Zmax="0.4" />\n      ' + row)
    path = tmp_path / "fox.xml"
    path.write_text(text, encoding="utf-8")
    _, boxes, texts = preview(None, str(path))
    activ, fox, subgnd = boxes["Activ"], boxes["FOX_below_RES"], boxes["SUBGND"]
    assert activ.right() < fox.left() and fox.right() < subgnd.left()
    assert abs(fox.top() - activ.top()) < 1 and abs(fox.bottom() - activ.bottom()) < 1
    assert "FOX_below_RES (315)" in texts and "Activ (1)" in texts and "SUBGND (250)" in texts
    # without it, the row is as before
    _, plain, _ = preview("SG13G2_FEM_200um.xml")
    assert plain["Activ"].width() > activ.width()


def test_rows_without_a_passing_via_keep_their_full_label():
    _, _, texts = preview("SG13G2_FEM_200um.xml")
    assert "TopMetal2 (134)" in texts and "Metal1 (8)" in texts and "Rs=88.0 mΩ" in texts
