# A settings file (*.simcfg / *.tsimcfg) that names its GDS file or stackup relative to its own folder, also with a
# folder in the path ("../../../SG13G2_FEM_200um.xml": several model folders sharing one stackup): opened from any
# working directory, the path is taken from the settings file's folder, and saving writes it relative again (issue
# #75). Before, such a path was taken from setupEM's working directory, and when it was not found there, the stackup
# that ships with gds2palace was used instead, with only a note in the log.
#
# Run from the repo root:   python -m pytest tests

import json
import os
import shutil

from test_port_walls import STACKUP, app, close_window, gssg_gds, messages, open_window  # noqa: F401  (fixtures)

from setupEM.config_update import portable_file_paths, relative_file_paths
from setupEM.setup_common import resolve_missing_file_paths

STACKUP_NAME = "SG13G2_FEM_200um.xml"


def same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def shared_stackup_case(tmp_path):
    """testcase/<stackup> shared by testcase/models/dev/m1, and an unrelated working directory."""
    shared = tmp_path / "testcase" / STACKUP_NAME
    model = tmp_path / "testcase" / "models" / "dev" / "m1"
    model.mkdir(parents=True)
    shutil.copy(STACKUP, shared)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return str(shared), model, elsewhere


def test_a_relative_path_is_taken_from_the_settings_files_folder(tmp_path, monkeypatch):
    shared, model, elsewhere = shared_stackup_case(tmp_path)
    (model / "line.gds").write_text("")
    monkeypatch.chdir(elsewhere)
    values = {"SubstrateFile": "../../../" + STACKUP_NAME, "GdsFile": "line.gds"}
    assert resolve_missing_file_paths(values, str(model)) == [], "the file the settings file names: no message"
    assert same(values["SubstrateFile"], shared), "not the stackup that ships with gds2palace"
    assert same(values["GdsFile"], model / "line.gds")
    # Windows separators in a relative path
    values = {"SubstrateFile": "..\\..\\..\\" + STACKUP_NAME}
    assert resolve_missing_file_paths(values, str(model)) == [] and same(values["SubstrateFile"], shared)


def test_a_relative_path_is_never_taken_from_the_working_directory(tmp_path, monkeypatch):
    shared, model, elsewhere = shared_stackup_case(tmp_path)
    (elsewhere / "sub").mkdir()
    (elsewhere / "sub" / "line.gds").write_text("")
    monkeypatch.chdir(elsewhere)
    values = {"GdsFile": "sub/line.gds"}
    resolve_missing_file_paths(values, str(model))
    assert values["GdsFile"] == "sub/line.gds", "not found next to the settings file: stays as written"
    (model / "line.gds").write_text("")
    messages = resolve_missing_file_paths(values, str(model))
    assert same(values["GdsFile"], model / "line.gds") and len(messages) == 1, "same name next to it: said so"


def test_portable_file_paths(tmp_path):
    folder = tmp_path / "a" / "b"
    stored = {"GdsFile": "line.gds", "SubstrateFile": "../../" + STACKUP_NAME}
    loaded = {"GdsFile": str(folder / "line.gds").replace("\\", "/"),
              "SubstrateFile": str(tmp_path / STACKUP_NAME).replace("\\", "/"), "fstop": 100}
    relative = relative_file_paths(stored, loaded, str(folder))
    assert set(relative) == {"GdsFile", "SubstrateFile"}
    assert portable_file_paths(loaded, relative, str(folder)) == dict(loaded, **stored), "saved as it was"
    assert portable_file_paths(loaded, relative, str(tmp_path))["SubstrateFile"] == STACKUP_NAME, "another folder"
    assert portable_file_paths(loaded, relative, str(tmp_path))["GdsFile"] == "a/b/line.gds"
    chosen = dict(loaded, SubstrateFile="D:/other/" + STACKUP_NAME)
    assert portable_file_paths(chosen, relative, str(folder))["SubstrateFile"] == "D:/other/" + STACKUP_NAME, \
        "a stackup chosen since: absolute, as chosen"
    # an absolute path in the file, or a relative one not found there (replaced by a fallback): stays absolute
    assert relative_file_paths({"GdsFile": loaded["GdsFile"]}, loaded, str(folder)) == {}
    assert relative_file_paths({"SubstrateFile": "x/" + STACKUP_NAME}, loaded, str(folder)) == {}


def export_with_relative_paths(monkeypatch, tmp_path):
    """testcase/models/dev/m1/line_em.simcfg naming line.gds and ../../../<stackup>; the working directory is another
    folder."""
    shared, model, elsewhere = shared_stackup_case(tmp_path)
    window, module = open_window(monkeypatch, gssg_gds(model / "line.gds"))
    window.save_all_tabs()
    values = dict(module.saved_values, GdsFile="line.gds", SubstrateFile="../../../" + STACKUP_NAME)
    data = {"application": "setupEM", "data_format": "1.0", "saved_values": values}
    data.update(window.native_config_extra_struct())
    close_window(window)
    path = model / "line_em.simcfg"
    path.write_text(json.dumps(data))
    monkeypatch.chdir(elsewhere)
    return str(path), shared, model


def test_open_and_save_keeps_relative_paths(monkeypatch, app, messages, tmp_path):
    path, shared, model = export_with_relative_paths(monkeypatch, tmp_path)
    window, module = open_window(monkeypatch)
    window.load_configuration_from_file(path)
    assert same(module.saved_values["SubstrateFile"], shared), "the shared stackup, not gds2palace's copy"
    assert same(module.saved_values["GdsFile"], model / "line.gds")
    log = window.create_model_tab.log_area.toPlainText()
    assert "not found" not in log, log
    assert not window.config_has_unsaved_changes()

    window.frequencies_tab.stop_edit.setText("123")
    window.save_script_action.trigger()                 # Ctrl+S
    saved = json.load(open(path))["saved_values"]
    assert saved["fstop"] == 123.0
    assert (saved["GdsFile"], saved["SubstrateFile"]) == ("line.gds", "../../../" + STACKUP_NAME), "as written"
    assert same(module.saved_values["SubstrateFile"], shared), "the tabs keep the absolute path"

    other = tmp_path / "testcase" / "other.simcfg"         # Save Config in another folder
    window.save_user_inputs_to_file(str(other))
    saved = json.load(open(other))["saved_values"]
    assert (saved["GdsFile"], saved["SubstrateFile"]) == ("models/dev/m1/line.gds", STACKUP_NAME)

    script = tmp_path / "testcase" / "models" / "dev" / "m1" / "palace_model" / "line_em.py"
    script.parent.mkdir()
    written = window.write_model_config(str(script))     # Create Model's copy next to the script
    saved = json.load(open(written))["saved_values"]
    assert (saved["GdsFile"], saved["SubstrateFile"]) == ("../line.gds", "../../../../" + STACKUP_NAME)

    window.file_tab.XML_file_edit.setText(STACKUP)         # another stackup chosen: saved as chosen
    assert window.file_tab.save_values()
    window._write_config(path, keep_other_keys=True)
    assert same(json.load(open(path))["saved_values"]["SubstrateFile"], STACKUP)
    close_window(window)


def test_a_script_or_new_model_does_not_inherit_relative_paths(monkeypatch, app, messages, tmp_path):
    path, shared, model = export_with_relative_paths(monkeypatch, tmp_path)
    window, module = open_window(monkeypatch)
    window.load_configuration_from_file(path)
    assert window._relative_file_paths
    window.new_configuration()
    assert window._relative_file_paths == {}
    close_window(window)
