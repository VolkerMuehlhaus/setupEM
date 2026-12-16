# The stackups that come with setupEM: new models get the 300 um files, those of earlier versions are in
# data/previous, and a saved project or script that names one in setupEM's data folder finds it there.

import json
import os

import pytest

from setupEM.config_update import PREVIOUS_STACKUP_DIR, STACKUP_DIR, own_stackup_path
from setupEM.setup_common import resolve_missing_file_paths
from gds2palace import stackup_reader

CURRENT = ["IntM4TM2_FEM_300um.xml", "SG13CMOS5L_300um.xml", "SG13G2_FEM_300um.xml", "SG13G2_FEM_300um_passi3D.xml"]
PREVIOUS = ["IntM4TM2_FEM_250um.xml", "SG13CMOS5L_200um.xml", "SG13G2_100um.xml", "SG13G2_200um.xml",
            "SG13G2_FEM_200um.xml", "SG13G2_FEM_200um_passi3D.xml", "SG13G2_nosub.xml"]


def test_only_the_300um_stackups_are_offered():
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
