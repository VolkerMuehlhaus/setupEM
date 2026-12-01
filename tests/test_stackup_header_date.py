"""The Stackup Editor's header comments carry the date of the last save, "Last changed: YYYY-MM-DD", as the last line
of the description block. Every stackup reader's read_file_description() returns it with the description, so
setupEM shows it there; the editor's own get_file_description() leaves it out, so the editable text never contains
it. A restamp replaces the date and upgrades a header written before the date existed.

    python -m pytest tests/test_stackup_header_date.py
"""
import datetime
import xml.etree.ElementTree as ET

from gds2palace import stackup_reader
from setupEM import stackup_writer as sw

SEP = "=" * 60
GEN = f"{sw.GENERATOR_COMMENT_PREFIX} setupEM"


def root_with(*comments):
    root = ET.Element("Stackup", {"schemaVersion": "3.2"})
    for text in comments:
        root.append(ET.Comment(f" {text} "))
    ET.SubElement(root, "Materials")
    return root


def comments(root):
    return [(c.text or "").strip() for c in root if c.tag is ET.Comment]


def test_fresh_stamp_has_todays_date_in_the_block():
    root = root_with()
    sw.stamp_header_comments(root, "setupEM")
    today = datetime.date.today().isoformat()
    assert comments(root) == [GEN, SEP, f"Last changed: {today}", SEP]
    assert sw.get_last_changed(root) == today and sw.get_file_description(root) == ""


def test_restamp_replaces_the_date_and_keeps_the_description():
    root = root_with()
    sw.stamp_header_comments(root, "setupEM", "line one\nline two", last_changed="2026-11-01")
    sw.stamp_header_comments(root, "setupEM", sw.get_file_description(root), last_changed="2026-12-01")
    assert comments(root) == [GEN, SEP, "line one", "line two", "Last changed: 2026-12-01", SEP]
    assert sw.get_file_description(root) == "line one\nline two"


def test_a_date_line_in_the_edited_text_is_not_duplicated():
    root = root_with()
    sw.stamp_header_comments(root, "setupEM", "my stackup\nLast changed: 2026-11-01", last_changed="2026-12-01")
    assert comments(root) == [GEN, SEP, "my stackup", "Last changed: 2026-12-01", SEP]


def test_header_without_date_is_upgraded():
    root = root_with(GEN, SEP, "my stackup", SEP, "Requires gds2palace 0.5.0 or newer.")
    assert sw.get_file_description(root) == "my stackup" and sw.get_last_changed(root) == ""
    sw.stamp_header_comments(root, "setupEM", sw.get_file_description(root), last_changed="2026-12-01")
    assert comments(root) == [GEN, SEP, "my stackup", "Last changed: 2026-12-01", SEP,
                              "Requires gds2palace 0.5.0 or newer."]


def test_legacy_single_comment_description_is_upgraded():
    root = root_with(GEN, SEP, f"{sw.DESCRIPTION_COMMENT_PREFIX} old text")
    sw.stamp_header_comments(root, "setupEM", sw.get_file_description(root), last_changed="2026-12-01")
    assert comments(root) == [GEN, SEP, "old text", "Last changed: 2026-12-01", SEP]


def test_setupEM_description_shows_the_date(tmp_path):
    """read_file_description() of gds2palace's stackup reader, which setupEM displays, returns the date too."""
    root = root_with()
    sw.stamp_header_comments(root, "setupEM", "my stackup", last_changed="2026-12-01")
    path = tmp_path / "stackup.xml"
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    assert stackup_reader.read_file_description(str(path)) == "my stackup\nLast changed: 2026-12-01"
