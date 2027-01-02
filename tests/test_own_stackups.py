# The stackups that come with setupEM: new models get the 300 um files (IHP) and the files of the open PDKs sky130A
# and gf180mcuD, those of earlier versions are in
# data/previous, and a saved project or script that names one in setupEM's data folder finds it there.

import json
import os
import xml.etree.ElementTree as ET

import pytest

from setupEM.config_update import PREVIOUS_STACKUP_DIR, STACKUP_DIR, own_stackup_path
from setupEM.setup_common import resolve_missing_file_paths
from gds2palace import stackup_reader

CURRENT = ["IntM4TM2_FEM_300um.xml", "SG13CMOS5L_300um.xml", "SG13G2_FEM_300um.xml", "SG13G2_FEM_300um_passi3D.xml",
           "gf180mcuD.xml", "sky130A.xml", "sky130A_passi3D.xml"]
PREVIOUS = ["IntM4TM2_FEM_250um.xml", "SG13CMOS5L_200um.xml", "SG13G2_100um.xml", "SG13G2_200um.xml",
            "SG13G2_FEM_200um.xml", "SG13G2_FEM_200um_passi3D.xml", "SG13G2_nosub.xml"]


def test_only_the_current_stackups_are_offered():
    assert sorted(f for f in os.listdir(STACKUP_DIR) if f.endswith(".xml")) == CURRENT
    assert sorted(os.listdir(PREVIOUS_STACKUP_DIR)) == PREVIOUS


@pytest.mark.parametrize("name", PREVIOUS)
def test_project_with_a_stackup_of_an_earlier_version(tmp_path, name):
    """The path setupEM stored before the update, in this installation, on Windows and on Linux"""
    (tmp_path / name).write_text("<a changed copy next to the project>")
    for folder in (STACKUP_DIR, r"C:\venv\Lib\site-packages\setupEM\data",
                   "/home/me/venv/lib/python3.12/site-packages/setupEM/data"):
        values = {"SubstrateFile": folder + "/" + name}
        messages = resolve_missing_file_paths(values, str(tmp_path))
        assert os.path.samefile(values["SubstrateFile"], os.path.join(PREVIOUS_STACKUP_DIR, name))
        assert len(messages) == 1 and name in messages[0] and "earlier setupEM version" in messages[0]
    assert stackup_reader.read_substrate(values["SubstrateFile"])[0]
    assert resolve_missing_file_paths(values, str(tmp_path)) == []      # saved again: found at once


def test_other_files_of_that_name_are_not_replaced(tmp_path):
    """SG13G2_200um.xml from any other folder can be the user's changed copy"""
    for path in ("D:/my_stackups/SG13G2_200um.xml", "SG13G2_200um.xml", "", None,
                 "C:/venv/Lib/site-packages/setupEM/data/mine.xml"):
        assert own_stackup_path(path) is None
    values = {"SubstrateFile": "D:/my_stackups/SG13G2_200um.xml"}
    assert resolve_missing_file_paths(values, str(tmp_path)) == []
    assert values["SubstrateFile"] == "D:/my_stackups/SG13G2_200um.xml"


def test_current_stackup_of_another_installation():
    path = own_stackup_path("C:/venv/Lib/site-packages/setupEM/data/SG13G2_FEM_300um.xml")
    assert os.path.samefile(path, os.path.join(STACKUP_DIR, "SG13G2_FEM_300um.xml"))


def test_200um_by_override_is_the_previous_stackup():
    """total_thickness and air_thickness 200 in the 300 um file: the heights of the 200 um file"""
    def heights(path, **overrides):
        _, dielectrics, metals = stackup_reader.read_substrate(path, variable_overrides=overrides)
        return [(x.name, round(x.zmin, 4), round(x.zmax, 4)) for x in dielectrics.dielectrics + metals.metals]
    for end in ("", "_passi3D"):
        assert heights(os.path.join(STACKUP_DIR, f"SG13G2_FEM_300um{end}.xml"), total_thickness=200, air_thickness=200) \
            == heights(os.path.join(PREVIOUS_STACKUP_DIR, f"SG13G2_FEM_200um{end}.xml"))


# Metal z above the silicon and native GDSII layer/datatype, see doc/stackups_sky130A_gf180mcuD.md
SKY130A = {"LI": (0.9361, 1.0361, 67, 20), "Mcon": (1.0361, 1.3761, 67, 44), "Metal1": (1.3761, 1.7361, 68, 20),
           "Via1": (1.7361, 2.0061, 68, 44), "Metal2": (2.0061, 2.3661, 69, 20), "Via2": (2.3661, 2.7861, 69, 44),
           "Metal3": (2.7861, 3.6311, 70, 20), "Via3": (3.6311, 4.0211, 70, 44), "Metal4": (4.0211, 4.8661, 71, 20),
           "Via4": (4.8661, 5.3711, 71, 44), "Metal5": (5.3711, 6.6311, 72, 20)}
GF180MCUD = {"Metal1": (1.23, 1.78, 34, 0), "Via1": (1.78, 2.38, 35, 0), "Metal2": (2.38, 2.93, 36, 0),
             "Via2": (2.93, 3.53, 38, 0), "Metal3": (3.53, 4.08, 42, 0), "Via3": (4.08, 4.68, 40, 0),
             "Metal4": (4.68, 5.23, 46, 0), "Via4": (5.23, 6.13, 41, 0), "Metal5": (6.13, 7.3225, 81, 0)}


@pytest.mark.parametrize("overrides", [{}, {"total_thickness": 100, "air_thickness": 1}])
@pytest.mark.parametrize("name, layers", [("sky130A.xml", SKY130A), ("sky130A_passi3D.xml", SKY130A),
                                          ("gf180mcuD.xml", GF180MCUD)])
def test_stackups_of_the_open_pdks(name, layers, overrides):
    """Heights and GDSII layers; total_thickness (default 200) goes up to the top of the passivation over Metal5"""
    path = os.path.join(STACKUP_DIR, name)
    _, dielectrics, metals = stackup_reader.read_substrate(path, variable_overrides=overrides)
    films = {d.name: d for d in dielectrics.dielectrics}
    silicon = films["Substrate"].zmax
    drawn = {m.name: (round(m.zmin - silicon, 4), round(m.zmax - silicon, 4), *stackup_reader.split_layer_id(m.layernum))
             for m in metals.metals if not m.is_dielectric}
    assert drawn == layers
    bottom, total = films["Substrate"].zmin, overrides.get("total_thickness", 200)
    passivation = {m.name: m for m in metals.metals if m.is_dielectric}
    if name == "sky130A_passi3D.xml":
        assert films["AIR"].zmin - silicon == pytest.approx(5.3711 + 0.3777)
        top, sides = passivation["Nitride_above_M5"], passivation["Nitride_sides_M5"]
        assert (top.zmin - silicon, top.zmax - bottom) == pytest.approx((6.6311, total))
        assert (sides.zmin - silicon, sides.zmax - silicon) == pytest.approx((5.3711, 6.6311))
    else:
        assert not passivation
        assert films["AIR"].zmin - bottom == pytest.approx(total)
    assert films["AIR"].zmax - bottom == pytest.approx(total + overrides.get("air_thickness", 100))


def test_conformal_passivation_follows_metal5():
    """The nitride is made from Metal5 (72/20), 0.07 um oxide and 0.4223 um nitride wider at each side"""
    root = ET.parse(os.path.join(STACKUP_DIR, "sky130A_passi3D.xml")).getroot()
    derived = [(d.get("Layer"), d.get("Operation"), d.get("Oversize"),
                [(o.get("Layer"), o.get("Datatype")) for o in d.iter("Operand")]) for d in root.iter("DerivedLayer")]
    assert derived == [("900", "SIZE", "=0.07+0.4223", [("72", "20")]), ("901", "NOT", None, [("900", None), ("72", "20")])]
    assert [e.get("Layer") for e in root.iter("Layer") if e.get("Type") == "dielectric"] == ["900", "901"]


@pytest.mark.parametrize("name, simulators", [
    ("sky130A.xml", "FDTD FEM_EM MOM"), ("gf180mcuD.xml", "FDTD FEM_EM MOM"),
    ("sky130A_passi3D.xml", "FDTD FEM_EM")])       # MoM solvers need flat dielectrics without a drawn outline
def test_simulators_of_the_open_pdk_stackups(name, simulators):
    """Not for thermal models; MoM only for the planar files"""
    root = ET.parse(os.path.join(STACKUP_DIR, name)).getroot()
    assert root.get("Simulators") == simulators
    drawn = [e for e in root.iter("Dielectric") if e.get("Boundary")] + list(root.iter("DerivedLayer"))
    assert bool(drawn) == ("MOM" not in simulators)


def test_set_of_pieces_finds_it(tmp_path):
    from test_piece_set import make_stacked_set
    from setupEM.piece_set import PieceSet
    path = make_stacked_set(tmp_path)
    file = tmp_path / "assembly_split_pieces" / "U1.simcfg"
    data = json.loads(file.read_text())
    data["saved_values"]["SubstrateFile"] = "/old/setupEM/data/IntM4TM2_FEM_250um.xml"
    file.write_text(json.dumps(data))
    s = PieceSet(path)
    assert os.path.samefile(s.effective_values(s.rows()[1])["SubstrateFile"],
                            os.path.join(PREVIOUS_STACKUP_DIR, "IntM4TM2_FEM_250um.xml"))
