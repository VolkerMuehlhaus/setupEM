"""ADS Momentum *.subst import: vias connect to layers imported as sheet (Ohm/Sq material).

Vias run from interface to interface. A metal with thickness sits on its interface, so a via
above it starts at the metal's top. A sheet has no thickness, so the via starts at the interface.
"""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from setupEM import momentum_import  # noqa: E402

MATDB = """<Materials>
  <Conductors>
    <Conductor name="Metal5" real="2.3e7 Siemens/m"/>
    <Conductor name="TopMetal1" real="2.8e7 Siemens/m"/>
    <Conductor name="MIM" real="{mim}"/>
    <Conductor name="Plate" real="3e7 Siemens/m"/>
    <Conductor name="Vmim" real="1e6 Siemens/m"/>
    <Conductor name="TopVia1" real="1e6 Siemens/m"/>
    <Conductor name="Vlow" real="1e6 Siemens/m"/>
  </Conductors>
  <Dielectrics><Dielectric name="SiO2" er_real="4.1" er_loss="0"/></Dielectrics>
</Materials>"""

# interfaces: 0 at 1 um, 1 at 1.5143 um, 2 at 2.3403 um
SUBST = """<SubstrateModel>
  <stack>
    <material materialname="SiO2" thick="1" thickunit="micron"/>
    <material materialname="SiO2" thick="0.5143" thickunit="micron"/>
    <material materialname="SiO2" thick="0.826" thickunit="micron"/>
    <material materialname="SiO2" thick="5" thickunit="micron"/>
    <material materialname="AIR"/>
  </stack>
  <layers>
    <layer materialname="Metal5" index="0" thick="0.49" thickunit="micron" layer="67" expand="0"/>
    {extra}
    <layer materialname="MIM" index="1" thick="{thick}" thickunit="micron" layer="36" sheet="1" expand="0"/>
    <layer materialname="TopMetal1" index="2" thick="2" thickunit="micron" layer="126" expand="0"/>
  </layers>
  <vias>
    <via materialname="TopVia1" index1="0" index2="2" layer="125"/>
    <via materialname="Vmim" index1="1" index2="2" layer="129"/>
    <via materialname="Vlow" index1="0" index2="1" layer="130"/>
  </vias>
</SubstrateModel>"""

PLATE = '<layer materialname="Plate" index="1" thick="0.3" thickunit="micron" layer="37" expand="0"/>'


def import_layers(tmp_path, mim, thick, extra=""):
  subst, matdb = tmp_path / "test.subst", tmp_path / "materials.matdb"
  subst.write_text(SUBST.format(thick=thick, extra=extra))
  matdb.write_text(MATDB.format(mim=mim))
  root = momentum_import.import_subst(str(subst), str(matdb), 300).tree.getroot()
  return {el.get("Name"): (el.get("Type"), float(el.get("Zmin")), float(el.get("Zmax")))
          for el in root.iter("Layer")}


# thickness up, thickness down, and a thick metal listed first on the same interface
@pytest.mark.parametrize("thick, extra", [("0.15", ""), ("-0.15", ""), ("0.15", PLATE)])
def test_vias_reach_a_sheet(tmp_path, thick, extra):
  layers = import_layers(tmp_path, "13.3 Ohm/Sq", thick, extra)
  assert layers["MIM"] == ("sheet", 1.5143, 1.5143)
  assert layers["Vmim"] == ("via", 1.5143, 2.3403)  # from above
  assert layers["Vlow"] == ("via", 1.49, 1.5143)    # from below
  assert layers["TopVia1"] == ("via", 1.49, 2.3403)  # beside it, from the top of Metal5


def test_via_starts_at_the_top_of_a_metal_with_thickness(tmp_path):
  layers = import_layers(tmp_path, "5e5 Siemens/m", "0.15")
  assert layers["MIM"] == ("conductor", 1.5143, 1.6643)
  assert layers["Vmim"] == ("via", 1.6643, 2.3403)


def test_suffix_choice_does_not_depend_on_the_order_of_names():
  names = [f"Via{i}_Merge0p360" for i in range(5)] + [f"Metal{i}_Array0p360" for i in range(5)]
  assert (momentum_import._find_majority_suffix(names, 4)
          == momentum_import._find_majority_suffix(names[::-1], 4) == "_Merge0p360")
