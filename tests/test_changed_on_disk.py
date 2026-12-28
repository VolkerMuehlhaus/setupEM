# A settings file that is open in the window is written again by another program, as a layout tool does at every export:
# the ports are numbered anew and the layout file is the new one. Save must not put the old ports back, and Create
# Model must not make a model of the new layout with the old ports. And: a settings file for a simulator that the
# program doesn't have is not opened.
#
# Run from the repo root:   python -m pytest tests

import json
import os

import pytest
from PySide6.QtWidgets import QMessageBox

from setupEM.config_update import port_wall_note
from test_port_walls import answer, app, close_window, gssg_gds, messages, open_window  # noqa: F401  (fixtures)
from test_return_applies import open_window as open_any_window

TAKE, KEEP = "Take them from the file", "Keep the ones of this window"


def export(path, change):
    """The layout tool writes the file again; change(data) is what the new export has."""
    data = json.load(open(path))
    change(data)
    with open(path, "w") as f:
        json.dump(data, f)


def one_port(data):
    data["ports"] = data["ports"][:1]


def port_numbers(window):
    return [p["portnumber"] for p in window.native_config_extra_struct()["ports"]]


@pytest.fixture
def opened(monkeypatch, app, messages, tmp_path):
    window, module = open_window(monkeypatch, gssg_gds(tmp_path / "line.gds"))
    window.save_all_tabs()
    data = {"application": "setupEM", "data_format": "1.0", "saved_values": dict(module.saved_values)}
    data["saved_values"].update(sim_path=str(tmp_path), model_basename="line_model")
    data.update(window.native_config_extra_struct())
    path = tmp_path / "line.simcfg"
    path.write_text(json.dumps(data))
    window.load_configuration_from_file(str(path))
    monkeypatch.setattr(window.create_model_tab.process, "start", lambda *args: None)       # no meshing
    yield window, str(path)
    close_window(window)


def test_save_takes_the_new_ports_and_keeps_the_other_settings(monkeypatch, opened):
    window, path = opened
    export(path, one_port)
    window.frequencies_tab.stop_edit.setText("77")
    asked = answer(monkeypatch, TAKE)
    assert window.save_current_file()
    assert len(asked) == 1 and "port 2: removed" in asked[0]
    data = json.load(open(path))
    assert [p["portnumber"] for p in data["ports"]] == [1] and data["saved_values"]["fstop"] == 77
    assert window.save_current_file() and len(asked) == 1, "asked once"


def test_save_can_keep_the_ports_of_the_window_or_stop(monkeypatch, opened):
    window, path = opened
    export(path, one_port)
    asked = answer(monkeypatch, "Cancel")
    assert not window.save_current_file() and len(json.load(open(path))["ports"]) == 1, "nothing written"
    asked = answer(monkeypatch, KEEP)
    assert window.save_current_file() and len(json.load(open(path))["ports"]) == 2 and len(asked) == 1


def test_create_model_asks_and_the_script_has_the_new_ports(monkeypatch, opened, tmp_path):
    window, path = opened
    export(path, one_port)
    tab = window.create_model_tab
    window.saved_values.update(preview_only=False, no_preview=True)
    answer(monkeypatch, "Cancel")
    tab.create_model()
    assert not os.path.exists(tmp_path / "line_model.py")
    asked = answer(monkeypatch, TAKE)
    tab.create_model()
    script = (tmp_path / "line_model.py").read_text()
    assert len(asked) == 1 and "portnumber=1" in script and "portnumber=2" not in script


def test_no_question_without_a_change_of_ports_or_layout(monkeypatch, opened):
    window, path = opened
    asked = answer(monkeypatch, "Cancel")
    window.saved_values.update(preview_only=False, no_preview=True)
    window.create_model_tab.create_model()                      # writes the link to the script into the file
    assert "model_script" in json.load(open(path))
    export(path, lambda data: data["saved_values"].update(fstop=12))
    assert window.save_current_file() and not asked


def test_the_settings_copy_of_create_model_is_no_change(monkeypatch, opened):
    window, path = opened
    window.create_model_tab.modelname_edit.setText("line")      # line.simcfg is also the file that is open
    window.create_model_tab.save_values()
    window.ports_tab.update_port_from_import(window.native_config_extra_struct()["ports"][:1])
    window.saved_values.update(preview_only=False, no_preview=True)
    asked = answer(monkeypatch, "Cancel")
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    window.create_model_tab.create_model()
    assert json.load(open(path))["written_with"] == "line.py"
    assert window.save_current_file() and not asked


def test_the_bar_offers_the_update(opened):
    window, path = opened
    export(path, one_port)
    window.tabs_widget.setCurrentWidget(window.mesh_tab)
    assert not window.info_bar.isHidden() and "line.simcfg was changed" in window.info_bar_label.text()
    assert port_numbers(window) == [1, 2]
    window.info_bar_button.click()
    assert port_numbers(window) == [1] and window.info_bar.isHidden()


def test_the_update_keeps_what_was_just_typed(opened):
    window, path = opened
    export(path, one_port)
    window.tabs_widget.setCurrentWidget(window.frequencies_tab)
    window.frequencies_tab.stop_edit.setText("77")      # still on this tab: not stored yet
    window.info_bar_button.click()
    assert port_numbers(window) == [1]
    assert float(window.frequencies_tab.stop_edit.text()) == 77 and window.saved_values["fstop"] == 77


def test_port_walls_at_other_sides_are_said(opened):
    window, path = opened
    def new_export(data):
        one_port(data)
        data["saved_values"]["boundary"] = ["PORTWALL"] + ["ABC"] * 5
    export(path, new_export)
    window.refresh_config_notice()
    window.info_bar_button.click()
    text = "Check the boundaries on the Mesh tab: the file has a port wall at xmin that this model doesn't have."
    assert window.info_bar_label.text() == text and not window.info_bar.isHidden()
    assert text in window.create_model_tab.log_area.toPlainText()


def test_port_wall_note():
    walls = {"boundary": ["PORTWALL", "ABC", "PORTWALL", "ABC", "ABC", "ABC"]}
    assert port_wall_note(walls, walls) == "" and port_wall_note(walls, {}) == ""
    assert port_wall_note({"boundary": "ABC"}, {"boundary": ["ABC"] * 6}) == ""
    assert port_wall_note({}, walls).endswith("the file has a port wall at xmin, ymin that this model doesn't have.")
    assert port_wall_note(walls, {"boundary": ["ABC", "PORTWALL"] + ["ABC"] * 4}).endswith(
        "at xmax that this model doesn't have, and this model has a port wall at xmin, ymin that the file doesn't have.")


def test_heat_sources(monkeypatch, app, messages, tmp_path):
    window = open_any_window(monkeypatch, "setupThermal")
    try:
        gds = gssg_gds(tmp_path / "line.gds")
        source = {"source_layernum": 201, "target_layername": "TopMetal2", "type": "source", "power": 0.1}
        path = tmp_path / "line.tsimcfg"
        path.write_text(json.dumps({"application": "setupThermal", "data_format": "1.0",
                                    "saved_values": {"GdsFile": gds}, "thermal": [source]}))
        window.load_configuration_from_file(str(path))
        export(path, lambda data: data["thermal"].append({**source, "source_layernum": 202, "power": 0.2}))
        asked = answer(monkeypatch, TAKE)
        assert window.save_current_file() and "layer 202: new" in asked[0]
        assert [t["power"] for t in json.load(open(path))["thermal"]] == [0.1, 0.2]
    finally:
        close_window(window)


def second_layer(data):
    data["ports"] += [{**port, "source_layernum": port["source_layernum"] + 50} for port in data["ports"][:1]]


def test_a_port_on_two_layers_is_not_opened(opened, messages, tmp_path):
    """The Ports tab has one row per port number: it kept only the last entry"""
    from setupEM import cli_common
    window, path = opened
    other = tmp_path / "gsg.simcfg"
    data = json.load(open(path))
    layer = data["ports"][0]["source_layernum"]
    second_layer(data)
    other.write_text(json.dumps(data))
    messages.clear()
    window.load_configuration_from_file(str(other))
    text = f"port 1: {layer}, {layer + 50}"
    assert window.config_file == path and port_numbers(window) == [1, 2]
    assert len(messages) == 1 and text in messages[0][1] and "not opened" in messages[0][1]
    assert text in cli_common.start_file_errors("setupEM", simcfg=str(other))[0]


def test_a_port_on_two_layers_is_not_taken_from_the_open_file(monkeypatch, opened, messages):
    window, path = opened
    before = window.native_config_extra_struct()["ports"]
    export(path, second_layer)
    on_disk = open(path).read()
    answer(monkeypatch, TAKE)
    messages.clear()
    assert not window.save_current_file()
    assert window.native_config_extra_struct()["ports"] == before and open(path).read() == on_disk
    assert any("port 1" in text and "Nothing was taken" in text for _kind, text in messages)


@pytest.mark.parametrize("ports", [None, "x", [None, {}], [{"portnumber": ""}, {"portnumber": ""}],
                                   [{"portnumber": 1}, {"portnumber": 2}]])
def test_other_port_lists_are_not_refused(ports):
    from setupEM.cli_common import unsupported
    assert unsupported({"ports": ports}, "setupEM") == ""


def test_a_file_for_another_simulator_is_not_opened(opened, messages, tmp_path):
    from setupEM import cli_common
    window, path = opened
    other = tmp_path / "other.simcfg"
    data = json.load(open(path))
    for simulator, refused in (("openems", True), ("palace", False)):
        data["simulator"] = simulator
        other.write_text(json.dumps(data))
        messages.clear()
        window.load_configuration_from_file(str(other))
        assert (window.config_file == path) is refused
        assert any("openems" in text for _kind, text in messages) is refused
        assert bool(cli_common.start_file_errors("setupEM", simcfg=str(other))) is refused
