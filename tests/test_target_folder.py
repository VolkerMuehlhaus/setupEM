# A target folder or model name that was just typed on the Create Model tab, with the cursor still in the field, is
# used by Create Model, Ctrl+S and Export. Before, the Input Files tab put the old folder back while all tabs were
# saved, and the model went there without a message.
#
# Run from the repo root:   python -m pytest tests

import os

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from test_port_walls import app, close_window, gssg_gds, messages, open_window  # noqa: F401  (fixtures)
from test_return_applies import open_window as open_any_window


def type_into(edit, text):
    """Types as the user does: the cursor stays in the field."""
    edit.selectAll()
    QTest.keyClicks(edit, text)


@pytest.fixture(params=["setupEM", "setupThermal"])
def window(request, monkeypatch, app, messages, tmp_path):
    window = open_any_window(monkeypatch, request.param)
    window.saved_values.clear()
    window.file_tab.gds_file_edit.setText(gssg_gds(tmp_path / "line.gds"))
    window.saved_values["sim_path"] = str(tmp_path).replace("\\", "/")
    window.saved_values["model_basename"] = "line"
    window.create_model_tab.load_values()
    yield window
    close_window(window)


def test_typed_folder_is_kept_when_all_tabs_are_saved(window, tmp_path):
    new = tmp_path / "new"
    new.mkdir()
    tab = window.create_model_tab
    type_into(tab.targetdir_edit, str(new))
    window.save_all_tabs()
    assert os.path.samefile(window.saved_values["sim_path"], new)
    assert os.path.samefile(tab.targetdir_edit.text(), new)


def test_typed_name_is_kept_when_all_tabs_are_saved(window):
    tab = window.create_model_tab
    type_into(tab.modelname_edit, "line_v2")
    window.save_all_tabs()
    assert window.saved_values["model_basename"] == tab.modelname_edit.text() == "line_v2"


def test_folder_that_does_not_exist_is_not_replaced_by_the_old_one(window, tmp_path):
    tab = window.create_model_tab
    type_into(tab.targetdir_edit, str(tmp_path / "missing"))
    window.save_all_tabs()
    assert window.saved_values["sim_path"] == str(tmp_path / "missing").replace("\\", "/")


def test_empty_folder_is_the_folder_of_the_layout(window, tmp_path):
    tab = window.create_model_tab
    tab.targetdir_edit.selectAll()
    QTest.keyClick(tab.targetdir_edit, Qt.Key_Delete)
    window.save_all_tabs()
    assert os.path.samefile(window.saved_values["sim_path"], tmp_path)


def test_create_model_writes_into_the_typed_folder(monkeypatch, app, messages, tmp_path):
    window, module = open_window(monkeypatch, gssg_gds(tmp_path / "line.gds"))
    try:
        new = tmp_path / "new"
        new.mkdir()
        tab = window.create_model_tab
        tab.load_values()
        window.save_all_tabs()
        name = tab.modelname_edit.text()
        monkeypatch.setattr(tab.process, "start", lambda *args: None)      # no meshing
        type_into(tab.targetdir_edit, str(new))
        module.saved_values["preview_only"] = False
        module.saved_values["no_preview"] = True
        tab.create_model()
        assert (new / f"{name}.py").is_file()
        assert not (tmp_path / f"{name}.py").exists()
    finally:
        close_window(window)


def test_create_model_says_that_the_folder_does_not_exist(monkeypatch, app, messages, tmp_path):
    window, module = open_window(monkeypatch, gssg_gds(tmp_path / "line.gds"))
    try:
        tab = window.create_model_tab
        tab.load_values()
        started = []
        monkeypatch.setattr(tab.process, "start", lambda *args: started.append(args))
        type_into(tab.targetdir_edit, str(tmp_path / "missing"))
        tab.create_model()
        assert not started and not list(tmp_path.glob("*.py"))
        assert any("does not exist" in str(m) for m in messages), messages
    finally:
        close_window(window)
