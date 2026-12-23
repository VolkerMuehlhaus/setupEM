"""Layers for thermal models only (<Layer Type="thermal">, stackup format 4.0): the Stackup Editor offers the type and
writes schemaVersion 4.0 with a stamp comment; setupEM leaves such layers out (Stackup Preview, port layers), while
setupThermal and the Stackup Editor show them marked "thermal only".

    python -m pytest tests/test_thermal_only_layers.py
"""
import xml.etree.ElementTree as ET

import pytest

from gds2palace import stackup_reader
from setupEM import setup_common as engine
from setupEM import stackup_writer

pytestmark = pytest.mark.skipif(not hasattr(stackup_reader.metal_layers_list, "without_thermal_layers"),
                                reason="needs gds2palace 0.18.0 or newer (stackup reader 1.12.0)")

STACKUP = '''<?xml version="1.0" encoding="UTF-8"?>
<Stackup schemaVersion="{schema}">
  <Materials>
    <Material Name="Ox" Type="Dielectric" Permittivity="4.1" ThermalConductivity="1.1" Color="fffcad" />
    <Material Name="Cu" Type="Conductor" Conductivity="5.8e7" ThermalConductivity="400" Color="39bfff" />
    <Material Name="TFR" Type="Resistor" Rs="25" />
    <Material Name="TFR_thermal" Type="Conductor" ThermalConductivity="100" />
  </Materials>
  <ELayers LengthUnit="um">
    <Dielectrics>
      <Dielectric Name="Ox" Material="Ox" Zmin="0" Zmax="10" />
    </Dielectrics>
    <Layers>
      <Layer Name="M2" Type="conductor" Material="Cu" Layer="10" Zmin="3" Zmax="4" />
      <Layer Name="TFR" Type="sheet" Material="TFR" Layer="146" Zmin="1.1" Zmax="1.1" />
      {heat}
      <Layer Name="M1" Type="conductor" Material="Cu" Layer="8" Zmin="0.5" Zmax="1" />
    </Layers>
  </ELayers>
</Stackup>'''

HEAT_TFR = '<Layer Name="HEAT_TFR" Type="thermal" Material="TFR_thermal" Layer="146" Zmin="1.1" Zmax="1.18" />'


def tree(schema="3.1", heat=HEAT_TFR):
    return ET.fromstring(STACKUP.format(schema=schema, heat=heat), parser=stackup_writer._comment_preserving_parser())


def saved(tmp_path, root):
    path = tmp_path / "out.xml"
    stackup_writer.save_stackup_tree(ET.ElementTree(root), str(path))
    return path.read_text(encoding="utf-8")


def stamps(text):
    return [line.strip() for line in text.splitlines() if "util_stackup_reader.py version" in line]


def test_the_editor_offers_the_type():
    assert "thermal" in stackup_writer.VALID_LAYER_TYPES


def test_a_thermal_layer_needs_format_4_0(tmp_path):
    root = tree()
    assert stackup_writer.required_schema_version(root) == "4.0"
    assert stackup_writer.validate_stackup(root) == []
    text = saved(tmp_path, root)
    assert 'schemaVersion="4.0"' in text
    assert stamps(text) == ["<!-- Stackup format 4.0 features used (thermal-only layers) require gds2palace "
                            "util_stackup_reader.py version 1.12.0 or newer -->"]


def test_without_a_thermal_layer_the_stamp_goes_and_the_version_stays(tmp_path):
    first = saved(tmp_path, tree())
    root = ET.fromstring(first.replace(HEAT_TFR, "").encode("utf-8"),
                         parser=stackup_writer._comment_preserving_parser())
    assert "HEAT_TFR" not in ET.tostring(root, encoding="unicode")
    text = saved(tmp_path, root)
    assert 'schemaVersion="4.0"' in text and stamps(text) == []


def test_pec_is_allowed_on_a_thermal_layer():
    root = tree(heat=HEAT_TFR.replace('Material="TFR_thermal"', 'Material="PEC"'))
    assert stackup_writer.validate_stackup(root) == []


def layers(tmp_path):
    path = tmp_path / "stackup.xml"
    path.write_text(STACKUP.format(schema="4.0", heat=HEAT_TFR), encoding="utf-8")
    return stackup_reader.read_substrate(str(path))


def test_setupem_leaves_them_out_setupthermal_keeps_them(tmp_path):
    from setupEM import setupEM, setupThermal
    _, _, metals = layers(tmp_path)
    em = setupEM.MainWindow.stackup_layers_for_this_model(None, metals)
    assert [m.name for m in em.metals] == ["M1", "TFR", "M2"]
    thermal = setupThermal.MainWindow.stackup_layers_for_this_model(None, metals)
    assert thermal is metals and "HEAT_TFR" in [m.name for m in thermal.metals]


def preview_texts(tmp_path, em=False, metal_label_fn=engine.default_stackup_metal_label):
    materials, dielectrics, metals = layers(tmp_path)
    if em:
        metals = metals.without_thermal_layers()
    calls, entries = engine.compute_stackup_layout(
        materials, dielectrics, metals, 1020, 1290,
        dielectric_color_fn=lambda m: engine.epsilon_to_color(m.eps, 95),
        dielectric_label_fn=engine.default_stackup_dielectric_label,
        metal_label_fn=metal_label_fn,
        via_label_suffix_fn=lambda metal, material: "", metal_color_fn=lambda m: None)
    return [args[2] for method, args in calls if method == "drawText"], {e["key"]: e["tooltip"] for e in entries}


def test_the_stackup_editor_preview_marks_them(tmp_path):
    texts, tooltips = preview_texts(tmp_path)
    assert engine.THERMAL_ONLY_MARK in texts
    assert "Only in thermal models" in tooltips["HEAT_TFR"]
    assert "Only in thermal models" not in tooltips["TFR"]
    assert "Rs=25.00 Ω" in texts   # the sheet keeps its label


def test_the_setupthermal_preview_marks_them_with_the_conductivity(tmp_path):
    from setupEM import setupThermal
    texts, _ = preview_texts(tmp_path, metal_label_fn=lambda metal, material, is_sheet:
                             setupThermal.MainWindow.stackup_metal_label(None, metal, material, is_sheet))
    assert any(text.startswith(engine.THERMAL_ONLY_MARK + ", ") for text in texts)


def test_the_setupem_preview_has_no_thermal_layer(tmp_path):
    texts, tooltips = preview_texts(tmp_path, em=True)
    assert engine.THERMAL_ONLY_MARK not in texts and "HEAT_TFR" not in tooltips


@pytest.mark.parametrize("change, feature", [
    (lambda text: text.replace('<Material Name="TFR" Type="Resistor" Rs="25" />',
                               '<Material Name="TFR" Type="Resistor" Rs="25" TC1="-1e-3" TNom="25" TMin="-40" TMax="125" />'),
     "temperature coefficients"),
    (lambda text: text.replace('<Stackup schemaVersion="3.1">', '<Stackup schemaVersion="3.1" Simulators="FEM_EM FEM_thermal">'),
     "Simulators"),
])
def test_temperature_coefficients_and_simulators_need_format_4_0(tmp_path, change, feature):
    text = change(STACKUP.format(schema="3.1", heat=""))
    root = ET.fromstring(text, parser=stackup_writer._comment_preserving_parser())
    assert stackup_writer.required_schema_version(root) == "4.0"
    assert stackup_writer.validate_stackup(root) == []
    saved_text = saved(tmp_path, root)
    assert 'schemaVersion="4.0"' in saved_text
    assert stamps(saved_text) == [f"<!-- Stackup format 4.0 features used ({feature}) require gds2palace "
                                  "util_stackup_reader.py version 1.12.0 or newer -->"]


def test_stamp_names_all_4_0_features(tmp_path):
    text = STACKUP.format(schema="3.1", heat=HEAT_TFR).replace(
        '<Stackup schemaVersion="3.1">', '<Stackup schemaVersion="3.1" Simulators="FEM_EM">')
    saved_text = saved(tmp_path, ET.fromstring(text, parser=stackup_writer._comment_preserving_parser()))
    assert "(thermal-only layers, Simulators)" in stamps(saved_text)[0]


@pytest.fixture
def em_window(monkeypatch, request):
    """A setupEM window, or with the parameter "setupThermal" a setupThermal window."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.Ok))
    import importlib
    module = importlib.import_module("setupEM." + getattr(request, "param", "setupEM"))
    monkeypatch.setattr(module, "get_preference", lambda app_name, key, default=None: default)
    monkeypatch.setattr(module.MainWindow, "_add_recent_file", lambda *a: None)
    window = module.open_main_window(module.parse_arguments([]))
    yield window
    window._script_dirty = False
    window._config_baseline = None
    window.close()
    app.processEvents()


def read_stackup_made_for(window, tmp_path, simulators):
    """The simulator note of the window after reading a stackup with Simulators="<simulators>"."""
    path = tmp_path / f"stackup_{simulators.replace(' ', '_')}.xml"
    path.write_text(STACKUP.format(schema="4.0", heat="").replace(
        '<Stackup schemaVersion="4.0">', f'<Stackup schemaVersion="4.0" Simulators="{simulators}">'), encoding="utf-8")
    window.saved_values["SubstrateFile"] = str(path)
    window.read_XML()
    return window.file_tab.XML_simulator_note


def test_setupem_notes_a_stackup_for_other_simulators(tmp_path, em_window):
    window = em_window
    for mode in (window.setPalaceMode, window.setElmerMode):         # both are FEM (EM)
        mode()
        assert read_stackup_made_for(window, tmp_path, "FEM_EM FEM_thermal").isHidden()
        note = read_stackup_made_for(window, tmp_path, "FDTD FEM_thermal")
        assert not note.isHidden() and "made for FDTD, FEM (thermal), not for FEM (EM) models" in note.text()


@pytest.mark.parametrize("em_window", ["setupThermal"], indirect=True)
def test_setupthermal_notes_a_stackup_made_for_em_only(tmp_path, em_window):
    assert read_stackup_made_for(em_window, tmp_path, "FEM_thermal").isHidden()
    note = read_stackup_made_for(em_window, tmp_path, "FDTD FEM_EM")
    assert not note.isHidden() and "made for FDTD, FEM (EM), not for FEM (thermal) models" in note.text()
