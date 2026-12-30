########################################################################
#
# Copyright 2025-2026 Volker Muehlhaus and IHP PDK Authors
#
# Licensed under the GNU General Public License, Version 3.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    https://www.gnu.org/licenses/gpl-3.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
########################################################################

"""
setup_common.py

Shared building blocks for the setupEM (Palace/Elmer EM) and setupThermal
(Elmer thermal) PySide6 GUI applications. This module holds only the pieces
that are genuinely identical (or parameterizably identical) between the two
apps: style constants, small helpers, the file-input tab, the Python code
editor/highlighter, the stackup cross-section preview widget, the shared
"Create Model" tab base class, and the shared "MainWindow" base class.

Anything that differs in real behavior between the two apps (ports vs.
thermal objects data model, frequency sweep settings, Palace/Elmer specific
mesh fields, the Python model code generator bodies) is intentionally left
in setupEM.py / setupThermal.py, not here.
"""

import sys, os, json, pathlib, ast, webbrowser, io, contextlib, subprocess, shutil, glob, re, copy, tempfile, time
import importlib.metadata
import xml.etree.ElementTree as ET
import numpy as np
import shiboken6
from scipy.interpolate import interp1d
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QGridLayout,
    QLabel, QLineEdit, QComboBox,
    QPushButton, QFileDialog, QMessageBox, QGroupBox,
    QCheckBox, QPlainTextEdit, QDialog, QSizePolicy, QFrame, QRadioButton, QDialogButtonBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QGraphicsView, QGraphicsScene, QGraphicsItem, QGraphicsRectItem, QToolTip, QToolBar,
    )
from PySide6.QtGui import (
    QAction, QColor, QTextCharFormat, QFont, QFontMetrics, QSyntaxHighlighter,
    QPainter, QPen, QBrush, QPolygonF, QTextDocument, QShortcut, QKeySequence,
    QPixmap, QIcon,
    )
from PySide6.QtCore import Qt, QRegularExpression, QProcess, QRect, QRectF, QPointF, QTimer, QSettings, Signal

# we expect gds2palace in the same directory as this code, or installed as module
import gds2palace
from gds2palace import *

if __package__ in (None, ""):
    import gds_hierarchy_scan
    from script_model import (eval_simple_python_expression, ScriptModel, patch_script, LEGACY_SETTINGS,
                              OPENEMS_RUN_CALLS)
    from script_probe import probe_script
    from config_update import (model_scripts, newer_configs, same_path, linked_scripts, model_settings_snapshot,
                               settings_differences, is_absolute_path, FILE_KEYS, relative_file_paths,
                               portable_file_paths, own_stackup_path, STACKUP_DIR, PREVIOUS_STACKUP_DIR,
                               LAYOUT_KEYS, join_path, file_differences, layout_differences, port_wall_note)
    from cli_common import unsupported
    from script_writer import (FILL_FACTOR_CORRECTION_SOLVERS, PALACE_LINEAR_SOLVER_SETTINGS, NO_GUI_EXPORT_LINE,
                               READ_DEFAULTS)
else:
    from . import gds_hierarchy_scan
    from .script_model import (eval_simple_python_expression, ScriptModel, patch_script, LEGACY_SETTINGS,
                               OPENEMS_RUN_CALLS)
    from .script_probe import probe_script
    from .config_update import (model_scripts, newer_configs, same_path, linked_scripts, model_settings_snapshot,
                                settings_differences, is_absolute_path, FILE_KEYS, relative_file_paths,
                                portable_file_paths, own_stackup_path, STACKUP_DIR, PREVIOUS_STACKUP_DIR,
                                LAYOUT_KEYS, join_path, file_differences, layout_differences, port_wall_note)
    from .cli_common import unsupported
    from .script_writer import (FILL_FACTOR_CORRECTION_SOLVERS, PALACE_LINEAR_SOLVER_SETTINGS, NO_GUI_EXPORT_LINE,
                                READ_DEFAULTS)

# via array merge distance (um) of a new model and of a settings file without one, as text for the edit fields
MERGE_POLYGON_SIZE_DEFAULT = str(READ_DEFAULTS["merge_polygon_size"])

# ------------------------------------------------------------------
# gds2palace feature-compatibility detection: an older gds2palace (e.g. a stale
# bundled copy, or an outdated pip install) may be missing modules/functions this
# app relies on for the stackup editor and the file-description display. Detect
# by capability (not __version__ string matching, which is easy to drift out of
# sync) so the app degrades exactly as far as it needs to and no further, rather
# than crashing the moment a missing symbol is touched.
#
# The stackup writer (edit/save/validate) itself lives in setupEM now, not
# gds2palace - it has no installed-version dependency, so there is nothing left
# to detect for it here. Only parse_substrate()/read_file_description() (genuine
# gds2palace-reader capabilities) still need a version guard.
# ------------------------------------------------------------------
GDS2PALACE_HAS_PARSE_SUBSTRATE = hasattr(stackup_reader, "parse_substrate")
GDS2PALACE_HAS_FILE_DESCRIPTION = hasattr(stackup_reader, "read_file_description")
GDS2PALACE_HAS_VARIABLES_LIST = hasattr(stackup_reader, "variables_list") and hasattr(stackup_reader, "variable")

# Tools > Edit Stackup XML... needs parse_substrate() (used for its live preview
# refresh); the Input Files tab's description display only needs the reader-side lookup.
GDS2PALACE_SUPPORTS_STACKUP_EDITOR = GDS2PALACE_HAS_PARSE_SUBSTRATE
GDS2PALACE_SUPPORTS_FILE_DESCRIPTION = GDS2PALACE_HAS_FILE_DESCRIPTION
GDS2PALACE_OUTDATED = not (GDS2PALACE_SUPPORTS_STACKUP_EDITOR and GDS2PALACE_SUPPORTS_FILE_DESCRIPTION)
# FILL_FACTOR_CORRECTION_SOLVERS and PALACE_LINEAR_SOLVER_SETTINGS (what the installed gds2palace applies) are
# defined in script_writer.py, which writes the model script without Qt, and imported above.
# Values of settings['conductor_model'] the installed gds2palace understands - empty for an
# older gds2palace, which only knows settings['filled_metals'] (True = 'solve_inside',
# False = 'surface') and would silently ignore conductor_model, so the Mesh tab then offers
# only those two choices and writes filled_metals instead.
GDS2PALACE_CONDUCTOR_MODELS = tuple(getattr(simulation_setup, "CONDUCTOR_MODELS", ()))


# QSettings scope for the File menu's "Load Recent Config"/"Recent Models" lists -
# per-app (organization + self.APP_NAME, i.e. "setupEM" or "setupThermal"), mirroring
# stackupEditor.py's own "Open Recent" mechanism (same org name, separate app/key there).
RECENT_FILES_ORG = "muehlhaus.com"
RECENT_SETTINGS_KEY = "recentSettingsFiles"
RECENT_MODEL_KEY = "recentModelFiles"
RECENT_EDIT_KEY = "recentEditedScripts"
MAX_RECENT_FILES = 10

# Preferences (File > Preferences...): per-user, per-app defaults for fields
# that used to be plain hardcoded literals (e.g. FrequenciesTab's fstart/fstop
# QLineEdit("0")/("50")). Deliberately a separate store from the *.simcfg /
# *.tsimcfg project files - this is about what a brand-new/blank
# field starts out showing, not a full saved project snapshot. Reuses the
# same QSettings org/app scope as the recent-files lists above, just under
# its own sub-group so the keys never collide.
PREFERENCES_GROUP = "preferences"


def get_preference(app_name, key, default):
    """Read a user preference, falling back to `default` (the app's own
    built-in default, e.g. "50" for fstop) if never explicitly set. `default`
    is returned as-is (same type) when unset; QSettings otherwise round-trips
    whatever type was last stored via set_preference().
    """
    settings = QSettings(RECENT_FILES_ORG, app_name)
    settings.beginGroup(PREFERENCES_GROUP)
    try:
        return settings.value(key, default)
    finally:
        settings.endGroup()


def get_preference_bool(app_name, key, default):
    """Bool-safe variant of get_preference() - some QSettings backends (e.g.
    the Windows registry) round-trip a stored bool back as the string "true"/
    "false" instead of a real bool, the same well-known quirk noted for the
    recent-files lists above.
    """
    value = get_preference(app_name, key, default)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    return bool(value)


def set_preference(app_name, key, value):
    settings = QSettings(RECENT_FILES_ORG, app_name)
    settings.beginGroup(PREFERENCES_GROUP)
    try:
        settings.setValue(key, value)
    finally:
        settings.endGroup()


def clear_preferences(app_name):
    """Delete every stored preference for app_name (the "Reset all to
    default" button in PreferencesDialog) - after this, every get_preference()/
    get_preference_bool() call for this app falls back to its own built-in
    default again, same as a user who has never opened Preferences at all.
    """
    settings = QSettings(RECENT_FILES_ORG, app_name)
    settings.beginGroup(PREFERENCES_GROUP)
    try:
        settings.remove("")
    finally:
        settings.endGroup()


# ---------- temperature unit of the GUI ----------
# File > Preferences: temperatures are shown and typed in degC (default) or K. Only the windows use it: settings files
# (*.tsimcfg), model scripts and result files stay in kelvin, so they mean the same with either preference.
TEMPERATURE_UNIT_PREFERENCE = "temperature_unit"
TEMPERATURE_UNITS = (("C", "\u00b0C"), ("K", "K"))     # (preference value, label)
KELVIN_OFFSET = 273.15


def temperature_unit_of(app_name):
    """"C" or "K": the temperature unit the user chose for app_name's windows (default "C")."""
    unit = str(get_preference(app_name, TEMPERATURE_UNIT_PREFERENCE, "C")).strip().upper()
    return unit if unit in ("C", "K") else "C"


def temperature_unit_label(unit):
    return dict(TEMPERATURE_UNITS).get(unit, "K")


def kelvin_to_unit(value_k, unit):
    return float(value_k) - KELVIN_OFFSET if unit == "C" else float(value_k)


def unit_to_kelvin(value, unit):
    """A temperature in unit as kelvin, rounded to nm-K so 26.85 degC gives 300, not 300.00000000000006."""
    return round(float(value) + KELVIN_OFFSET, 9) if unit == "C" else float(value)


def format_temperature(value_k, unit):
    """A temperature in kelvin as text in unit, without float noise: 298.15 K -> "25" in degC."""
    return f"{round(kelvin_to_unit(value_k, unit), 6):.10g}"


def convert_temperature_text(text, from_unit, to_unit):
    """A typed temperature from one unit to the other; text that is not a number stays as it is."""
    if from_unit == to_unit:
        return text
    try:
        return format_temperature(unit_to_kelvin(text, from_unit), to_unit)
    except (TypeError, ValueError):
        return text


def find_paraview_exe():
    """Locate a ParaView executable: PATH first, then (Windows only) the usual
    install locations under Program Files, newest version first. Returns None
    if not found. Read-only lookup - does not launch anything - so this is safe
    to call just to check availability (e.g. for the "3D viewer" preference's
    ParaView-not-installed fallback), not just from _open_in_paraview().
    """
    paraview_exe = shutil.which("paraview")
    if paraview_exe is None and os.name == "nt":
        candidates = (
            glob.glob(r"C:\Program Files\ParaView*\bin\paraview.exe")
            + glob.glob(r"C:\Program Files (x86)\ParaView*\bin\paraview.exe")
        )
        if candidates:
            paraview_exe = max(candidates, key=os.path.getmtime)
    return paraview_exe


def _read_substrate_variables(filename):
    """Parse a stackup XML file's <Variables> block (if any) into a resolved
       stackup_reader.variables_list, independent of the full read_substrate()/
       parse_substrate() pipeline (materials/dielectrics/layers) - mirrors
       stackupEditor.py's own _build_variables_list() helper. Returns None if the
       file declares no Variables at all, or if parsing/resolving fails (e.g.
       invalid XML, a circular "="-expression) - callers treat both the same way:
       hide the override grid rather than raising into the caller.
    """
    if not GDS2PALACE_HAS_VARIABLES_LIST:
        return None
    try:
        root = ET.parse(filename).getroot()
        elements = list(root.iter("Variable"))
        if not elements:
            return None
        variables = stackup_reader.variables_list()
        for element in elements:
            variables.append(stackup_reader.variable(element))
        variables.resolve_all()
        return variables
    except (Exception, SystemExit):
        return None


def _layer_text(layernum):
    """A stackup layer's GDS layer for display: "126", or "68/20" for a layer with a Datatype (gds2palace 0.13.0)."""
    return stackup_reader.layer_text(layernum) if hasattr(stackup_reader, "layer_text") else str(layernum)


def stackup_gds_layer_numbers(metals_list):
    """GDS layer numbers used by the stackup layers (without the datatype of a layer with a Datatype)."""
    if not metals_list:
        return set()
    if hasattr(stackup_reader, "split_layer_id"):
        return {stackup_reader.split_layer_id(n)[0] for n in metals_list.getlayernumbers()}
    return set(metals_list.getlayernumbers())


class _OverrideChoiceCombo(QComboBox):
    """Choice of an override value from a Variable's List; ignores the mouse wheel, so scrolling the table
       doesn't change it (as stackupEditor's NoScrollComboBox)."""

    def wheelEvent(self, event):
        event.ignore()


def _format_resolved_variable_value(value):
    """Format a resolved Variable value (float or str) as plain text - a whole-number
       float (e.g. 200.0) is shown without a trailing ".0", matching how such values are
       normally hand-typed in the stackup XML. Mirrors stackupEditor.py's identically
       named helper.
    """
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


# ------------------------------------------------------------------
# Shared style constants
# ------------------------------------------------------------------

EDIT_STYLE_OPTIONAL = """
            QLineEdit {
                background-color: white;
                color: black;
                border: 1px solid gray;
                border-radius: 4px;
                padding: 4px;
            }
        """

EDIT_STYLE_REQUIRED = """
            QLineEdit {
                background-color: lightyellow;
                color: black;
                border: 1px solid gray;
                border-radius: 4px;
                padding: 4px;
            }
        """

COMBO_STYLE_REQUIRED = """
    QComboBox {
        background-color: lightyellow;
        color: black;
        border: 1px solid gray;
        border-radius: 4px;
        padding: 4px;
        combobox-popup: 0;
    }
"""

COMBO_STYLE_OPTIONAL = """
    QComboBox {
        background-color: white;
        color: black;
        border: 1px solid gray;
        border-radius: 4px;
        padding: 4px;
        combobox-popup: 0;
    }
"""

# Width shared by every narrow/secondary action button (targetdir_btn's "Browse ...",
# CreateModelTab's Terminate/Model Fit) so their column lines up consistently across
# the Output Files and Actions group boxes, instead of each guessing its own width.
SECONDARY_BUTTON_WIDTH = 150


# ------------------------------------------------------------------
# Small shared helpers
# ------------------------------------------------------------------

def get_saved_value(saved_values, key, default):
    # saved_values is passed in explicitly (instead of closing over a module
    # global), so this same helper works for both apps' own saved_values dict
    data = saved_values.get('saved_values', None)
    if data is not None:
        if key in data.keys():
            return data[key]
    else:
        if key in saved_values.keys():
            return saved_values[key]
        else:
            return default


# The Cellname dropdown shows this in place of a blank entry for "use the GDS
# file's default/top cell" - internally that's still just "" everywhere else
# (saved_values["cellname"], gds_reader.read_gds()'s cellname= argument, the
# generated Python model's settings['cellname']), only the combo box display
# uses this label. Translate at the two boundaries with cellname_for_display()/
# cellname_from_display() rather than special-casing "" throughout. Once the GDS
# file is read, the entry names the cell that "" means: "(default: <cell>)", the
# design cell gds2palace's read_gds() takes (select_design_cell: the largest
# top-level cell, never KLayout's $$$CONTEXT_INFO$$$).
CELLNAME_DEFAULT_LABEL = "(default)"


def cellname_for_display(cellname):
    return cellname if cellname else CELLNAME_DEFAULT_LABEL


def cellname_default_label(design_cell_name):
    return f"{CELLNAME_DEFAULT_LABEL[:-1]}: {design_cell_name})" if design_cell_name else CELLNAME_DEFAULT_LABEL


def cellname_from_display(text):
    return "" if text == CELLNAME_DEFAULT_LABEL or text.startswith(CELLNAME_DEFAULT_LABEL[:-1] + ": ") else text


def is_setupem_generated(path):
    """True for a script setupEM / setupThermal wrote itself (create_model_text()
    puts that in its first line) - overwriting it with a new generated one loses
    nothing, so no backup is needed."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            first = f.readline()
    except OSError:
        return False
    return "created using setupEM" in first or "created using setupThermal" in first


def protected_script_message(path):
    """Create Model refused to write a generated script over an opened one."""
    return (f"This would overwrite the opened model script\n\n{path}\n\nwith a generated one, so "
            "this write was blocked.\n\nTo change that script itself, open it with File > Edit "
            "*.py model in place. For a new model, choose a different model name or "
            "output directory on the Create Model(s) tab.")


def shorten_path_for_display(path, head_len=14):
    # A full network path can run to 100+ characters, unreadable crammed into a
    # dialog box next to a second equally long path. Keep just enough of the head
    # to hint at the drive/share, plus the filename - drop the unreadable middle.
    path = path.replace('\\', '/')
    filename = path.rsplit('/', 1)[-1]
    if len(path) <= head_len + len(filename) + 5:
        return path  # already short enough, don't bother truncating
    return f"{path[:head_len]}.../{filename}"


def resolve_missing_file_paths(saved_values, reference_dir, keys=("GdsFile", "SubstrateFile")):
    """After loading a model (.py) or settings (.simcfg/.tsimcfg) file, GdsFile/
    SubstrateFile paths stored for one OS/network-drive mapping often don't exist
    verbatim on another (e.g. a Windows drive letter vs. a Linux mount point for
    the same network share) - saved_values still holds the old, unreachable path.

    For each key whose stored path doesn't resolve, look for a same-named file in
    reference_dir (the folder the just-loaded file itself came from) and, if found,
    switch saved_values to point at that instead. Returns a list of human-readable
    messages describing each substitution made, for the caller to show the user -
    silently swapping in a different file (even same-named) without saying so could
    be confusing if it's actually a stale/different copy.

    A stackup from setupEM's own data folder (the stackups it comes with) is looked up there first, also among
    those of earlier versions (data/previous), see own_stackup_path().

    A stackup not found there is looked up among the stackups that ship with gds2palace (the same name): a
    script written on Windows names D:/.../XML_stackup/latest/IHP/<name>, the same file is elsewhere on Linux.

    A relative path (also ../../stackup.xml) is relative to reference_dir, never to setupEM's working directory;
    found there, it becomes that absolute path without a message (it is the file the settings file names).
    """
    messages = []
    for key in keys:
        old_path = saved_values.get(key)
        if not old_path:
            continue
        if not is_absolute_path(old_path):
            here = os.path.normpath(os.path.join(reference_dir, str(old_path).replace('\\', '/')))
            if os.path.isfile(here):
                saved_values[key] = here.replace('\\', '/')
                continue
        elif os.path.isfile(old_path):
            continue
        name = os.path.basename(str(old_path).replace('\\', '/'))
        candidate = own_stackup_path(old_path) if key == "SubstrateFile" else None
        if not candidate:
            candidate = os.path.join(reference_dir, name)
            if not os.path.isfile(candidate) and key == "SubstrateFile":
                candidate = _bundled_stackup_path(name)
        if candidate and os.path.isfile(candidate):
            saved_values[key] = candidate.replace('\\', '/')
            if same_path(os.path.dirname(candidate), PREVIOUS_STACKUP_DIR):
                messages.append(f"Stackup {name} is from an earlier setupEM version: using setupEM's copy in "
                                "data/previous, the model stays the same")
                continue
            messages.append(
                f"{key}: {shorten_path_for_display(old_path)} not found, "
                f"using {shorten_path_for_display(candidate)} instead"
            )
    return messages


def _bundled_stackup_path(name):
    """Path of the stackup of that name that ships with gds2palace (0.9.1 and later), else None."""
    try:
        path = gds2palace.utilities.get_stackup_path(name)
    except Exception:       # noqa: BLE001 - older gds2palace, or no stackup of that name
        return None
    return str(path) if path and os.path.isfile(str(path)) else None


def collect_module_level_constants(file_path):
    # Build a symbol table of simple module-level constants (e.g. "Z0 = 50" or
    # "ftarget = 30e9"), so that references to them elsewhere in the same script (e.g.
    # simulation_port(port_Z0=2*Z0) or settings['fstart'] = ftarget) can be resolved
    # instead of skipped/mis-parsed. Only true top-level (module-body) "NAME = <expr>"
    # assignments count - anything inside a function/loop/if/class body is deliberately
    # excluded (iterating only tree.body, not ast.walk(tree), does this for free, since
    # those bodies are children of that node rather than of Module.body directly). This
    # matters because a name reassigned inside a loop (common in this codebase's own
    # inductor-synthesis-style scripts) must never be treated as one fixed constant.
    known_constants = {}
    try:
        source = pathlib.Path(file_path).read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(source)
    except (SyntaxError, OSError, UnicodeDecodeError):
        return known_constants

    for stmt in tree.body:
        if not isinstance(stmt, ast.Assign):
            continue
        if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
            continue  # skip tuple/multi-target/attribute assignments - out of scope
        name = stmt.targets[0].id
        try:
            # evaluated against the symbol table built so far, so later constants can
            # reference earlier ones in source order (e.g. "B = 2*A" after "A = 1")
            known_constants[name] = eval_simple_python_expression(stmt.value, known_constants)
        except (ValueError, TypeError, ZeroDivisionError, SyntaxError):
            # not resolvable with what we know so far - silently skip; a later
            # reference to this name will just fail to resolve on its own
            continue

    return known_constants


def is_openems_model_script(file_path):
    # Detect whether an imported .py model script is an openEMS model rather than a
    # gds2palace/Palace/Elmer one. setupEM/setupThermal can only ever GENERATE
    # Palace/Elmer model scripts via "Create Model" - there is no way to write an
    # openEMS model back out, and can't edit one in place (see _in_place_problem());
    # its settings can only be used for a new model, written next to it as
    # <script>_new.py while the openEMS script itself is protected from being
    # overwritten (protected_source_model_path).
    #
    # openEMS models import the openEMS/CSXCAD Python bindings directly
    # ("from openEMS import openEMS", "import CSXCAD") - markers that never appear in
    # a gds2palace-based script (which does "from gds2palace import *" instead), so
    # this is a reliable, low-false-positive textual check, in the same spirit as the
    # existing Elmer-vs-Palace source-text detection in apply_python_import_data().
    # So are calls of the gds2openEMS functions that set up and run a simulation, which
    # work without such an import: Import must not run that script (see probe_script()),
    # the openEMS simulation would start.
    try:
        text = pathlib.Path(file_path).read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeDecodeError):
        return False
    return bool(re.search(r'^\s*(?:from|import)\s+(?:openEMS|CSXCAD)\b', text, re.MULTILINE)
                or re.search(r'^[^#\n]*\b(?:' + '|'.join(OPENEMS_RUN_CALLS) + r')\s*\(', text, re.MULTILINE))


# Which kind of model each app handles - MainWindow.MODEL_KIND, and the kind
# detect_model_script_kind() reports for a script.
MODEL_KIND_EM = "EM"
MODEL_KIND_THERMAL = "thermal"
MODEL_KIND_DESCRIPTIONS = {
    MODEL_KIND_EM: "an EM (Palace/Elmer) simulation",
    MODEL_KIND_THERMAL: "a thermal (Elmer) simulation",
}
MODEL_KIND_APPS = {MODEL_KIND_EM: "setupEM", MODEL_KIND_THERMAL: "setupThermal"}


def detect_model_script_kind(file_path):
    """MODEL_KIND_THERMAL / MODEL_KIND_EM for a gds2palace model script, or None
    if it can't be told (neither or both kinds of markers, unreadable file).
    Markers are the calls the scripts that setupEM/setupThermal generate make:
    create_elmer_thermal() and heatsource()/constanttemp() objects for thermal,
    create_palace()/create_elmer() and simulation_port() for EM. Same textual
    approach as is_openems_model_script() and setupEM's Elmer-vs-Palace check."""
    try:
        text = pathlib.Path(file_path).read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeDecodeError):
        return None
    thermal = re.search(r'create_elmer_thermal\s*\(|\.(?:heatsource|constanttemp)\s*\(', text)
    em = re.search(r'create_(?:palace|elmer)\s*\(|\.simulation_port\s*\(', text)
    if thermal and not em:
        return MODEL_KIND_THERMAL
    if em and not thermal:
        return MODEL_KIND_EM
    return None


def resolve_value_text(value_text, known_constants):
    # Parse a raw right-hand-side text (as captured by parse_assignments() below, e.g.
    # "50", "ftarget", "2*Z0", "[ftarget]") as a Python expression and evaluate it
    # against known_constants via eval_simple_python_expression(). Raises the same way
    # ast.literal_eval()/float()/int() already did on unparseable input - callers that
    # relied on that failure mode (to fall back or skip) keep working unchanged.
    node = ast.parse(value_text, mode='eval').body
    return eval_simple_python_expression(node, known_constants)


def normalize_purpose_list(value, default=(0,)):
    # Normalize a GDSII purpose (datatype) value to the flat list of ints that
    # gds_reader.read_gds() expects as purposelist ("purpose in purposelist").
    # Accepts an int, comma-separated text ("0, 35, 4", also "[0]" or "(0, 35)"),
    # or a list/tuple. Nested lists/tuples are flattened, so values stored by
    # older versions as [(0, 35, 4)] (or [[0, 35, 4]] after a JSON round trip)
    # load back correctly instead of matching no datatype at all. Empty or
    # unparseable input returns the default.
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return list(default)
        try:
            value = ast.literal_eval('[' + text + ']')
        except (SyntaxError, ValueError):
            return list(default)

    result = []
    pending = [value]
    while pending:
        item = pending.pop(0)
        if isinstance(item, (list, tuple)):
            pending[0:0] = list(item)
        elif isinstance(item, bool):
            return list(default)
        elif isinstance(item, int):
            result.append(item)
        elif isinstance(item, float) and item.is_integer():
            result.append(int(item))
        else:
            return list(default)
    return result if result else list(default)


def parse_assignments(file_path):
    # parse lines from a Python model code for variable assigments
    parameters = {}

    for line in pathlib.Path(file_path).read_text(encoding="utf-8", errors="replace").splitlines():
        # Remove comments (anything after # or //)
        line = line.split('#', 1)[0].split('//', 1)[0].strip()

        # Skip blank lines
        if not line:
            continue

        # Split only if '=' exists
        if '=' in line:
            param, value = map(str.strip, line.split('=', 1))
            param = param.replace('settings', '')
            param = param.strip("[]'").strip('"')
            value = value.strip("'").strip('"')
            if not "settings" in value:  # make sure we don't read the USE of a parameter
                parameters[param] = value

    return parameters


def next_available_source_layer(gds_layers_present, excluded_layers, start=201):
    """Smallest layer number >= start that actually has geometry in the GDS
    (per gds_layers_present) and isn't already spoken for (per
    excluded_layers - callers pass in both already-used port/thermal-object
    layers and real stackup metal/via layer numbers, so this never suggests
    a layer that means something else). Returns None if no such layer
    exists, so callers can fall back to their own default.
    """
    candidates = sorted(l for l in gds_layers_present if l >= start and l not in excluded_layers)
    return candidates[0] if candidates else None


TABLE_MIN_ROWS = 32     # rows of an empty Ports / Thermal table
TABLE_SPARE_ROWS = 8    # empty rows kept below the last used one, for new entries


def ensure_table_rows(table, used):
    """Grow table so that rows 0..used-1 exist plus TABLE_SPARE_ROWS empty
    ones below them (never shrinks). setItem() beyond the last row is
    silently ignored by Qt, so loaders call this before filling: a config
    with more than 32 ports / thermal objects would otherwise load
    incomplete and lose the rest on the next save."""
    rows = max(TABLE_MIN_ROWS, used + TABLE_SPARE_ROWS)
    if rows > table.rowCount():
        table.setRowCount(rows)


def update_missing_layer_column(table, source_col, comment_col, gds_layers_present, labels=None):
    """Set comment_col to "(missing in layout)" for every row whose
    source_col holds a layer number not in gds_layers_present, and clear it
    otherwise. labels: {layer number: text} shown in front of that (setupThermal:
    the device of a heat source, from a thermal export's map). Purely a computed display hint, not real row data - existing
    save/export logic in both apps' Ports/Thermal tabs only ever reads
    source_col and the columns before it, so writing into this trailing
    (already otherwise-unused) column doesn't affect anything else.
    """
    for row in range(table.rowCount()):
        item = table.item(row, source_col)
        comment = ""
        if item is not None and item.text():
            try:
                layernum = int(item.text())
            except ValueError:
                pass
            else:
                if layernum not in gds_layers_present:
                    comment = "(missing in layout)"
                if labels and layernum in labels:
                    comment = (labels[layernum] + " " + comment).strip()
        existing = table.item(row, comment_col)
        if existing is None or existing.text() != comment:
            table.setItem(row, comment_col, QTableWidgetItem(comment))


def _derived_layer_range_is_safe(metals_list, layer_min, layer_max):
    """True only if MainWindowBase.get_gds_layers_in_range()'s fast,
    non-flattening hierarchy scan cannot possibly miss a layer that "exists"
    solely via boolean derivation from other real layers - i.e. no stackup
    DerivedLayer's output layer number falls inside [layer_min, layer_max].
    A derived layer's polygons are computed by gds_reader.resolve_derived_layers()
    from other real layers and never exist as literal geometry in the raw
    GDS, so a hierarchy walk that only looks at actual polygons would wrongly
    report one "absent" if it lands in the queried range.

    Deliberately conservative: any failure to introspect derived_layers
    safely returns False (use the slow/exact read_gds()-based path), never
    the reverse. In the common case - no <DerivedLayers> section in the
    stackup XML at all - metals_list.derived_layers is None and this returns
    True immediately.
    """
    derived_layers = getattr(metals_list, "derived_layers", None)
    if derived_layers is None:
        return True
    try:
        layernums = derived_layers.getlayernumbers()
    except Exception:
        return False
    return not any(layer_min <= n <= layer_max for n in layernums)


# ----------------------------------------

class FileDropLineEdit(QLineEdit):
    def __init__(self, allowed_extensions=None, on_file_dropped=None):
        super().__init__()
        self.setAcceptDrops(True)

        # Example: [".png", ".txt"]
        self.allowed_extensions = allowed_extensions or []

        # Function to execute after a successful drop
        # Signature: callback(path: str)
        self.on_file_dropped = on_file_dropped

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self._contains_valid_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls() and self._contains_valid_files(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            files = [url.toLocalFile() for url in event.mimeData().urls()]
            valid_files = [f for f in files if self._is_valid(f)]

            if valid_files:
                file_path = valid_files[0]
                self.setText(file_path)
                event.acceptProposedAction()

                # 🚀 Call the user function if set
                if self.on_file_dropped:
                    self.on_file_dropped(file_path)

            else:
                self.setText("Invalid file type")
                event.ignore()

    def _contains_valid_files(self, event):
        for url in event.mimeData().urls():
            if self._is_valid(url.toLocalFile()):
                return True
        return False

    def _is_valid(self, path):
        if not self.allowed_extensions:
            return True
        ext = os.path.splitext(path)[1].lower()
        return ext in self.allowed_extensions


# ---------- FILE INPUT TAB ----------
class FileInputTab(QWidget):
    # File definitions go here
    def __init__(self, MainWindow):
        super().__init__()

        self.MainWindow = MainWindow  # parent = MainWindow

        self.main_layout = QVBoxLayout()
        self.main_layout.setAlignment(Qt.AlignTop)

        # ---------- GDSII FILE GROUP ----------
        left_label_width = 220

        self.gds_group = QGroupBox("GDSII Layout File")
        self.gds_layout = QVBoxLayout()

        self.gds_file_layout = QHBoxLayout()
        self.gds_file_edit = FileDropLineEdit([".gds", ".GDS"], self.set_gds_file)
        self.gds_file_edit.setText("Please choose a file ===>")
        self.gds_file_edit.setStyleSheet(EDIT_STYLE_REQUIRED)

        self.browse_gds_btn = QPushButton("Browse ...")
        self.browse_gds_btn.setFixedWidth(150)  # narrower
        self.browse_gds_btn.clicked.connect(self.browse_gds_file)

        self.gds_file_layout.addWidget(self.gds_file_edit)
        self.gds_file_layout.addWidget(self.browse_gds_btn)

        self.gds_layout.addLayout(self.gds_file_layout)

        self.cellname_layout = QHBoxLayout()
        label = QLabel("Cellname")
        label.setFixedWidth(left_label_width)
        self.cellname_layout.addWidget(label)
        self.cellname_box = QComboBox()
        self.cellname_box.setStyleSheet(COMBO_STYLE_OPTIONAL)
        self.cellname_box.addItems([CELLNAME_DEFAULT_LABEL])
        # stretch to fill the row like gds_file_edit above, so its right edge lines
        # up with gds_file_edit's - and show_layout_btn below matches browse_gds_btn
        self.cellname_layout.addWidget(self.cellname_box, 1)
        self.show_layout_btn = QPushButton("Show layout")
        self.show_layout_btn.setFixedWidth(150)  # matches browse_gds_btn above
        self.show_layout_btn.clicked.connect(self.MainWindow.open_layout_preview)
        self.cellname_layout.addWidget(self.show_layout_btn)
        self.gds_layout.addLayout(self.cellname_layout)

        self.purpose_layout = QHBoxLayout()
        self.purpose_label1 = QLabel("Read this datatype (purpose):  ")
        self.purpose_label1.setFixedWidth(left_label_width)
        self.purpose_edit = QLineEdit("0")
        self.purpose_edit.setStyleSheet(EDIT_STYLE_OPTIONAL)
        self.purpose_edit.setFixedWidth(70)
        self.purpose_label2 = QLabel(" (comma-separated, default 0)")
        self.purpose_layout.addWidget(self.purpose_label1)
        self.purpose_layout.addWidget(self.purpose_edit)
        self.purpose_layout.addWidget(self.purpose_label2)
        self.purpose_layout.addStretch()
        self.gds_layout.addLayout(self.purpose_layout)

        self.viamerge_layout = QHBoxLayout()
        self.viamerge_label1 = QLabel("Merge via arrays with spacing ")
        self.viamerge_label1.setFixedWidth(left_label_width)
        self.viamerge_edit = QLineEdit(MERGE_POLYGON_SIZE_DEFAULT)
        self.viamerge_edit.setStyleSheet(EDIT_STYLE_OPTIONAL)
        self.viamerge_edit.setFixedWidth(70)
        self.viamerge_label2 = QLabel(" µm, 0 = off")
        self.viamerge_layout.addWidget(self.viamerge_label1)
        self.viamerge_layout.addWidget(self.viamerge_edit)
        self.viamerge_layout.addWidget(self.viamerge_label2)
        self.viamerge_layout.addStretch()
        self.gds_layout.addLayout(self.viamerge_layout)

        # settings['fill_factor_correction'], shown only for solvers where the installed
        # gds2palace supports it, see show_fill_factor_correction()
        # Created with this tab as parent: show_fill_factor_correction() below calls setVisible() before the
        # layout is installed, and a parentless widget made visible becomes a top-level window for a moment.
        # On Wayland each such window requests an activation token that is never used, and GNOME shows a
        # spinning cursor until it times out (about 10 s after setupEM starts).
        self.fill_factor_layout = QHBoxLayout()
        self.fill_factor_label1 = QLabel("Correction for via array cross section is ", self)
        # minimum instead of fixed width: lines up with the rows above, but grows rather
        # than truncating if the text is wider at a larger font or DPI setting
        self.fill_factor_label1.setMinimumWidth(left_label_width)
        self.fill_factor_box = QComboBox(self)
        self.fill_factor_box.setStyleSheet(COMBO_STYLE_OPTIONAL)
        self.fill_factor_box.addItems(["enabled", "disabled"])
        self.fill_factor_box.setCurrentText("enabled" if READ_DEFAULTS["fill_factor_correction"] else "disabled")
        self.fill_factor_box.setToolTip(
            "Merging fills the gaps between vias with via material, so a merged via\n"
            "array conducts better than the real one. Enabled: scale it down by its\n"
            "fill factor, so it conducts like the original array (also heat in thermal\n"
            "models). Only with via array merging.")
        self.fill_factor_label2 = QLabel(" (conductivity × via fill factor)", self)
        self.fill_factor_layout.addWidget(self.fill_factor_label1)
        self.fill_factor_layout.addWidget(self.fill_factor_box)
        self.fill_factor_layout.addWidget(self.fill_factor_label2)
        self.fill_factor_layout.addStretch()
        self.gds_layout.addLayout(self.fill_factor_layout)
        self.show_fill_factor_correction()

        self.preprocess_layout = QHBoxLayout()
        self.preprocess_gds_checkbox = QCheckBox()
        self.preprocess_gds_checkbox.setFixedWidth(20)
        self.preprocess_gds_label = QLabel("Preprocess GDSII file (required for polygons with holes/cutouts)")
        # only relevant as a manual workaround for an outdated gds2palace; a
        # current gds2palace handles this natively, so hide it in that case
        self.preprocess_gds_checkbox.setVisible(GDS2PALACE_OUTDATED)
        self.preprocess_gds_label.setVisible(GDS2PALACE_OUTDATED)
        self.preprocess_layout.addWidget(self.preprocess_gds_checkbox)
        self.preprocess_layout.addWidget(self.preprocess_gds_label)
        self.gds_layout.addLayout(self.preprocess_layout)

        self.gds_group.setLayout(self.gds_layout)

        # ---------- XML FILE GROUP ----------

        self.XML_group = QGroupBox("XML Stackup File")
        self.XML_layout = QVBoxLayout()

        self.XML_file_layout = QHBoxLayout()
        self.XML_file_edit = FileDropLineEdit([".xml", ".XML"], self.set_XML_file)
        self.XML_file_edit.setText("Please choose a file ===>")
        self.XML_file_edit.setStyleSheet(EDIT_STYLE_REQUIRED)

        self.browse_XML_btn = QPushButton("Browse ...")
        self.browse_XML_btn.setFixedWidth(150)  # narrower
        self.browse_XML_btn.clicked.connect(self.browse_XML_file)

        self.XML_file_layout.addWidget(self.XML_file_edit)
        self.XML_file_layout.addWidget(self.browse_XML_btn)
        self.XML_layout.addLayout(self.XML_file_layout)

        self.XML_show_layout = QHBoxLayout()
        self.XML_show_layout.setAlignment(Qt.AlignRight)
        self.show_XML_btn = QPushButton("Show Stackup")
        self.show_XML_btn.setFixedWidth(150)
        self.show_XML_btn.clicked.connect(self.show_stackup)
        self.XML_show_layout.addWidget(self.show_XML_btn)
        self.XML_layout.addLayout(self.XML_show_layout)

        # optional free-text description read from the file (see
        # gds2palace.stackup_reader.read_file_description()); hidden entirely
        # when the file has none, and placed below the Show Stackup button (not
        # between it and the file field) so that button's position never shifts
        # when the description appears/disappears. The trailing fixed-width
        # spacer mirrors browse_XML_btn's width/position above it, so the
        # label's own width (Expanding policy fills what's left in its row)
        # matches XML_file_edit's.
        self.XML_description_container = QWidget()
        self.XML_description_layout = QHBoxLayout()
        self.XML_description_layout.setContentsMargins(0, 0, 0, 0)
        # QPlainTextEdit instead of a plain QLabel: a QLabel has no cap on how tall
        # word-wrap can grow it, so a long description silently stretched the whole
        # window taller. This wraps/scrolls within a max ~10-line height instead
        # (actual height is sized to the content by _resize_XML_description_label(),
        # so a short description doesn't leave a tall empty gap below the text),
        # styled to still read as a plain label (no frame, no editable background).
        self.XML_description_label = QPlainTextEdit("")
        self.XML_description_label.setReadOnly(True)
        self.XML_description_label.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.XML_description_label.setFrameStyle(QFrame.NoFrame)
        self.XML_description_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.XML_description_label.setStyleSheet(
            "color: #666666; font-style: italic; background: transparent;")
        _description_line_height = QFontMetrics(self.XML_description_label.font()).lineSpacing()
        self.XML_description_label.setFixedHeight(_description_line_height * 10 + 6)
        self.XML_description_layout.addWidget(self.XML_description_label)
        self.XML_description_spacer = QWidget()
        self.XML_description_spacer.setFixedWidth(self.browse_XML_btn.width())
        self.XML_description_layout.addWidget(self.XML_description_spacer)
        self.XML_description_container.setLayout(self.XML_description_layout)
        self.XML_description_container.setVisible(False)
        self.XML_layout.addWidget(self.XML_description_container)
        # a stackup that names the kinds of simulation it is made for (Simulators="FDTD FEM_EM FEM_thermal", stackup
        # format 4.0) and not the one of this window
        self.XML_simulator_note = QLabel("")
        self.XML_simulator_note.setWordWrap(True)
        self.XML_simulator_note.setStyleSheet("color: #c05000;")
        self.XML_simulator_note.setVisible(False)
        self.XML_layout.addWidget(self.XML_simulator_note)

        # editable grid of the file's <Variable>s (if any) - lets a user override a
        # stackup Variable's value (e.g. total_thickness, air_thickness) from the GUI,
        # without hand-editing the XML or the generated model script. Fed into the
        # generated model's stackup_reader.read_substrate(..., variable_overrides=...)
        # call. Hidden entirely when the chosen file declares no Variables.
        self.variable_overrides_container = QWidget()
        self.variable_overrides_layout = QVBoxLayout()
        self.variable_overrides_layout.setContentsMargins(0, 0, 0, 0)
        self.variable_overrides_label = QLabel("Override stackup Variables:")
        self.variable_overrides_layout.addWidget(self.variable_overrides_label)
        self.variable_overrides_table = QTableWidget()
        self.variable_overrides_table.setColumnCount(4)
        self.variable_overrides_table.setHorizontalHeaderLabels(["Variable", "XML value", "Override value", "Allowed values"])
        self.variable_overrides_table.horizontalHeaderItem(2).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.variable_overrides_table.verticalHeader().setVisible(False)
        self.variable_overrides_table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.variable_overrides_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        variable_overrides_header = self.variable_overrides_table.horizontalHeader()
        variable_overrides_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        variable_overrides_header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        variable_overrides_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        variable_overrides_header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        _variable_row_height = QFontMetrics(self.variable_overrides_table.font()).lineSpacing() + 10
        self.variable_overrides_table.setFixedHeight(_variable_row_height * 6)  # header + ~5 rows, then scroll
        self.variable_overrides_table.itemChanged.connect(self._on_variable_override_item_changed)
        self.variable_overrides_layout.addWidget(self.variable_overrides_table)
        self.variable_overrides_container.setLayout(self.variable_overrides_layout)
        self.variable_overrides_container.setVisible(False)
        self.XML_layout.addWidget(self.variable_overrides_container)

        self.XML_group.setLayout(self.XML_layout)

        self.main_layout.addWidget(self.gds_group)
        self.main_layout.addSpacing(20)
        self.main_layout.addWidget(self.XML_group)
        self.main_layout.addStretch()
        self.setLayout(self.main_layout)

    def browse_gds_file(self):
        # start browsing from previous file location, if valid
        previous_file = self.gds_file_edit.text()
        previous_directory = os.path.dirname(previous_file)
        if not os.path.isdir(previous_directory):
            previous_directory = ""

        filename, _ = QFileDialog.getOpenFileName(self, "Select GDSII File", previous_directory, "*.gds;;*.*")
        if filename:
            self.set_gds_file(filename)
            self.update_cellnames_from_gds(filename)

    def update_cellnames_from_gds(self, filename):
        if filename:
            # get the cellnames now, and the design cell that "(default)" stands for
            try:
                import gdstk
                from gds2palace.util_gds_reader import select_design_cell
                lib = gdstk.read_gds(filename)
                cellnames = [c.name for c in lib.cells]
                default_name = select_design_cell(lib).name if lib.top_level() else ""
            except Exception:
                # called on a just-resolved path during load_values() now, not only after
                # the user explicitly picked a file via the Browse dialog - be defensive
                return False
            self.cellname_box.clear()
            self.cellname_box.addItem(cellname_default_label(default_name))
            for cellname in cellnames:
                self.cellname_box.addItem(cellname)
            return True
        return False

    def set_gds_file(self, filename):
        # clear model name and target dir if they were auto-generated from previous model
        self.MainWindow.clear_modelname_and_targetdir()
        self.gds_file_edit.setText(filename)
        self.MainWindow.saved_values["GdsFile"] = filename.replace('\\', '/')
        # file is read when leaving the files tab
        self.update_cellnames_from_gds(filename)
        self.MainWindow.refresh_source_layer_hints()

    def browse_XML_file(self):
        # start browsing from previous file location, if valid
        previous_file = self.XML_file_edit.text()
        previous_directory = os.path.dirname(previous_file)
        if same_path(previous_directory, PREVIOUS_STACKUP_DIR):
            previous_directory = STACKUP_DIR    # a new choice: the current stackups
        if not os.path.isdir(previous_directory):
            # user-configured default (Preferences > Files), falling back to
            # the XML files bundled with setupEM if unset/invalid
            custom_dir = get_preference(self.MainWindow.APP_NAME, "xml_browse_directory", "")
            if custom_dir and os.path.isdir(custom_dir):
                previous_directory = custom_dir
            else:
                if os.path.exists(STACKUP_DIR):
                    previous_directory = STACKUP_DIR
                else:
                    previous_directory = ""

        filename, _ = QFileDialog.getOpenFileName(self, "Select XML Stackup File", previous_directory, "*.xml;;*.*")
        if filename:
            self.set_XML_file(filename)

    def set_XML_file(self, filename):
        self.XML_file_edit.setText(filename)
        self.MainWindow.saved_values["SubstrateFile"] = filename.replace('\\', '/')
        self.update_XML_description(filename)
        self.update_variable_overrides_grid(filename)
        self.MainWindow.read_XML()  # shows an error dialog and keeps prior data on invalid/unparseable XML
        # file is read when leaving the files tab
        self._close_stackup_editor_if_clean()

    def _close_stackup_editor_if_clean(self):
        # a different substrate file was just selected here - if the Stackup Editor
        # is open and editing some (other) file with nothing unsaved in it, close it
        # rather than leave it showing content that no longer matches what's selected
        # here. Leave it open (silently - no prompt) if it has edits that would be lost.
        editor = getattr(self.MainWindow, "stackup_editor_window", None)
        if editor is not None and not editor.has_unsaved_changes():
            editor.close()

    def update_XML_description(self, filename):
        if not GDS2PALACE_SUPPORTS_FILE_DESCRIPTION:
            return  # older gds2palace has no read_file_description() - stay hidden
        # collapse any line breaks from the file itself - wrapping here is purely
        # width-driven (setWordWrap), not a reflow of the author's original lines
        description = " ".join(stackup_reader.read_file_description(filename).split())
        self.XML_description_label.setPlainText(description)
        self.XML_description_container.setVisible(bool(description))
        self._resize_XML_description_label(description)

    def _resize_XML_description_label(self, description):
        # size the box to how many lines this description actually wraps to (1 line
        # up to the ~10-line cap), instead of always reserving the full 10 lines -
        # a one-line description otherwise leaves a tall empty gap below the text.
        # Uses QFontMetrics.boundingRect() with word-wrap, not
        # self.XML_description_label.document().size() - the latter goes through
        # QPlainTextEdit's own QPlainTextDocumentLayout, which does not reliably honor
        # an externally-set textWidth outside of the widget's own resize handling, and
        # under-measured the real wrapped height in testing (collapsed even multi-line
        # descriptions to one line and clipped the text).
        line_height = QFontMetrics(self.XML_description_label.font()).lineSpacing()
        min_height = line_height + 6
        max_height = line_height * 10 + 6
        if not description:
            self.XML_description_label.setFixedHeight(min_height)
            return
        width = self.XML_description_label.viewport().width()
        if width <= 0:
            width = self.XML_description_label.width()
        if width <= 0:
            # not laid out yet (e.g. called before the window is shown) - can't
            # measure wrapping reliably, so fall back to the old always-max-height
            # behavior rather than risk collapsing to one line and clipping text.
            self.XML_description_label.setFixedHeight(max_height)
            return
        # the editable area is narrower than the viewport by the document's own left/
        # right margins (default 4px each).
        usable_width = width - 2 * self.XML_description_label.document().documentMargin()
        # measured with a throwaway QTextDocument, not self.XML_description_label's own
        # document - QPlainTextEdit's document uses QPlainTextDocumentLayout, which does
        # not reliably report size() for a textWidth set outside the widget's own resize
        # handling (confirmed in testing: always came back as one line, regardless of
        # actual content, clipping multi-line descriptions). A plain QTextDocument uses
        # the standard QTextDocumentLayout instead, which measures correctly on demand.
        measuring_doc = QTextDocument()
        measuring_doc.setDefaultFont(self.XML_description_label.font())
        measuring_doc.setTextWidth(usable_width)
        measuring_doc.setPlainText(description)
        new_height = max(min_height, min(measuring_doc.size().height() + 6, max_height))
        self.XML_description_label.setFixedHeight(int(new_height))

    def update_simulator_note(self, metals_list, simulator):
        """The note under the stackup file if the stackup names the kinds of simulation it is made for (stackup
           format 4.0) and the one of this window is not among them; hidden otherwise, also for simulator None."""
        note = None
        if simulator and metals_list is not None and hasattr(stackup_reader, "simulator_note"):
            note = stackup_reader.simulator_note(metals_list, simulator)
        self.XML_simulator_note.setText(note.replace("WARNING: t", "T", 1) if note else "")
        self.XML_simulator_note.setVisible(bool(note))

    def update_purpose_hint(self, metals_list):
        """Next to the datatype field: which stackup layers have their own Datatype (gds2palace 0.13.0) and are
           read from it, whatever the field says."""
        default = " (comma-separated, default 0)"
        own = []
        if metals_list is not None and hasattr(metals_list, "get_layer_datatypes"):
            own = [f"{name} {number}/{datatype}" for name, (number, datatype) in metals_list.get_layer_datatypes().items()
                   if datatype is not None]
        if not own:
            self.purpose_label2.setText(default)
            self.purpose_label2.setToolTip("")
            return
        shown = ", ".join(own[:3]) + (", ..." if len(own) > 3 else "")
        self.purpose_label2.setText(f"{default}; the stackup sets the datatype of {len(own)} layer(s): {shown}")
        self.purpose_label2.setToolTip("These stackup layers have a Datatype and are read from it:" + chr(10)
                                       + chr(10).join(own))

    def update_variable_overrides_grid(self, filename):
        # re-populates from scratch every time - no attempt to preserve in-progress,
        # not-yet-saved edits across a file switch, matching how the description label
        # above it is refreshed unconditionally too.
        variables = _read_substrate_variables(filename)
        self.variable_overrides_table.setRowCount(0)
        if not variables:
            self.variable_overrides_container.setVisible(False)
            return
        # exclude "="-expression Variables (e.g. bulk_thickness = total_thickness-20) -
        # only plain literal values make sense as an override starting point here, since
        # a computed value is meant to follow whatever it depends on, not be pinned itself.
        plain_variables = [var for var in variables.variables if not var.is_expression]
        if not plain_variables:
            self.variable_overrides_container.setVisible(False)
            return

        persisted_overrides = self.MainWindow.saved_values.get("variable_overrides") or {}
        # allowed values (gds2palace 0.13.0 and newer): resolve Min/Max expressions with the file's values;
        # a value outside them is reported by read_XML(), so the check's own exit is ignored here
        if hasattr(variables, "check_allowed_values"):
            with contextlib.redirect_stdout(io.StringIO()):
                try:
                    variables.check_allowed_values()
                except SystemExit:
                    pass
        # populating the table below fires itemChanged for every cell just like a real user
        # edit would - block it here so the live-update handler doesn't re-enter read_XML()
        # (and its own call back into this same method) while this method is still running.
        self.variable_overrides_table.blockSignals(True)
        try:
            self.variable_overrides_table.setRowCount(len(plain_variables))
            for row, var in enumerate(plain_variables):
                xml_value_text = _format_resolved_variable_value(var.value)
                override_value = persisted_overrides.get(var.name, var.value)
                override_text = override_value if isinstance(override_value, str) \
                    else _format_resolved_variable_value(override_value)

                name_item = QTableWidgetItem(var.name)
                name_item.setFlags(name_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                xml_item = QTableWidgetItem(xml_value_text)
                xml_item.setFlags(xml_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                override_item = QTableWidgetItem(override_text)
                allowed_text = var.allowed_values_text() if hasattr(var, "allowed_values_text") else ""
                allowed_item = QTableWidgetItem(allowed_text)
                allowed_item.setFlags(allowed_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                description = getattr(var, "description", "")
                for item in (name_item, xml_item, override_item, allowed_item):
                    if description or allowed_text:
                        item.setToolTip("\n".join(t for t in (description, f"Allowed: {allowed_text}" if allowed_text else "") if t))

                self.variable_overrides_table.setItem(row, 0, name_item)
                self.variable_overrides_table.setItem(row, 1, xml_item)
                self.variable_overrides_table.setItem(row, 2, override_item)
                self.variable_overrides_table.setItem(row, 3, allowed_item)
                options = getattr(var, "list_values", [])
                if options:
                    # a list of allowed values: pick one; the choice is written into the override item underneath,
                    # which keeps the usual change handling (itemChanged) and get_variable_overrides()
                    combo = _OverrideChoiceCombo()
                    combo.addItems(options if override_text in options else [override_text] + options)
                    combo.setCurrentText(override_text)
                    combo.setToolTip(override_item.toolTip())
                    combo.currentTextChanged.connect(lambda text, item=override_item: item.setText(text))
                    self.variable_overrides_table.setCellWidget(row, 2, combo)
        finally:
            self.variable_overrides_table.blockSignals(False)
        self.variable_overrides_container.setVisible(True)

    def _on_variable_override_item_changed(self, item):
        # only column 2 ("Override value") is ever user-editable - columns 0/1 have
        # ItemIsEditable cleared, so this only fires here from a genuine user edit,
        # never from update_variable_overrides_grid()'s own repopulation (blockSignals above).
        if item.column() != 2:
            return
        # read_XML() rebuilds this table (update_variable_overrides_grid() does
        # setRowCount(0) then repopulates) - running that synchronously from within
        # itemChanged would tear down the very item/editor the view is still in the
        # middle of committing, which Qt reports as "commitData called with an editor
        # that does not belong to this view". Deferred via QTimer.singleShot(0, ...),
        # the same pattern used elsewhere in this codebase for this exact hazard
        # (see StackupEditorWindow._guarded() in stackupEditor.py).
        QTimer.singleShot(0, self._apply_variable_override_change)

    def _apply_variable_override_change(self):
        if not shiboken6.isValid(self):
            return
        self.MainWindow.saved_values["variable_overrides"] = self.get_variable_overrides()
        self.MainWindow.read_XML()

    def get_variable_overrides(self):
        """Read the Override value column back out as a dict of only the rows whose
           override text differs from the file's own XML value column - e.g.
           {'total_thickness': 500.0}. A value that parses as a number becomes float
           (matching what stackup_reader.variable.apply_override() expects for a
           numeric variable); anything else is kept as the typed string.
        """
        overrides = {}
        table = self.variable_overrides_table
        for row in range(table.rowCount()):
            name_item = table.item(row, 0)
            xml_item = table.item(row, 1)
            override_item = table.item(row, 2)
            if not name_item or not xml_item or not override_item:
                continue
            xml_text = xml_item.text()
            override_text = override_item.text()
            if override_text == xml_text:
                continue
            try:
                overrides[name_item.text()] = float(override_text)
            except ValueError:
                overrides[name_item.text()] = override_text
        return overrides

    def _current_solver(self):
        """"palace"/"elmer" in setupEM (depending on mode), "elmer_thermal" in setupThermal."""
        if hasattr(self.MainWindow, "PalaceMode"):
            return "palace" if self.MainWindow.PalaceMode else "elmer"
        return "elmer_thermal"

    def _app_solvers(self):
        """Solvers this application can generate models for."""
        return ("palace", "elmer") if hasattr(self.MainWindow, "PalaceMode") else ("elmer_thermal",)

    def show_fill_factor_correction(self):
        """Show the via fill factor correction row only if the installed gds2palace supports
        settings['fill_factor_correction'] for the current solver."""
        visible = self._current_solver() in FILL_FACTOR_CORRECTION_SOLVERS
        self.fill_factor_label1.setVisible(visible)
        self.fill_factor_box.setVisible(visible)
        self.fill_factor_label2.setVisible(visible)

    def load_values(self):
        saved_values = self.MainWindow.saved_values
        gdsfile = get_saved_value(saved_values, "GdsFile", "Please choose a file ===>")
        self.gds_file_edit.setText(gdsfile)
        XML = get_saved_value(saved_values, "SubstrateFile", "Please choose a file ===>")
        self.XML_file_edit.setText(XML)
        self.update_XML_description(XML)
        self.update_variable_overrides_grid(XML)

        # Repopulate the full cellname picker from the GDS file (matching what
        # browse_gds_file()/set_gds_file() already do), not just the one saved value -
        # otherwise a resolved/substituted GdsFile path (see resolve_missing_file_paths)
        # leaves the dropdown showing only the previously-saved cellname (blank, if none
        # was set) with no way to pick a different one without re-browsing for the file.
        saved_cellname = get_saved_value(saved_values, "cellname", "")
        if os.path.isfile(gdsfile) and self.update_cellnames_from_gds(gdsfile):
            # the "(default: ...)" entry is always the first one
            index = self.cellname_box.findText(saved_cellname) if saved_cellname else 0
            self.cellname_box.setCurrentIndex(index if index >= 0 else 0)
        else:
            self.cellname_box.clear()
            self.cellname_box.addItem(cellname_for_display(saved_cellname))
        viamerge_default = get_preference(self.MainWindow.APP_NAME, "merge_polygon_size", MERGE_POLYGON_SIZE_DEFAULT)
        self.viamerge_edit.setText(str(get_saved_value(saved_values, "merge_polygon_size", viamerge_default)))
        self.fill_factor_box.setCurrentText(
            "enabled" if saved_values.get("fill_factor_correction", READ_DEFAULTS["fill_factor_correction"])
            else "disabled")
        self.preprocess_gds_checkbox.setChecked(bool(get_saved_value(saved_values, "preprocess_gds", True)))

        purpose_default = get_preference(self.MainWindow.APP_NAME, "purpose", self.MainWindow.DEFAULT_PURPOSE)
        int_list = normalize_purpose_list(saved_values.get("purpose", purpose_default),
                                          default=normalize_purpose_list(purpose_default))
        self.purpose_edit.setText(', '.join(map(str, int_list)))

        # read_XML(self.XML_file_edit.text()) # safe if invalid filename

    def save_values(self):
        saved_values = self.MainWindow.saved_values
        saved_values["GdsFile"] = self.gds_file_edit.text().replace('\\', '/')
        saved_values["SubstrateFile"] = self.XML_file_edit.text().replace('\\', '/')
        saved_values["preprocess_gds"] = self.preprocess_gds_checkbox.isChecked()
        saved_values["cellname"] = cellname_from_display(self.cellname_box.currentText())
        saved_values["variable_overrides"] = self.get_variable_overrides()

        try:
            merge_polygon_size = float(self.viamerge_edit.text())
        except Exception:
            QMessageBox.warning(self, "Error", f"Not a valid value for via array merging")
            self.viamerge_edit.setText(str(get_preference(self.MainWindow.APP_NAME, "merge_polygon_size",
                                                          MERGE_POLYGON_SIZE_DEFAULT)))
            return False
        saved_values["merge_polygon_size"] = float(merge_polygon_size)

        if any(solver in FILL_FACTOR_CORRECTION_SOLVERS for solver in self._app_solvers()):
            # kept even if the current mode doesn't support it (so switching modes doesn't
            # lose it); setupEM's create_model_text() leaves it out for such a mode
            saved_values["fill_factor_correction"] = self.fill_factor_box.currentText() == "enabled"
        else:
            # a gds2palace that doesn't support this setting for this application
            saved_values.pop("fill_factor_correction", None)

        # save as flat list of ints, empty text falls back to the preference default
        purpose_default = get_preference(self.MainWindow.APP_NAME, "purpose", self.MainWindow.DEFAULT_PURPOSE)
        saved_values["purpose"] = normalize_purpose_list(self.purpose_edit.text(),
                                                         default=normalize_purpose_list(purpose_default))

        # also trigger the load function of CreateModelTab, because that uses gds file info
        self.MainWindow.create_model_tab.load_values()

        # read Substrate file, which also updates port target layer choices
        self.MainWindow.read_XML()

        return True  # Tab change only possible when returning True

    def show_stackup(self):
        # "Show Stackup" is a plain button click, not a tab change, so nothing
        # would otherwise flush the override grid into saved_values/materials_list
        # before the popup reads them - save first so edited overrides not yet
        # committed by switching tabs still show up in the preview.
        if not self.save_values():
            return
        self.MainWindow.open_popup()


# ---- Python Syntax Highlighter ----
class PythonHighlighter(QSyntaxHighlighter):
    def __init__(self, parent):
        super().__init__(parent)
        self.highlighting_rules = []

        # --- Keyword format ---
        keyword_format = QTextCharFormat()
        keyword_format.setForeground(QColor("blue"))
        keyword_format.setFontWeight(QFont.Bold)
        keywords = [
            "and", "as", "assert", "break", "class", "continue", "def",
            "del", "elif", "else", "except", "False", "finally", "for",
            "from", "global", "if", "import", "in", "is", "lambda", "None",
            "nonlocal", "not", "or", "pass", "raise", "return", "True",
            "try", "while", "with", "yield"
        ]
        for keyword in keywords:
            pattern = QRegularExpression(rf"\b{keyword}\b")
            self.highlighting_rules.append((pattern, keyword_format))

        # --- Strings format (Blue) ---
        string_format = QTextCharFormat()
        string_format.setForeground(QColor("darkGreen"))
        # Single and double quoted strings
        self.highlighting_rules.append((QRegularExpression(r'".*?"'), string_format))
        self.highlighting_rules.append((QRegularExpression(r"'.*?'"), string_format))
        # Multi-line triple-quoted strings (both """ and ''')
        self.highlighting_rules.append((QRegularExpression(r'""".*?"""', QRegularExpression.DotMatchesEverythingOption), string_format))
        self.highlighting_rules.append((QRegularExpression(r"'''.*?'''", QRegularExpression.DotMatchesEverythingOption), string_format))

        # --- Comments format (Green, Italic) ---
        comment_format = QTextCharFormat()
        comment_format.setForeground(QColor("gray"))
        comment_format.setFontItalic(True)
        self.highlighting_rules.append((QRegularExpression(r"#.*"), comment_format))

        # --- Numbers format (Orange) ---
        number_format = QTextCharFormat()
        number_format.setForeground(QColor("darkOrange"))
        number_regex = QRegularExpression(r"\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b")
        self.highlighting_rules.append((number_regex, number_format))

        # --- Class name format (Cyan) ---
        class_format = QTextCharFormat()
        class_format.setForeground(QColor("darkCyan"))
        class_format.setFontWeight(QFont.Bold)
        self.highlighting_rules.append((QRegularExpression(r"\bclass\s+([A-Z]\w*)"), class_format))

        # --- Function name format (Yellow) ---
        function_format = QTextCharFormat()
        function_format.setForeground(QColor("darkGoldenrod"))
        function_format.setFontItalic(True)
        self.highlighting_rules.append((QRegularExpression(r"\bdef\s+([a-zA-Z_]\w*)"), function_format))

    def highlightBlock(self, text):
        for pattern, fmt in self.highlighting_rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                match = it.next()
                # If there's a capture group, highlight only it (for class/function names)
                if match.lastCapturedIndex() > 0:
                    start = match.capturedStart(1)
                    length = match.capturedLength(1)
                else:
                    start = match.capturedStart()
                    length = match.capturedLength()
                self.setFormat(start, length, fmt)


# Editor widget
class CodeEditor(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        # self.setFont(QFont("Courier", 12))
        self.highlighter = PythonHighlighter(self.document())
        self.setLineWrapMode(QPlainTextEdit.NoWrap)


# ---------- STACKUP PREVIEW COLOR/LABEL DEFAULTS (EM / permittivity-based) ------------------
#
# Shared here (rather than living only in setupEM.py, where they originated) so that any
# MainWindow-like object passed to VectorWidget's dielectric_color_fn/dielectric_label_fn/
# metal_label_fn - including stackupEditor.py's standalone-launch stand-in - gets the same
# real, permittivity/sheet-resistance-based preview instead of a flat placeholder. setupThermal.py
# does NOT use these: its thermal-conductivity-based preview is genuinely different information,
# not just a simplification of this one, so it keeps its own implementation.

INVALID_MATERIAL_COLOR = QColor(255, 0, 0, 80)

# Distinct from the regular conductor fill (QColor(230,230,230,90)), the resistor/sheet fill
# (QColor(230,130,130,90)), and INVALID_MATERIAL_COLOR above - a PEC layer is valid, just
# unlike any of those, so it gets its own recognizable "ideal conductor" look.
PEC_MATERIAL_COLOR = QColor(180, 220, 255, 140)

# via-style box default fill for a Type="via" Layer (an actual conductive via) - kept as its
# own named constant so DIELECTRIC_VIA_COLOR below has something explicit to contrast against
VIA_COLOR = QColor(136, 192, 200, 80)

# a Type="dielectric" Layer drawn via the same via-style z_to_y-placed box (e.g. a conformal
# passivation fill shaped around a metal, not an actual conductor) - a warm amber, distinct
# from VIA_COLOR's cool teal, PEC_MATERIAL_COLOR's light blue, and INVALID_MATERIAL_COLOR's
# red, so it reads at a glance as "dielectric fill", not "via"
DIELECTRIC_VIA_COLOR = QColor(230, 200, 130, 100)

# via-style box labels sit near the box's upper end: text baseline this many px below
# the top edge (about one line of the default font)
VIA_LABEL_TOP_OFFSET = 14
LABEL_CHAR_WIDTH = 6.5      # estimated width of one label character in pixels (see compute_stackup_layout)

# a Reference=<metal>-anchored dielectric-fill Layer (see fill_layers_by_ref_metal in
# compute_stackup_layout()) whose real z-range genuinely overlaps another real conductor/
# sheet metal, not just a dielectric slab - a materially different, more serious situation
# than crossing a dielectric boundary (two different materials modeled at the same z), so it
# gets a bold, solid look instead of DIELECTRIC_VIA_COLOR's translucent fill or the
# intrusion overlay's thin dashed outline - unmistakably "something is wrong here"
CONFLICT_FILL_COLOR = QColor(230, 120, 40, 150)
CONFLICT_PEN = QPen(QColor(200, 60, 0), 2)


def _is_pec_material(materialname):
    """True if materialname is the reserved PEC keyword (case-insensitive) - a Layer that
       compute_stackup_layout() below must draw as an ideal conductor even though
       materials_list.get_by_name() deliberately returns None for it (see
       stackup_reader.PEC_MATERIAL_NAME).
    """
    return materialname is not None and materialname.strip().upper() == stackup_reader.PEC_MATERIAL_NAME.upper()


def epsilon_to_color(erel, transparency):
    # Compute raw float components
    red   = 250 - 30 * (erel - 1)
    green = 255 - 20 * (erel - 1) + (20 / erel) + 10 * erel
    blue  = 100 + 15 * erel + (250 / erel)

    # Extra adjustment
    if 3.8 < erel < 4.5:
        red   += 50 * (erel - 3.8)
        green -= 100 * (erel - 3.8)

    # Clamp to range 0–255
    red   = min(max(red,   0), 255)
    green = min(max(green, 0), 255)
    blue  = min(max(blue,  0), 255)

    # Convert to integer RGB
    r = int(round(red))
    g = int(round(green))
    b = int(round(blue))

    return QColor(r, g, b, transparency)


def format_decimals(value, decimals):
    """value with at most this many decimals, trailing zeros dropped: 4.1, 3.95, 2 (not 4.10, 2.00)."""
    text = f'{value:.{decimals}f}'.rstrip('0').rstrip('.')
    return '0' if text == '-0' else text


def format_um(value, decimals=4):
    """A height or distance in µm for the stackup preview: at most 4 decimals, trailing zeros dropped."""
    return format_decimals(value, decimals) + 'µm'


def default_stackup_dielectric_label(dielectric, material):
    material_string = f'εr={format_decimals(material.eps, 2)}'
    if material.sigma > 1e-3:
        material_string = material_string + f' σ={format_decimals(material.sigma, 3)}'
    material_string = material_string + '\n' + format_um(dielectric.thickness)
    return material_string


# the mark of a layer for thermal models only (Type="thermal", stackup format 4.0) in the Stackup Preview
THERMAL_ONLY_MARK = "thermal only"


def default_stackup_metal_label(metal, material, is_sheet):
    if getattr(metal, "is_thermal", False):
        return ""   # no EM value: the drawing marks it THERMAL_ONLY_MARK
    if is_sheet:
        # sheet Rs is given in Ohm (per square) - same mΩ/Ω formatting as below
        if material.Rs < 1:
            return f'Rs={material.Rs*1e3:.1f} mΩ'
        else:
            return f'Rs={material.Rs:.2f} Ω'
    else:
        if (material.sigma > 0) and (metal.thickness > 0):
            Rs = 1 / (material.sigma*metal.thickness*1e-6)
            if Rs < 1:
                return f'Rs={Rs*1e3:.1f} mΩ'
            else:
                return f'Rs={Rs:.2f} Ω'
        else:
            return '? ' + material.type + ' ?'


# ---------- POP UP WINDOW TO SHOW STACKUP ------------------

def _build_dielectric_tooltip(dielectric, overlap_partner_names=None, priority_notes=None):
    tooltip = (
        f"{dielectric.name}\n"
        f"Type: Dielectric\n"
        f"Material: {dielectric.material}\n"
        f"Zmin: {dielectric.zmin:.4f} µm\n"
        f"Zmax: {dielectric.zmax:.4f} µm\n"
        f"Thickness: {dielectric.thickness:.4f} µm"
    )
    if getattr(dielectric, "priority", 0):
        # where dielectrics overlap, the higher Priority wins (gds2palace stackup reader 1.11.0)
        tooltip += f"\nPriority: {dielectric.priority}"
    if overlap_partner_names:
        # see dielectric_layers_list.find_z_overlap_pairs() / InteractiveRegionItem's
        # always-on red dashed outline - names exactly what this slab conflicts with,
        # so clicking the highlighted shape immediately explains why it's highlighted
        tooltip += "\n⚠ Overlaps: " + ", ".join(overlap_partner_names)
    for note in priority_notes or []:
        # an overlap with another dielectric of different Priority: which one keeps the overlap
        tooltip += "\n" + note
    return tooltip


def _build_layer_tooltip(metal):
    lines = [
        f"{metal.name} (GDSII layer {_layer_text(metal.layernum)})",
        f"Type: {metal.type.capitalize()}",
        f"Material: {metal.material}",
        f"Zmin: {metal.zmin:.4f} µm",
        f"Zmax: {metal.zmax:.4f} µm",
    ]
    if getattr(metal, "is_thermal", False):
        lines.insert(2, "Only in thermal models, EM models leave it out")
    if not metal.is_sheet:
        lines.append(f"Thickness: {metal.thickness:.4f} µm")
        if getattr(metal, "priority", 0):
            # where volumes overlap, the higher Priority wins (gds2palace stackup reader 1.11.0)
            lines.append(f"Priority: {metal.priority}")
    return "\n".join(lines)


# heights closer than this (µm) are the same height in the stackup preview: what its labels, with 4 decimals,
# would show as a difference of 0 is drawn as 0
Z_SNAP = 5e-5


def _snapped_heights(dielectrics, layers):
    """Heights of dielectrics and layers for drawing, free of rounding noise.

    A height that comes from a chain of References (layer on layer on layer) differs by about 1e-13 µm from the
    same height that comes from the dielectric thicknesses. Without this, a metal that ends at the top of its
    dielectric would count as reaching into the next one. Heights closer than Z_SNAP become one value, the one of
    a dielectric if there is one. The stackup itself is not changed.

    Returns:
        dict: {id(element): (zmin, zmax)}
    """
    boundaries = {z for d in dielectrics for z in (d.zmin, d.zmax)}
    heights = sorted(boundaries | {z for layer in layers for z in (layer.zmin, layer.zmax)})
    snapped = {}
    start = 0
    for n in range(1, len(heights) + 1):
        if n == len(heights) or heights[n] - heights[start] >= Z_SNAP:
            group = heights[start:n]
            value = next((z for z in group if z in boundaries), group[0])
            snapped.update((z, value) for z in group)
            start = n
    return {id(element): (snapped[element.zmin], snapped[element.zmax]) for element in [*dielectrics, *layers]}


class _OutsideRow:
    """Stand-in for a dielectric in compute_stackup_layout(): the rows of the metals on top of the uppermost
    dielectric or below the lowest one. It takes space in the drawing like a dielectric, but is not drawn.

    Args:
        name (str): name of the dielectric next to it, so that the metals start at the same x position
        metals (list of metal_layer): conductors and sheets of these rows, bottom up
    """
    def __init__(self, name, metals):
        self.name = name
        self.metals = metals


def _find_intruded_dielectrics(candidates_above, zmin, zmax, own_top):
    """Classify which dielectric_shape(s) above a metal's own dielectric its real zmax
    reaches into, for drawing the "straddling boundary" overlay - a metal is allowed to
    legitimately extend past its own dielectric's zmax (see
    util_stackup_reader.register_metals_inside()) into any number of dielectrics above it.

    Args:
        candidates_above (list of dict): dielectric_shape entries (see compute_stackup_layout())
            for every dielectric above the metal's own, in bottom-up screen order, already
            chiplet/interposer-scoped (a slice of the same list compute_stackup_layout()
            itself iterates, so scoping is inherited for free).
        zmin, zmax (float): heights of the intruding metal.
        own_top (float): zmax of the dielectric the metal starts in.

    Returns:
        (intruded, truncated): intruded is an ordered list of (dielectric_shape, fraction)
        - fraction=1.0 for a dielectric band zmax fully consumes, a real 0<fraction<=1
        for the final, partially-entered band. truncated is True if zmax reaches past
        even the topmost candidate's zmax (nothing left above to draw into).
    """
    intruded = []
    for shape in candidates_above:
        if zmin >= shape['zmax'] - 1e-6:
            # metal's real material doesn't touch this candidate at all - it already starts
            # past it (e.g. a Reference=<metal>-anchored fill layer whose own real zmin
            # lands further up than its Reference metal's own home dielectric, skipping one
            # or more dielectrics in between entirely) - not "fully consumed", just skipped
            continue
        if zmax <= shape['zmin']:
            return intruded, False
        if zmax >= shape['zmax']:
            intruded.append((shape, 1.0))
            continue
        fraction = (zmax - shape['zmin']) / (shape['zmax'] - shape['zmin'])
        intruded.append((shape, fraction))
        return intruded, False
    # no final (partial) band: cut off if it reaches past everything shown, not if it ends at the top
    return intruded, zmax > max([own_top] + [shape['zmax'] for shape in candidates_above])


def _resolve_real_position(dielectric_shapes, z_value):
    """Find the dielectric_shape whose real [zmin, zmax) contains z_value, and the exact
    proportional schematic screen-y position within that dielectric's own band - a precise,
    locally-computed position for a specific real z value, using the same per-dielectric
    schematic data _find_intruded_dielectrics already walks, instead of the sparse, globally
    interpolated z_to_y (which can be non-monotonic - see metal_intrudes' own comment in
    compute_stackup_layout() for why). Used to anchor a Reference=<metal>-anchored fill
    layer's overlay at wherever its own real zmin truly lands - which is not necessarily its
    Reference metal's own dielectric (e.g. TM2_above in SG13G2_200um_conformal.xml: its real
    zmin exactly equals TopMetal2's real zmax, which itself already reaches past TopMetal2's
    own dielectric into the one(s) above - TM2_above's own material starts there, not at
    TopMetal2's home dielectric's edge).

    Args:
        dielectric_shapes (list of dict): every dielectric_shape in bottom-up screen order,
            with screen_y/screen_h already set (i.e. called after the main per-dielectric
            loop, same requirement as the deferred intrusion-overlay pass).
        z_value (float): the real z position to resolve.

    Returns:
        (shape, screen_y) - the containing dielectric_shape and the resolved screen-y
        position - or (None, None) if z_value falls below every dielectric_shape's real
        range (there's no legitimate case above the topmost one: that's what
        _find_intruded_dielectrics' own `truncated` flag is for, not this function).
    """
    for shape in dielectric_shapes:
        zmin, zmax = shape['zmin'], shape['zmax']
        if zmin - 1e-6 <= z_value < zmax + 1e-6:
            fraction = (z_value - zmin) / (zmax - zmin) if zmax > zmin else 0.0
            fraction = max(0.0, min(1.0, fraction))
            return shape, shape['screen_y'] + shape['screen_h'] * fraction
    return None, None


def _fill_layer_conflicts_with_metal(fill_layer, target_metal, metals_list, visible_layers):
    """True if fill_layer's real [zmin, zmax) genuinely overlaps some OTHER real conductor/
    sheet metal - a materially different, more serious situation than merely crossing a
    dielectric boundary (two different materials modeled at the same z), worth its own
    distinct visual flag (see CONFLICT_FILL_COLOR/CONFLICT_PEN in compute_stackup_layout()).

    Args:
        fill_layer (metal_layer): the Reference=<metal>-anchored Type="dielectric" layer
            being checked (its own real, resolved .zmin/.zmax).
        target_metal (metal_layer): fill_layer's own Reference target - excluded from the
            check (fill_layer necessarily overlaps the metal it's anchored to; that's normal).
        metals_list (metal_layers_list): every metal in the file, real conductors/sheets and
            fill/via layers alike - filtered here to real conductor/sheet metals only.
        visible_layers (set or None): same chiplet/interposer scoping compute_stackup_layout()
            applies everywhere else - None means no filtering (every metal in scope).

    Returns:
        bool
    """
    for candidate in metals_list.metals:
        if candidate is target_metal or candidate is fill_layer:
            continue
        if not (candidate.is_metal or candidate.is_sheet):
            continue
        if visible_layers is not None and candidate not in visible_layers:
            continue
        if candidate.zmin < fill_layer.zmax - 1e-6 and fill_layer.zmin < candidate.zmax - 1e-6:
            return True
    return False


def compute_stackup_layout(materials_list, dielectrics_list, metals_list, width, height,
                            dielectric_color_fn, dielectric_label_fn,
                            metal_label_fn, via_label_suffix_fn, metal_color_fn,
                            active_chiplet_id=None):
    """Pure layout computation for the stackup cross-section preview - no QPainter/
    widget/scene involved. Returns (draw_calls, interactive_entries):

    draw_calls: an ordered list of (QPainter method name, args) tuples. Replaying them
    in order (see render_stackup_layout()) reproduces exactly what the previous
    QWidget/paintEvent-based VectorWidget drew directly - this function is a mechanical
    move of that drawing code (same loop structure, same schematic layout math: dielectric
    slab height by metal-level count rather than physical thickness, same-zmin metals split
    side by side, linear-interpolated via/drawn-dielectric placement, rotating via x-slots),
    not a re-derivation of it, specifically to avoid subtly changing the visual layout.

    interactive_entries: one {"kind": "dielectric"|"layer", "key": name, "rect": QRectF,
    "ref": dielectric_layer/metal_layer, "tooltip": str, "chiplet_id": str|None} dict per
    dielectric slab, metal, or via box - used to build the transparent hoverable/selectable
    overlay items. "key" is always the element's Name (unique *within one chiplet's shown
    subtree plus the interposer* - not guaranteed unique across different chiplets, which is
    why VectorWidget's selection keying includes "chiplet_id" too), matching what the stackup
    editor's row_elements look up by. "chiplet_id" is None for an interposer-sourced entry,
    else the currently active chiplet's id (see active_chiplet_id below).

    active_chiplet_id (str, optional): which chiplet (dielectrics_list.chiplet_groups.chiplets[i].id)
    to show, for a stackup where detect_chiplet_groups() found more than one chiplet sharing a
    common interposer base - the interposer's own Dielectrics/Layers are always shown in
    addition, regardless of this argument. None picks the first detected chiplet. Ignored
    (as if no chiplets existed) when dielectrics_list.chiplet_groups is missing or has no
    chiplets - the ordinary, non-chiplet case, which renders exactly as before this parameter
    was added.
    """
    draw_calls = []
    interactive_entries = []
    # (xmetal, ymetal, wmetal, text height, name with layer number, name, material label) of each metal and
    # sheet row, and (x, y, w, h) of each box that stands in a via lane (vias, drawn dielectrics, fill
    # layers): the row labels are placed last, clear of the boxes that pass their row
    row_labels = []
    lane_boxes = []
    # (metal, xmetal, wmetal, intruded, truncated, metal_entry) queued by the "last metal"
    # block below when a metal's real zmax pokes past its own dielectric's zmax - drawn only
    # after the main per-dielectric loop below, once every dielectric_shape's screen_y/screen_h
    # is known (see _find_intruded_dielectrics() and the deferred drawing pass after the loop)
    pending_intrusions = []
    # (fill_layer, target_metal) queued by the same "last metal" block for an
    # "extends_beyond" Reference=<metal>-anchored fill layer - resolved into a
    # pending_intrusions-compatible entry at the start of the deferred pass below (not here):
    # unlike a metal's own crossing, the fill layer's own real zmin can land in ANY
    # dielectric_shape, not necessarily the metal's home one, so finding its true anchor
    # needs every dielectric_shape's screen position known first (see _resolve_real_position()),
    # and its x-position uses the same rotating via-slot scheme as every other via-style item,
    # which needs to be resolved together with them, not independently per fill layer
    pending_fill_layers = []

    # chiplet-aware filtering: with no branching detected (the ordinary case) or no
    # chiplet_groups at all (e.g. an in-memory dielectrics_list built by hand rather than via
    # read_substrate()/parse_substrate()), dielectrics_source/visible_layers preserve exactly
    # today's behavior - every dielectric/metal is shown, nothing is filtered.
    chiplet_groups = getattr(dielectrics_list, "chiplet_groups", None)
    dielectrics_source = dielectrics_list.dielectrics
    visible_layers = None   # None = no filtering; a set means "only these metals are visible"
    active_chiplet = None
    if chiplet_groups is not None and chiplet_groups.chiplets:
        active_chiplet = next((c for c in chiplet_groups.chiplets if c.id == active_chiplet_id),
                               chiplet_groups.chiplets[0])
        visible_dielectrics = set(chiplet_groups.interposer_dielectrics) | set(active_chiplet.dielectrics)
        visible_layers = set(chiplet_groups.interposer_layers) | set(active_chiplet.layers)
        dielectrics_source = [d for d in dielectrics_list.dielectrics if d in visible_dielectrics]

    # all heights below come from here
    heights = _snapped_heights(dielectrics_list.dielectrics, metals_list.metals)

    def zlo(element):
        return heights[id(element)][0]

    def zhi(element):
        return heights[id(element)][1]

    # conductors and sheets on top of the uppermost dielectric or below the lowest one get rows of their own
    # there. Below means starting below: such a metal may reach up into the stack.
    rows_below, rows_above = None, None
    outside_ids = set()
    if dielectrics_source:
        lowest = min(dielectrics_source, key=zlo)
        uppermost = max(dielectrics_source, key=zhi)
        bottom, top = zlo(lowest), zhi(uppermost)
        planar = sorted((m for m in metals_list.metals if (m.is_metal or m.is_sheet)
                         and (visible_layers is None or m in visible_layers)), key=zlo)
        below = [m for m in planar if zlo(m) < bottom]
        above = [m for m in planar if zlo(m) >= top]
        outside_ids = {id(m) for m in below + above}
        if below:
            rows_below = _OutsideRow(lowest.name, below)
            heights[id(rows_below)] = (zlo(below[0]), bottom)
        if above:
            rows_above = _OutsideRow(uppermost.name, above)
            heights[id(rows_above)] = (top, max(zhi(m) for m in above))

    def entry_chiplet_id(dielectric_or_metal):
        # None (interposer) unless this element is part of the currently active chiplet's
        # own subtree - deliberately checked by identity against the active chiplet's own
        # lists rather than just "a chiplet exists", so an interposer-sourced entry (shown
        # alongside the active chiplet) still correctly gets None
        if active_chiplet is None:
            return None
        if dielectric_or_metal in active_chiplet.dielectrics or dielectric_or_metal in active_chiplet.layers:
            return active_chiplet.id
        return None

    # dielectrics involved in an unexpected same-scope z-overlap (see
    # dielectric_layers_list.find_z_overlap_pairs()) - drawn with a red dashed outline
    # (InteractiveRegionItem._OVERLAP_PEN) regardless of the current chiplet selection, so
    # the problem is visible without having to switch to whichever chiplet happens to be
    # involved. Keyed by name (not object identity) to match dielectric_or_metal.name
    # elsewhere in this function; overlap_partners_by_name additionally names *which*
    # dielectric(s) it conflicts with, for the tooltip.
    overlap_partners_by_name = {}
    for a, b in dielectrics_list.find_z_overlap_pairs():
        overlap_partners_by_name.setdefault(a.name, []).append(b.name)
        overlap_partners_by_name.setdefault(b.name, []).append(a.name)

    # dielectrics that overlap with a different Priority (an intended overlap, the higher one keeps it, e.g. a
    # die inside mold compound): both show their Priority in the label, and the tooltip names the winner
    priority_notes_by_name = {}
    find_priority_pairs = getattr(dielectrics_list, "find_priority_overlap_pairs", None)
    for winner, loser in (find_priority_pairs() if find_priority_pairs is not None else []):
        priority_notes_by_name.setdefault(winner.name, []).append(
            f"Overlaps {loser.name}: {winner.name} keeps the overlap (higher Priority)")
        priority_notes_by_name.setdefault(loser.name, []).append(
            f"Overlaps {winner.name}: {winner.name} keeps the overlap (higher Priority)")

    # A layer whose zmin is in the z range of two overlapping dielectrics is registered in both
    # (register_metals_inside()). It is drawn once: in the dielectric its Reference chain starts from, else in
    # the one with the highest Priority. With equal Priority (an overlap marked as a problem) it stays in both.
    def _reference_root(metal):
        seen = set()
        name = getattr(metal, "reference", None)
        while name and name not in seen:
            seen.add(name)
            layer = metals_list.getbylayername(name)
            if layer is None:
                return name   # a Dielectric's name
            name = getattr(layer, "reference", None)
        return None

    row_dielectrics = set()     # drawn dielectrics shown in a metal's row (see planar_metals_shown)
    # dielectrics anchored to a metal (Reference = a metal: passivation above or beside it) have their own place
    fill_layer_ids = {id(layer) for layer in metals_list.metals
                      if layer.is_dielectric and layer.reference
                      and metals_list.getbylayername(layer.reference) is not None}
    holders_by_metal = {}
    for dielectric in dielectrics_source:
        for metal in dielectric.metals_inside:
            holders_by_metal.setdefault(id(metal), []).append(dielectric)
    # only the layers of metals_list are drawn: an EM window leaves out the layers for thermal models only,
    # which the dielectrics still hold
    listed_ids = {id(metal) for metal in metals_list.metals}

    def planar_metals_shown(dielectric):
        if isinstance(dielectric, _OutsideRow):
            return dielectric.metals
        shown = []
        for metal in dielectric.get_planar_metals_inside():
            if id(metal) in outside_ids or id(metal) not in listed_ids:
                continue
            holders = holders_by_metal.get(id(metal), [dielectric])
            if len(holders) > 1:
                root = _reference_root(metal)
                if any(holder.name == root for holder in holders):
                    if dielectric.name != root:
                        continue
                elif getattr(dielectric, "priority", 0) < max(getattr(h, "priority", 0) for h in holders):
                    continue
            shown.append(metal)
            # a drawn dielectric with the z range of this metal (e.g. field oxide at the level of Activ) lies
            # beside it, not above or below: it gets a place in the metal's row, not a box in a via lane
            if metal.is_metal:
                for layer in dielectric.metals_inside:
                    if (layer.is_dielectric and layer not in shown and id(layer) not in fill_layer_ids
                            and (visible_layers is None or layer in visible_layers)
                            and abs(zlo(layer) - zlo(metal)) < 0.001 and abs(zhi(layer) - zhi(metal)) < 0.001):
                        shown.append(layer)
                        row_dielectrics.add(layer)
        return shown

    # utility: flip y to have y=0 at bottom
    def flipy(y):
        return height - y

    def setPen(pen):
        draw_calls.append(("setPen", (pen,)))

    def setBrush(brush):
        draw_calls.append(("setBrush", (brush,)))

    def drawRect(x, y, w, h):
        draw_calls.append(("drawRect", (x, y, w, h)))

    def drawLine(x1, y1, x2, y2):
        draw_calls.append(("drawLine", (x1, y1, x2, y2)))

    def drawTextAt(x, y, text):
        draw_calls.append(("drawText", (x, y, text)))

    # utility to draw text with alignment on right side
    def drawText_right(x, y, w, h, text):
        rect = QRect(x, y - h, w, h)
        draw_calls.append(("drawText", (rect, Qt.AlignVCenter | Qt.AlignRight, text)))

    def drawText_left(x, y, w, h, text, clip=True):
        # clip=False: text longer than w (e.g. a wider font on Linux) runs past the box instead of being cut off
        rect = QRect(x, y - h, w, h)
        flags = Qt.AlignVCenter | Qt.AlignLeft | (Qt.TextFlag(0) if clip else Qt.TextDontClip)
        draw_calls.append(("drawText", (rect, flags, text)))

    # other chiplets sharing the active one's branch point (interposer dielectric) -
    # non-empty exactly when there's a sibling chiplet not currently shown, which is
    # when the "something sits beside this" gutter/stub below applies
    sibling_chiplets = []
    if active_chiplet is not None:
        sibling_chiplets = [c for c in chiplet_groups.chiplets
                            if c is not active_chiplet and c.branch_point is active_chiplet.branch_point]

    xmin = int(width * 0.02)
    # sibling-chiplet stub geometry, decided here (not down where it's drawn) since
    # xmax itself needs to leave exactly enough room for it - a fixed size relative
    # to width, not "whatever's left of a separately-chosen gutter", so there's no
    # left-over dead space between the stub and the canvas edge
    STUB_WIDTH = int(width * 0.06)
    STUB_RIGHT_MARGIN = int(width * 0.02)
    # narrow the whole drawing slightly (a touch more on the right) to leave room for
    # the sibling-chiplet stub below - applied globally (not just to the active
    # chiplet's own rows) so every x-coordinate downstream (slab width, metal
    # x-splits, via slots, text placement) stays consistent with no other change
    xmax = int(width - STUB_WIDTH - STUB_RIGHT_MARGIN) if sibling_chiplets else int(width * 0.98)

    ymin = int(height * 0.025)
    ymax = int(height * 0.975)

    penBlack = QPen(Qt.black, 1)
    penGray = QPen(QColor(134, 132, 130))
    penDarkGray = QPen(QColor(53, 50, 47))
    penOverlap = QPen(QColor(220, 0, 0))  # same red as InteractiveRegionItem._OVERLAP_PEN

    # Reference=<metal>-anchored Type="dielectric" fill layers (e.g. conformal passivation
    # sitting directly above/around a real conductor, positioned relative to that metal
    # rather than to any <Dielectric> slab) - classified here so the main loop below can
    # give an "extends_beyond" one its own schematic slot attached to its Reference metal
    # (drawn in the SAME dielectric the metal itself lives in, not wherever
    # register_metals_inside()'s own zmin-containment logic would otherwise place it - e.g.
    # SiO2 for TopMetal2's own TM2_above, not AIR), and draw a "same_range" one (e.g. a
    # side-wall fill spanning the identical z-range as its metal, like TM2_sides) as a
    # companion within the metal's own row - instead of routing either through the generic
    # via/z_to_y placement path below, which is the wrong model for something anchored to a
    # metal rather than to a dielectric boundary.
    _FILL_EPSILON = 1e-6  # same magnitude/reasoning as register_metals_inside()'s _BOUNDARY_EPSILON
    fill_layers_by_ref_metal = {}   # {metal_layer: [(fill_layer, "same_range"|"extends_beyond"), ...]}
    handled_fill_layers = set()     # fill layers actually drawn by the new mechanism below -
    # populated as pass 2 draws them (not here), so a fill layer whose Reference target never
    # ends up in the normal per-dielectric stack (e.g. LBE/BACKSIDEGND, an orphaned backside
    # metal outside every <Dielectric>'s range) is correctly left on the old via/z_to_y path
    for candidate in metals_list.metals:
        if not (candidate.is_dielectric and candidate.reference):
            continue
        if visible_layers is not None and candidate not in visible_layers:
            continue
        target_metal = metals_list.getbylayername(candidate.reference)
        if target_metal is None or not (target_metal.is_metal or target_metal.is_sheet):
            # Reference points at a dielectric (the common, unrelated "Reference=Substrate"
            # backside-AIR pattern used elsewhere, e.g. LBE - deliberately left alone: that
            # pattern routinely spans/encompasses other real metals on purpose, e.g. LBE
            # legitimately overlapping SUBGND, which isn't a conflict to flag), or at another
            # fill/via layer (chained Reference - not observed in this workspace) - leave on
            # the old via/z_to_y path untouched
            continue
        same_range = (abs(zlo(candidate) - zlo(target_metal)) < _FILL_EPSILON
                      and abs(zhi(candidate) - zhi(target_metal)) < _FILL_EPSILON)
        # only if it touches the metal: a layer further up (e.g. LBE, with a Reference to some sheet far below it
        # because the stackup was turned upside down for a flip chip) is not around this metal
        extends_beyond = (zhi(candidate) > zhi(target_metal) + _FILL_EPSILON
                          and zlo(candidate) <= zhi(target_metal) + _FILL_EPSILON)
        if not (same_range or extends_beyond):
            continue  # some other shape (e.g. extends only below the metal) - not handled
                      # yet, leave on the old via/z_to_y path
        fill_layers_by_ref_metal.setdefault(target_metal, []).append(
            (candidate, "same_range" if same_range else "extends_beyond"))

    # get total dielectric parts, where each metal in a dielectric adds one part
    dielectric_shapes = []
    total_parts = 0
    # sorted by resolved zmin, not just reversed file/array order: a Reference-based
    # dielectric's actual position comes from resolving its Reference by name (see
    # dielectric_layers_list.resolve_references()), entirely independent of where it
    # sits in the file - so reordering it there (e.g. Move Up/Down in the Dielectric
    # Stack tab) must not change where it's drawn here, even though it does change
    # dielectrics_list.dielectrics' own array order
    # dielectrics that start at the same height (overlapping ones, e.g. a die inside mold compound): the one
    # that reaches higher is drawn above, as it lies around and above the other
    dielectrics_bottom_up = sorted(dielectrics_source, key=lambda d: (zlo(d), zhi(d)))
    if rows_below is not None:
        dielectrics_bottom_up.insert(0, rows_below)
    if rows_above is not None:
        dielectrics_bottom_up.append(rows_above)
    for dielectric in dielectrics_bottom_up:  # bottom up
        setPen(penBlack)

        metals_inside = planar_metals_shown(dielectric)
        # get number of unique zmin values in that list
        zmin_list = []
        for metal in metals_inside:
            if not zlo(metal) in zmin_list:
                zmin_list.append(zlo(metal))
        metals_count = len(zmin_list)

        # first metal not aligned with dielectric?
        if len(metals_inside) > 0:
            if zlo(metals_inside[0]) > zlo(dielectric):
                metals_count = metals_count + 0.5

        parts = max(1, metals_count)
        dielectric_shape = {}
        dielectric_shape['name'] = dielectric.name
        dielectric_shape['dielectric'] = dielectric
        dielectric_shape['zmin'] = zlo(dielectric)
        dielectric_shape['zmax'] = zhi(dielectric)

        if isinstance(dielectric, _OutsideRow):
            # the topmost metal box needs half a part, the gap above it is only for a metal that ends below
            # the dielectric
            gap_above = dielectric is rows_below and not any(zhi(m) >= zhi(dielectric) for m in metals_inside)
            dielectric_shape['numparts'] = metals_count if gap_above else metals_count - 0.5
            total_parts = total_parts + dielectric_shape['numparts']
            dielectric_shapes.append(dielectric_shape)
            continue

        dielectric_shape['numparts'] = parts

        materialname = dielectric.material
        material = materials_list.get_by_name(materialname)
        if material is not None:
            # dielectric color/label are app-specific (permittivity vs. thermal conductivity)
            dielectric_shape['color'] = dielectric_color_fn(material)
        else:
            # unresolved Material reference (typo, or a transient state while the user is
            # still typing a new value in the editor) - PEC is never valid here (rejected by
            # stackup_writer.validate_stackup()), so this is always a genuine error, unlike
            # the metal/sheet branch below which also has a legitimate PEC case to handle
            dielectric_shape['color'] = INVALID_MATERIAL_COLOR
        dielectric_shape['material'] = material

        total_parts = total_parts + parts
        dielectric_shapes.append(dielectric_shape)

    # calculate height of one dielectric shape
    total_parts = max(total_parts, 1)
    part_height = int((ymax - ymin) / (total_parts))

    y = ymin
    w = xmax - xmin

    # we need to store data for original z position and the displayed y position
    stored_z = np.array([dielectric_shapes[0]['zmin'] if dielectric_shapes else 0])
    stored_y = np.array([ymin])
    # Where a metal lies directly on another one, this height is drawn at two places: the top of the lower box
    # and, with a gap, the bottom of the upper box. stored_y has the lower one, upper_y the upper one: that is
    # where a via that ends at this height has its top.
    upper_y = {}

    def store_height(z, y):
        nonlocal stored_z, stored_y
        if z not in stored_z:
            stored_z = np.append(stored_z, z)
            stored_y = np.append(stored_y, y)
        upper_y[z] = max(y, upper_y.get(z, y))

    for di, dielectric_shape in enumerate(dielectric_shapes):
        h = part_height * dielectric_shape['numparts']
        # stashed for the deferred intrusion-overlay pass below (after this loop), once every
        # dielectric_shape's screen position is known - see _find_intruded_dielectrics()
        dielectric_shape['screen_y'] = y
        dielectric_shape['screen_h'] = h
        dielectric = dielectric_shape['dielectric']
        outside = isinstance(dielectric, _OutsideRow)
        color = dielectric_shape.get('color')
        material = dielectric_shape.get('material')

        if outside:
            h = int(h)
            dielectric_shape['screen_h'] = h
        elif material is not None:
            material_string = dielectric_label_fn(dielectric, material)
            if dielectric.name in priority_notes_by_name:
                material_string += f'\nPriority {getattr(dielectric, "priority", 0)}'
        else:
            material_string = 'INVALID MATERIAL REFERENCE: ' + dielectric.material

        # adaptive left margin for this dielectric's metal boxes/side-labels: the
        # dielectric name is drawn at xmin+5, and the per-metal "distance to
        # boundary" labels below default to starting at xmetal-90 - for a short
        # name (the common case, e.g. "SiO2"/"EPI") that's already well clear of
        # the default xmin+150 metal-box margin, but a longer name (e.g. an
        # auto-generated chiplet dielectric name) can run into that label and
        # visually merge with it, especially in a short slab with few rows where
        # the name's own vertically-centered position lands on the same row as
        # one of those labels. Estimating the name's rendered width and widening
        # the margin only when needed keeps every existing short-name stackup
        # pixel-identical while fixing the long-name case generally, rather than
        # special-casing this one dielectric. A plain character-count estimate
        # (not QFontMetrics) deliberately keeps this function usable with no
        # QApplication/QGuiApplication instance yet constructed - QFontMetrics
        # requires one and otherwise crashes the process outright (not a
        # catchable Python exception) - which every other part of this "pure,
        # no live Qt app needed" layout function already relies on (see its own
        # docstring), including headless test scripts that call it directly.
        name_width = len(dielectric.name) * 7 + 10
        metal_box_left_margin = max(150, name_width + 105)
        extra_margin = metal_box_left_margin - 120

        if not outside:
            setPen(penBlack)
            setBrush(color)
            drawRect(xmin, flipy(y), w, -h)
            interactive_entries.append({
                "kind": "dielectric",
                "key": dielectric.name,
                "rect": QRectF(xmin, flipy(y), w, -h).normalized(),
                "ref": dielectric,
                "tooltip": _build_dielectric_tooltip(dielectric, overlap_partners_by_name.get(dielectric.name),
                                                     priority_notes_by_name.get(dielectric.name)),
                "chiplet_id": entry_chiplet_id(dielectric),
                "has_overlap": dielectric.name in overlap_partners_by_name,
            })
            drawText_left(xmin + 5, flipy(y), w, h, dielectric.name)
            drawText_right(xmin, flipy(y), w - 5, h, material_string)

        if dielectric is not rows_above:   # the end of that row is not a height, its metals store theirs
            store_height(zhi(dielectric), y + h)

        # get metals inside this dielectric
        metals_inside = planar_metals_shown(dielectric)
        # height for one dielectric segment including one metal is part_height
        if len(metals_inside) > 0:

            # there could be multiple metals starting at the same zmin: group them, so
            # that 3 or more of them (e.g. several resistor sheets on top of Activ) can
            # be drawn side by side in equal slots instead of on top of each other.
            # 1 or 2 per zmin keep their original full-width/left-right-half layout.
            same_zmin_slot = []  # (slot index, group size) per metals_inside entry
            group_start = 0
            for n in range(1, len(metals_inside) + 1):
                if n == len(metals_inside) or abs(zlo(metals_inside[n]) - zlo(metals_inside[group_start])) >= 0.001:
                    for i in range(n - group_start):
                        same_zmin_slot.append((i, n - group_start))
                    group_start = n
            crowded_detail_level = {}  # group's first index -> (label detail level, text width)

            # draw planar metals, one after another
            ymetal = y
            for n, metal in enumerate(metals_inside):

                setPen(penBlack)

                # check if metal is aligned with dielectric zmin
                elevation = zlo(metal) - zlo(dielectric)
                if n == 0 and (abs(elevation) > 0.001):
                    # draw some vertical offset, not aligned with dielectric
                    ymetal = ymetal + part_height * 0.5  # slight offset

                # check if next metal is at same zmin
                next_at_same_zmin = False
                previous_at_same_zmin = False
                xmetal = xmin + metal_box_left_margin
                wmetal = w - 200 - extra_margin

                if n < len(metals_inside) - 1:
                    next_metal = metals_inside[n + 1]
                    if abs(zlo(next_metal) - zlo(metal)) < 0.001:
                        next_at_same_zmin = True
                        xmetal = xmin + metal_box_left_margin
                        wmetal = int(w / 2) - 100 - extra_margin
                else:
                    next_metal = None

                # for the "distance to metal above" label below: several metals
                # can share this zmin (e.g. sheet resistors drawn side by side),
                # so skip past all of them to the first one that's actually at a
                # different (higher) zmin - next_metal above is only the very next
                # list entry, which for a same-zmin sibling would wrongly give 0
                next_metal_above = None
                for candidate in metals_inside[n + 1:]:
                    if abs(zlo(candidate) - zlo(metal)) >= 0.001:
                        next_metal_above = candidate
                        break

                if n > 0:
                    previous_metal = metals_inside[n - 1]
                    if abs(zlo(previous_metal) - zlo(metal)) < 0.001:
                        xmetal = xmin + int(w / 2) + 20
                        wmetal = int(w / 2) - 100
                        previous_at_same_zmin = True

                # 3 or more metals at this zmin: equal slots across the span a single
                # full-width box uses, with a small gap between them
                slot_index, slot_count = same_zmin_slot[n]
                crowded = slot_count >= 3
                if crowded:
                    slot_gap = 20
                    span_start = xmin + metal_box_left_margin
                    span = (xmin + w - 80) - span_start
                    wmetal = (span - slot_gap * (slot_count - 1)) / slot_count
                    xmetal = span_start + slot_index * (wmetal + slot_gap)

                # a metal is registered "inside" a dielectric by its zmin alone (see
                # util_stackup_reader.register_metals_inside()) - its zmax can legitimately
                # extend past that dielectric's own zmax into the one(s) above. Determined
                # here, before the box is drawn below (not after, as originally), because an
                # intruding metal's box is now drawn taller (up to its own dielectric's real
                # edge) instead of the usual fixed part_height/2 - "all metals are the same
                # height on screen" is deliberately given up for exactly this case, so this
                # metal's real zmax can be registered in stored_z/stored_y (used by z_to_y,
                # which every via/dielectric-fill layer's placement depends on) at a position
                # consistent with real z-ordering, instead of its old cramped, arbitrary
                # schematic slot position - see the deferred pass after the main loop below,
                # where the true (dielectric-crossing-aware) position actually gets computed
                # and registered, once every dielectric_shape's screen position is known.
                dz = None
                own_dielectric_top = None
                metal_intrudes = False
                if next_metal_above is None:
                    dz = zhi(dielectric) - zhi(metal)
                    own_dielectric_top = dielectric_shape['screen_y'] + dielectric_shape['screen_h']
                    metal_intrudes = dz < 0

                # height of the box of a metal that is not a sheet. A metal that ends at the top of its
                # dielectric is drawn up to that edge, not with a gap above it.
                box_height = part_height / 2
                if dz == 0 and not metal.is_sheet:
                    box_height = own_dielectric_top - ymetal

                material = materials_list.get_by_name(metal.material)
                if metal in row_dielectrics and material is not None:
                    # a drawn dielectric beside a metal of the same z range: a box like the metal's, in the
                    # color of a dielectric box in a via lane
                    height_box = box_height
                    label_string = via_label_suffix_fn(metal, material).strip()
                    override_color = metal_color_fn(material)
                    metal_fill_color = override_color if override_color is not None else DIELECTRIC_VIA_COLOR
                    setBrush(metal_fill_color)
                    drawRect(xmetal, flipy(ymetal), wmetal, -int(height_box))
                elif material is not None:
                    if metal.is_sheet:
                        # sheet metal that is simulated with zero extrusion
                        # (named height_box, not height, to avoid shadowing the
                        # outer "height" parameter that flipy() closes over)
                        height_box = 3
                        label_string = metal_label_fn(metal, material, True)
                    else:
                        # regular extruded metal
                        height_box = box_height
                        label_string = metal_label_fn(metal, material, False)

                    # the box for this metal - metal_color_fn(material) can
                    # override the default type-based color below (e.g.
                    # setupThermal's thermal-conductivity scale); None means
                    # "no override", i.e. every caller except setupThermal
                    override_color = metal_color_fn(material)
                    if override_color is not None:
                        metal_fill_color = override_color
                        setBrush(override_color)
                        drawRect(xmetal, flipy(ymetal), wmetal, -int(height_box))
                    elif material.type.upper() == "CONDUCTOR":
                        metal_fill_color = QColor(230, 230, 230, 90)
                        setBrush(metal_fill_color)
                        drawRect(xmetal, flipy(ymetal), wmetal, -int(height_box))
                    else:
                        metal_fill_color = QColor(230, 130, 130, 90)
                        setBrush(metal_fill_color)
                        drawRect(xmetal, flipy(ymetal), wmetal, -int(height_box))
                elif _is_pec_material(metal.material):
                    # reserved PEC keyword: valid (no <Materials> entry needed/expected -
                    # materials_list.get_by_name() deliberately returns None for it), draw as
                    # an ideal conductor instead of falling into the invalid-reference case below
                    height_box = 3 if metal.is_sheet else box_height
                    metal_fill_color = PEC_MATERIAL_COLOR
                    setBrush(metal_fill_color)
                    drawRect(xmetal, flipy(ymetal), wmetal, -int(height_box))
                    label_string = 'PEC (ideal conductor)'
                else:
                    # material assignment is invalid
                    height_box = box_height
                    metal_fill_color = INVALID_MATERIAL_COLOR
                    setBrush(metal_fill_color)
                    drawRect(xmetal, flipy(ymetal), wmetal, -int(height_box))
                    label_string = 'INVALID MATERIAL REFERENCE: ' + metal.material
                if getattr(metal, "is_thermal", False):
                    # a layer for thermal models only: marked (an EM window doesn't show it at all)
                    label_string = THERMAL_ONLY_MARK + (", " + label_string if label_string else "")

                interactive_entries.append({
                    "kind": "layer",
                    "key": metal.name,
                    "rect": QRectF(xmetal, flipy(ymetal), wmetal, -int(height_box)).normalized(),
                    "ref": metal,
                    "tooltip": _build_layer_tooltip(metal),
                    "chiplet_id": entry_chiplet_id(metal),
                })
                # kept by reference for the deferred intrusion-overlay pass below, which may
                # later union more area into this same dict's "rect" - identity, not a copy
                metal_entry = interactive_entries[-1]

                # same-range Reference=<metal>-anchored fill layer companion(s) (e.g.
                # TM2_sides: side-wall dielectric fill spanning this metal's own exact
                # z-range) - drawn as narrow via-style boxes within this metal's own box
                # rather than a separate schematic row, since they need no extra headroom
                # above. Same rotating 3-slot scheme/width/label placement as every other
                # via-style item in this function (TopVia1/TopVia2/Via1-4/the extends_beyond
                # fill layers below), just scoped to this metal's own x-range instead of the
                # whole column - not a wider single inset, so two or more of these sharing
                # one metal (e.g. side walls on more than one edge) rotate to distinct
                # positions instead of drawing on top of each other. Kept by reference
                # (same_range_entries) so that, further down, if this metal turns out to
                # intrude, each companion also gets queued for the same deferred extension
                # the metal's own box gets - it shares the metal's exact z-range, so it
                # should visually extend exactly as far. Unconditional (not gated on this
                # metal being topmost): a side-wall fill companion can attach to any metal,
                # not just the topmost one.
                same_range_entries = []
                same_pos = 1
                same_w = wmetal / 10
                for fill_layer, kind in fill_layers_by_ref_metal.get(metal, []):
                    if kind != "same_range":
                        continue
                    handled_fill_layers.add(fill_layer)
                    if same_pos == 1:
                        same_x = xmetal + wmetal / 2 - 4 * same_w / 2
                        same_pos = 2
                    elif same_pos == 2:
                        same_x = xmetal + wmetal / 2 - same_w / 2
                        same_pos = 3
                    else:
                        same_x = xmetal + wmetal / 2 + same_w
                        same_pos = 1
                    setBrush(DIELECTRIC_VIA_COLOR)
                    setPen(penBlack)
                    drawRect(same_x, flipy(ymetal), same_w, -int(height_box))
                    interactive_entries.append({
                        "kind": "layer",
                        "key": fill_layer.name,
                        "rect": QRectF(same_x, flipy(ymetal), same_w, -int(height_box)).normalized(),
                        "ref": fill_layer,
                        "tooltip": _build_layer_tooltip(fill_layer),
                        "chiplet_id": entry_chiplet_id(fill_layer),
                    })
                    drawTextAt(same_x + 5, flipy(ymetal + max(height_box - VIA_LABEL_TOP_OFFSET, 5)),
                               fill_layer.name)
                    same_range_entries.append((same_x, same_w, interactive_entries[-1]))

                name_string = f"{metal.name} ({_layer_text(metal.layernum)})"
                if crowded:
                    # narrow slot: give up detail until the text fits - the material
                    # label first, then the layer number, then shorten the name itself.
                    # Decided once for the whole group, so all slots in the row show the
                    # same level of detail. Everything dropped here is still in the hover
                    # tooltip. Width is a character-count estimate, like name_width above
                    # (no QFontMetrics, see there).
                    group_first = n - slot_index
                    if group_first not in crowded_detail_level:
                        def _text_width(text):
                            return len(text) * 6 + 10
                        available = wmetal - 20
                        level = 0  # 0: name, layer number and label; 1: no label; 2: name only
                        for member in metals_inside[group_first:group_first + slot_count]:
                            member_material = materials_list.get_by_name(member.material)
                            if member_material is not None:
                                member_label = metal_label_fn(member, member_material, member.is_sheet)
                            elif _is_pec_material(member.material):
                                member_label = 'PEC (ideal conductor)'
                            else:
                                member_label = 'INVALID MATERIAL REFERENCE: ' + member.material
                            member_name = f"{member.name} ({_layer_text(member.layernum)})"
                            if _text_width(member_name) > available:
                                level = 2
                            elif _text_width(member_name) + _text_width(member_label) > available:
                                level = max(level, 1)
                        crowded_detail_level[group_first] = (level, available)
                    level, available = crowded_detail_level[group_first]
                    if level >= 1:
                        label_string = ""
                    if level == 2:
                        name_string = metal.name
                        max_chars = int((available - 10) / 6)
                        if len(name_string) > max_chars:
                            name_string = name_string[:max(1, max_chars - 1)] + "…"
                # name and material label are drawn at the end, when the via boxes are known:
                # a via that passes this row would cover them (see place_row_labels)
                row_labels.append((xmetal, ymetal, wmetal, part_height / 2, name_string, metal.name, label_string))
                # store the drawing position, because vias will refer to that
                store_height(zlo(metal), ymetal)
                # zmax: registered here immediately at ymetal+height_box for the normal
                # case, same as always - but NOT for an intruding metal, whose zmax gets
                # registered later instead (deferred pass below), at a position consistent
                # with how far it actually reaches, once that's known - registering it here
                # at the old cramped position is exactly the non-monotonicity bug this
                # redesign fixes (a metal deep inside a tall, many-level dielectric could
                # get a lower stored y than a dielectric boundary below it in real z)
                # (a sheet has only one height, stored above)
                if not metal_intrudes and not metal.is_sheet:
                    store_height(zhi(metal), ymetal + height_box)

                # left-side tick lines/thickness text: only for the first slot of a
                # crowded row - for the others, xmetal - 90 lands inside the slot left of it
                draw_side_ticks = not (crowded and slot_index > 0)
                setPen(penGray)
                if draw_side_ticks:
                    drawLine(xmetal - 90, flipy(ymetal), xmetal - 10, flipy(ymetal))
                # draw line at top side of metal
                if draw_side_ticks and not metal.is_sheet:
                    drawLine(xmetal - 90, flipy(ymetal + height_box), xmetal - 10, flipy(ymetal + height_box))
                    heightstring = format_um(metal.thickness)
                    setPen(penDarkGray)
                    drawText_left(xmetal - 90, flipy(ymetal), 78, part_height / 2, heightstring, clip=False)

                if not previous_at_same_zmin:
                    # draw height to metal above
                    if next_metal_above is not None:
                        # signed, not abs(): if this metal's zmax reaches past
                        # next_metal_above's zmin, the two genuinely overlap in z
                        # (e.g. a thick metal placed via Reference/Offset into the
                        # same space as the one "above" it) - shown as a negative
                        # gap in red rather than masked into a false positive gap
                        dz = zlo(next_metal_above) - zhi(metal)
                        heightstring = format_um(dz)
                        setPen(penOverlap if dz < 0 else penGray)
                        # sheet metals draw at height_box=3px, too short to fit this
                        # label without vertical clipping - give the text its own
                        # minimum box height, independent of the drawn box height
                        text_height = max(height_box, 14)
                        drawText_left(xmetal - 90, flipy(ymetal + height_box), 78, text_height, heightstring, clip=False)

                if next_metal_above is None:
                    # topmost metal at this dielectric's highest zmin level - not just the
                    # last list entry, since several metals can share that top zmin side by
                    # side (see next_metal_above's own computation above): each one gets its
                    # own independent check here, so a side-by-side sibling with a taller
                    # zmax than its neighbor is never silently skipped
                    # place text for distance to dielectric boundary

                    setPen(penBlack)
                    # a metal is registered "inside" a dielectric by its zmin alone
                    # (see util_stackup_reader.register_metals_inside()) - its zmax
                    # can legitimately extend past that dielectric's own zmax into
                    # the one(s) above (e.g. TopMetal2 sitting in a thin passivation
                    # slab). Signed, not clamped to 0: a negative value means the
                    # metal actually punches through this boundary into whatever's
                    # above, which is real geometry worth surfacing, not hiding -
                    # shown in red so it reads as "overlap" rather than "gap". (dz/
                    # own_dielectric_top/metal_intrudes already computed above, before
                    # the box itself was drawn - reused here, not recomputed.)
                    intrusion_label = None
                    if not metal_intrudes:
                        if dz > 10:
                            heightstring = format_um(dz, 1)
                        else:
                            heightstring = format_um(dz)
                        setPen(penGray)
                        if draw_side_ticks and dz > 0:
                            drawTextAt(xmetal - 90, flipy(ymetal + height_box + 5), heightstring)
                    else:
                        # intruding case: same signed distance-to-boundary value, but drawn
                        # in the deferred pass instead of here (see pending_intrusions.append
                        # below) - at this point in the loop the extension rect hasn't been
                        # drawn yet, and the deferred pass paints last, so a label placed
                        # here would just get covered by that rect once it's drawn on top.
                        intrusion_label = format_um(dz, 1) if abs(dz) > 10 else format_um(dz)

                    if dz < 0:
                        # queue the metal's own box extension - drawn later, once every
                        # dielectric_shape above has a known screen position (see the
                        # deferred pass after this loop) - deliberately not drawn here: the
                        # dielectric(s) above haven't been painted yet at this point in the
                        # bottom-up loop, so drawing now would just get overdrawn by them.
                        # Solid, same fill/border style as the metal's own box just drawn
                        # above (not a separate translucent/dashed overlay) - one continuous
                        # box, no visual seam: the deferred pass fills this extension without
                        # its own bottom border (see its own comment), so the only visible
                        # outline is the metal's own box's top edge continuing seamlessly
                        # upward, drawn on top of it. own_top_y=ymetal+height_box (the
                        # metal's own box top, already on screen) - not own_dielectric_top:
                        # the extension starts exactly where the visible box already ends.
                        # register_zmax=metal.zmax (last tuple field): tells the deferred
                        # pass to also register this metal's real zmax into stored_z/
                        # stored_y at its true position once known - see metal_intrudes'
                        # own comment above for why the immediate registration was skipped.
                        intruded, truncated = _find_intruded_dielectrics(
                            dielectric_shapes[di + 1:], zlo(metal), zhi(metal), zhi(dielectric))
                        # omit_bottom_border=True: this extension continues a box already
                        # drawn (with its own full border) immediately below in the main
                        # loop above - see the deferred pass's own comment for how the
                        # borders join seamlessly instead of doubling up at that seam
                        # metal_ref=metal (new last field): tells the registration loop just
                        # before the fill-layer resolution pass (further down) to register
                        # this metal's real zmax into stored_z/stored_y at its own actually-
                        # drawn (floored) position, so z_to_y - and any fill layer anchored to
                        # THIS metal, via z_to_y - lands exactly where this metal's own box
                        # visibly ends, not somewhere independently re-resolved.
                        # intrusion_label (deferred_label field): the same signed distance-to-
                        # boundary value the non-intruding case shows inline, drawn instead by
                        # the deferred pass once the extension rect is painted - see its own
                        # comment above for why. The deferred pass already colors it red
                        # whenever intruded/truncated is non-empty, which is always true here.
                        pending_intrusions.append((xmetal, wmetal, metal_fill_color, penBlack, ymetal + height_box,
                                                    own_dielectric_top, intruded, truncated, metal_entry,
                                                    intrusion_label, zhi(metal), True, metal))
                        # same_range companion(s) (e.g. TM2_sides) share this metal's exact
                        # z-range, so they extend exactly as far - same intruded/truncated
                        # walk, no need to recompute, just their own box's own x/width/entry.
                        # metal_ref=None: not itself a lookup key for any fill layer.
                        for same_x, same_w, same_entry in same_range_entries:
                            pending_intrusions.append((same_x, same_w, DIELECTRIC_VIA_COLOR, penBlack,
                                                        ymetal + height_box, own_dielectric_top, intruded, truncated,
                                                        same_entry, None, None, True, None))

                    # Reference=<metal>-anchored fill layers attached to this metal that
                    # extend past its own zmax (e.g. TM2_above: conformal passivation
                    # reaching further up than the metal itself) - none of this real
                    # material actually sits inside THIS dielectric, so it gets no separate
                    # drawn box/schematic slot of its own here. Only lightweight, position-
                    # independent bookkeeping happens now (xmetal/wmetal, the fill layer's
                    # own material color for conflict-vs-normal styling) - the fill layer's
                    # own real zmin can land in ANY dielectric above the metal's own, not
                    # necessarily its home one (e.g. if the metal itself also intrudes, its
                    # real zmax - where the fill layer starts - is already past its own
                    # dielectric's edge), so resolving its true anchor needs every
                    # dielectric_shape's screen position known - deferred to the pass after
                    # the main loop below, same reason the intrusion overlay itself is
                    # deferred (see pending_fill_layers' own comment there).
                    for fill_layer, kind in fill_layers_by_ref_metal.get(metal, []):
                        if kind != "extends_beyond":
                            continue
                        handled_fill_layers.add(fill_layer)
                        # x-position resolved later, in the same rotating via-slot scheme as
                        # every other via-style item (TopVia1/TopVia2/Via1-4/etc. below) -
                        # not computed here (see pending_fill_layers' own comment)
                        pending_fill_layers.append((fill_layer, metal))

                if n == 0 and elevation > 0.001:
                    # metal not aligned with bottom of dielectric, add a label for offset value
                    heightstring = format_um(elevation)
                    setPen(penGray)
                    drawTextAt(xmetal - 90, flipy(ymetal - 10), heightstring)

                if not next_at_same_zmin:
                    # increase screen y for next metal
                    ymetal = ymetal + part_height

        y = y + h

    def _floored_walk(start_top, walk_intruded):
        """Walk the same (dielectric_shape, fraction) pairs _find_intruded_dielectrics()
        returns, applying the same visibility floor the deferred drawing pass below uses,
        and return (final_top, final_shape) - the resulting screen position, and whichever
        dielectric_shape it landed in (None if walk_intruded is empty, i.e. start_top itself
        is already the answer). Factored out so every consumer of "where does this thing's
        floored extent actually end" - the register_zmax loop just below, and the deferred
        drawing pass further down - agrees on the exact same position, instead of each
        recomputing it independently and risking the two disagreeing.
        """
        final_top = start_top
        final_shape = None
        for shape, fraction in walk_intruded:
            visible_fraction = max(fraction, 0.15) if fraction < 1.0 else fraction
            final_top = shape['screen_y'] + shape['screen_h'] * visible_fraction
            final_shape = shape
        return final_top, final_shape

    # every metal that intrudes has already queued its own (floored) extension above, in
    # pending_intrusions - register each one's real zmax now, at the position its own
    # extension box is actually, visibly drawn to (_floored_walk(), the same helper the
    # deferred drawing pass below uses to draw that same box), into stored_z/stored_y - the
    # same real-position lookup table every via already places itself from (see z_to_y,
    # built below and again further down). Not the metal's old cramped schematic position
    # (see metal_intrudes' own comment, above the main loop, for the non-monotonicity bug
    # that caused) and not the true unfloored position either - a small real crossing gets
    # floored to a minimum visible height when drawn, so anything anchored to this z value
    # should land at the box's actual visible edge, not partway inside it.
    for entry in pending_intrusions:
        metal_ref = entry[12]
        if metal_ref is None:
            continue
        register_zmax, own_dielectric_top_i, intruded_i = entry[10], entry[5], entry[6]
        if register_zmax is None or register_zmax in stored_z:
            continue
        final_top_i, _ = _floored_walk(own_dielectric_top_i, intruded_i)
        stored_z = np.append(stored_z, register_zmax)
        stored_y = np.append(stored_y, final_top_i)

    # every metal's own real zmin/zmax is registered in stored_z/stored_y by this point - the
    # non-intruding ones immediately in the main loop above, at their own actually-drawn
    # position; the intruding ones just above, at their own actually-drawn (floored)
    # extension top. Build the z->y interpolator now (see its own fuller comment further
    # down, where the same mapping gets reused for real vias), before resolving fill layers
    # below, so a fill layer anchored to any Reference metal - intruding or not - can look up
    # exactly where that metal's own box was actually, visibly drawn, evaluated from real
    # recorded positions, instead of an independent proportional guess at the fill layer's
    # own zmin (see _resolve_real_position()'s own docstring for why that guess alone isn't
    # reliable: metals share a dielectric's real span in fixed-height schematic slots, not
    # proportionally to their own real z position within it).
    via_labels = []     # (xvia, text baseline y, box width, label, name only), drawn with the row labels
    z_to_y = None
    if len(stored_z) > 2:
        idx = np.argsort(stored_z)
        z_to_y = interp1d(stored_z[idx], stored_y[idx], kind='linear', fill_value='extrapolate')

    # resolve each queued fill layer's true anchor now that every dielectric_shape has a
    # known screen position, converting it into a pending_intrusions-compatible entry (same
    # tuple shape, so the single deferred drawing loop below handles both uniformly) - must
    # run before that loop starts, not during it, since it can itself add entries.
    # x-position: same rotating 3-slot scheme as every other via-style item below (not
    # centered under the Reference metal) - an independent counter, cycling only among fill
    # layers resolved here, same slot positions/width as the real via loop uses.
    fill_pos = 1
    fill_via_w = (xmax - xmin) / 10
    for fill_layer, target_metal in pending_fill_layers:
        if fill_pos == 1:
            fill_via_x = (xmax + xmin) / 2 - 4 * fill_via_w / 2
            fill_pos = 2
        elif fill_pos == 2:
            fill_via_x = (xmax + xmin) / 2 - fill_via_w / 2
            fill_pos = 3
        else:
            fill_via_x = (xmax + xmin) / 2 + fill_via_w
            fill_pos = 1

        # start_shape: which dielectric_shape fill_layer.zmin's real value lands in - still
        # needed below regardless of how own_top_y is resolved (own_dielectric_top/start_idx/
        # the "stays within one dielectric" check all key off it), so always resolved this
        # way. own_top_y: z_to_y(fill_layer.zmin) whenever it's available - the same real,
        # evaluated-position lookup every via already places itself from (see z_to_y's own
        # comment above), so a fill layer naturally lands exactly where its Reference metal's
        # own box was actually, visibly drawn, whether that metal intrudes or not, with no
        # separate metal-specific case to keep in sync. Falls back to _resolve_real_position's
        # own local-proportional-within-the-band estimate only in the (rare) edge case where
        # too few points are registered yet to build z_to_y at all.
        start_shape, resolved_y = _resolve_real_position(dielectric_shapes, zlo(fill_layer))
        own_top_y = float(z_to_y(zlo(fill_layer))) if z_to_y is not None else resolved_y
        if start_shape is None:
            # defensive only - fill_layer.zmin is real, resolved data, should always land in
            # some dielectric_shape's range; nothing sensible to draw if it somehow doesn't
            continue
        start_dielectric = start_shape['dielectric']
        start_dielectric_top = start_shape['screen_y'] + start_shape['screen_h']

        if zhi(fill_layer) < zhi(start_dielectric) - 1e-6:
            # stays entirely within the one dielectric its own real zmin already lands in -
            # no further crossing to walk, just a single segment from where it starts to
            # where it ends, both resolved the same precise way. Floored the same way as
            # every other "how far into this band" measurement in this function (see the
            # intruded-band loop in the deferred pass below): a small real thickness (e.g.
            # TM2_above's 1.5um) inside a huge, mostly-empty dielectric (e.g. 200um AIR)
            # would otherwise round down to a sub-pixel, invisible sliver - consistent with
            # every other element that represents a real span within one dielectric band.
            _, real_end = _resolve_real_position(dielectric_shapes, zhi(fill_layer))
            min_height = 0.15 * start_shape['screen_h']
            own_dielectric_top = max(real_end, own_top_y + min_height)
            intruded, truncated = [], False
        else:
            # reaches (or exceeds) the dielectric it starts in - draw a full connector up to
            # that dielectric's own top edge, then walk whatever's above it exactly like a
            # metal's own crossing does
            own_dielectric_top = start_dielectric_top
            start_idx = dielectric_shapes.index(start_shape)
            intruded, truncated = _find_intruded_dielectrics(
                dielectric_shapes[start_idx + 1:], zlo(fill_layer), zhi(fill_layer), zhi(start_dielectric))

        if not intruded and not truncated and own_dielectric_top <= own_top_y:
            # nothing to show - fill_layer's real span is degenerate/empty at this
            # precision (shouldn't normally happen for an "extends_beyond"-classified layer,
            # but stay defensive rather than draw a backwards or zero-height box)
            continue

        has_conflict = _fill_layer_conflicts_with_metal(fill_layer, target_metal, metals_list, visible_layers)
        if has_conflict:
            fill_overlay_color = CONFLICT_FILL_COLOR
            fill_pen = CONFLICT_PEN
        else:
            # solid, same as the fill layer's own normal box style elsewhere in this
            # function (e.g. TM2_sides) - not a separate translucent/dashed overlay style;
            # one continuous, uniformly-styled box, same convention as a metal's own
            # extension (see the deferred pass below for how the seam-free join works)
            fill_overlay_color = DIELECTRIC_VIA_COLOR
            fill_pen = penBlack

        if intruded or truncated:
            # genuinely crosses out of the dielectric it starts in - same "how far past
            # this boundary" meaning as the metal's own label, shown in red (drawn in the
            # deferred pass below, based on this same intruded/truncated test)
            fill_dz = zhi(start_dielectric) - zhi(fill_layer)
            if fill_dz > 10:
                fill_heightstring = format_um(fill_dz, 1)
            else:
                fill_heightstring = format_um(fill_dz)
        else:
            # doesn't cross anything - "clearance to the containing dielectric's own top"
            # would just be however much of that dielectric happens to be left (e.g.
            # ~197µm of empty AIR above a 1.5µm passivation layer) - true, but not a
            # meaningful crossing signal, so show the fill layer's own real thickness
            # instead, a plain informational number either way (gray, not red - nothing
            # to flag here, see the deferred pass below)
            fill_heightstring = format_um(zhi(fill_layer) - zlo(fill_layer))
        fill_label = f"{fill_layer.name}: {fill_heightstring}"

        # placeholder rect at the anchor point - the shared deferred drawing loop below
        # grows it via .united() to the overlay's actual drawn extent once that's known,
        # same as metal_entry does for a metal's own crossing
        interactive_entries.append({
            "kind": "layer",
            "key": fill_layer.name,
            "rect": QRectF(fill_via_x, flipy(own_top_y), fill_via_w, 0).normalized(),
            "ref": fill_layer,
            "tooltip": _build_layer_tooltip(fill_layer),
            "chiplet_id": entry_chiplet_id(fill_layer),
        })
        fill_entry = interactive_entries[-1]

        # omit_bottom_border=False: unlike a metal's own extension, a fill layer has no
        # base box already drawn beneath it in the main loop above (see the pending_fill_layers
        # comment) - this is its entire visual representation, so it needs its own full border
        pending_intrusions.append((fill_via_x, fill_via_w, fill_overlay_color, fill_pen, own_top_y,
                                    own_dielectric_top, intruded, truncated, fill_entry, fill_label, None, False,
                                    None))

    # deferred extension pass: draw each queued item's "straddles the dielectric boundary"
    # extension now that every dielectric_shape above has a known screen position (screen_y/
    # screen_h, stashed earlier in this same loop). Deliberately run only after the main
    # per-dielectric loop above, once every dielectric's own drawRect() is already in
    # draw_calls, so each extension reliably paints on top instead of being covered by the
    # dielectric-above's own rectangle, drawn later in loop order. Purely additive - every
    # intruding metal's register_zmax was already registered into stored_z/stored_y above,
    # before z_to_y was built, so there's nothing left for this loop to register.
    for (xmetal, wmetal, fill_color, border_pen, own_top_y, own_dielectric_top,
         intruded, truncated, metal_entry, deferred_label,
         _register_zmax, omit_bottom_border, _metal_ref) in pending_intrusions:

        # final_top: where the extension's drawn top edge actually lands, walking through
        # however many dielectric bands above own_dielectric_top this item's real extent
        # reaches, floored for visibility (see _floored_walk()'s own docstring - the same
        # helper the register_zmax loop above uses, so a metal's own drawn position and
        # anything anchored to it always agree).
        final_top, _ = _floored_walk(own_dielectric_top, intruded)

        # one single rect, not a separate box per crossed dielectric band: drawing several
        # adjacent bordered rects would leave a visible seam line at every join, even with
        # identical fill/pen, since each one strokes its own edges. omit_bottom_border=True
        # (a metal's own extension, or a same_range companion's) additionally skips its own
        # bottom edge - that seam is already the top edge of the box drawn immediately below
        # it in the main loop above, so the two share one line instead of doubling it; a
        # fill layer's extension (omit_bottom_border=False) has no such base box beneath it
        # and needs its own complete, closed border.
        setBrush(fill_color)
        if omit_bottom_border:
            setPen(Qt.NoPen)
            drawRect(xmetal, flipy(own_top_y), wmetal, -(final_top - own_top_y))
            setPen(border_pen)
            y_bottom, y_top = flipy(own_top_y), flipy(final_top)
            drawLine(xmetal, y_bottom, xmetal, y_top)                    # left
            drawLine(xmetal + wmetal, y_bottom, xmetal + wmetal, y_top)  # right
            drawLine(xmetal, y_top, xmetal + wmetal, y_top)              # top
        else:
            setPen(border_pen)
            drawRect(xmetal, flipy(own_top_y), wmetal, -(final_top - own_top_y))
        overlay_rect = QRectF(xmetal, flipy(own_top_y), wmetal, -(final_top - own_top_y)).normalized()
        metal_entry["rect"] = metal_entry["rect"].united(overlay_rect)
        if not omit_bottom_border:
            lane_boxes.append((xmetal, own_top_y, wmetal, final_top - own_top_y))   # a fill layer in a via lane

        if deferred_label is not None:
            # drawn last (after the extension rect above), not alongside where it was
            # computed - this label is long enough to spill past the xmetal-60 left margin
            # into the extension's own rectangle, so it must paint on top of that fill
            # rather than under it (see the comment where deferred_label was built).
            # +5: same offset from own_top_y as every other "distance" label in this
            # function uses from its own box's top edge (e.g. the non-intruding case's
            # inline label, just above) - no separate offset invented for this one. red
            # only when actually crossing (intruded/truncated non-empty, same test the
            # fill-layer pre-pass above used to choose its own label text) - gray for a
            # fill layer's own plain thickness value (nothing to flag there); an intruding
            # metal's own label is always red here, since intruded/truncated is guaranteed
            # non-empty whenever this entry was queued at all
            setPen(penOverlap if (intruded or truncated) else penGray)
            drawTextAt(xmetal - 90, flipy(own_top_y + 5), deferred_label)

        if truncated:
            # metal.zmax reaches past even the topmost visible dielectric - nothing left to
            # draw into, so mark the cut instead of guessing a height: a few short open dash
            # ticks above the topmost drawn extent, echoing the chiplet sibling stub's "open
            # top = continues beyond view" convention used elsewhere in this function
            tick_y = flipy(final_top)
            cx = xmetal + wmetal / 2
            setPen(border_pen)
            for dx in (-12, 0, 12):
                drawLine(cx + dx, tick_y, cx + dx, tick_y - 8)

    # z_to_y was already built above (before fill layers were resolved) from the complete
    # stored_z/stored_y - nothing appends to either after that point, so it's still current
    # here; reused as-is for the sibling-chiplet stub and every via below, guarded the same
    # way (len(stored_z) > 2, i.e. z_to_y is not None) it always was.
    if z_to_y is not None:
        if sibling_chiplets:
            # visual reminder that another chiplet sits beside the one currently shown,
            # starting at their shared interface (the branch point dielectric's top) -
            # deliberately schematic: a short, empty, open-topped outline in the gutter
            # reserved above (xmax narrowed for this), not a to-scale/detailed rendering
            # of the sibling. Open top (no top line) reads as "truncated - continues
            # beyond view" rather than a small closed box that happens to be there. "+n"
            # (n = other sibling chiplets not currently shown) is the only content inside -
            # no interior geometry, matching the "not in detail" ask. STUB_WIDTH itself
            # is set earlier, alongside xmax - see the comment there.
            STUB_HEIGHT = 56
            stub_x = xmax   # flush against the main column's right edge - reads as
                             # growing out of it, right at the shared boundary line
                             # already drawn there, rather than a disconnected box
            stub_y_bottom = flipy(z_to_y(zhi(active_chiplet.branch_point)))
            stub_y_top = stub_y_bottom - STUB_HEIGHT
            setPen(QPen(penGray.color(), 1, Qt.DashLine))
            setBrush(Qt.NoBrush)
            drawLine(stub_x, stub_y_bottom, stub_x, stub_y_top)                              # left
            drawLine(stub_x + STUB_WIDTH, stub_y_bottom, stub_x + STUB_WIDTH, stub_y_top)     # right
            drawLine(stub_x, stub_y_bottom, stub_x + STUB_WIDTH, stub_y_bottom)               # bottom
            # top edge deliberately omitted - see docstring above

            setPen(penGray)
            text_rect = QRect(int(stub_x), int(stub_y_top), int(STUB_WIDTH), int(STUB_HEIGHT / 2))
            draw_calls.append(("drawText", (text_rect, Qt.AlignCenter, f"+{len(sibling_chiplets)}")))

            # sketched (outline-only, no filled arrowhead) left/right chevrons hinting
            # at the Left/Right keyboard shortcut that steps through chiplets
            # (VectorWidget.keyPressEvent) - purely a discoverability nudge, not
            # clickable itself, so plain open "<"/">" strokes are enough; no need for
            # a filled/solid arrow that would suggest a button.
            setPen(QPen(penGray.color(), 1))
            chevron_cy = stub_y_bottom - 14   # bottom band, clear of the "+n" text above
            chevron_size = 5
            chevron_gap = 8
            left_cx = stub_x + STUB_WIDTH / 2 - chevron_gap
            right_cx = stub_x + STUB_WIDTH / 2 + chevron_gap
            drawLine(left_cx + chevron_size, chevron_cy - chevron_size, left_cx, chevron_cy)
            drawLine(left_cx, chevron_cy, left_cx + chevron_size, chevron_cy + chevron_size)
            drawLine(right_cx - chevron_size, chevron_cy - chevron_size, right_cx, chevron_cy)
            drawLine(right_cx, chevron_cy, right_cx - chevron_size, chevron_cy + chevron_size)

        # next we draw the vias, based on the screen position of metals that we have stored
        # via position alternates between 3 positions along x axis
        pos = 1
        w = (xmax - xmin) / 10

        for metal in metals_list.metals:
            # a Reference=<metal>-anchored dielectric-fill layer already drawn by the new
            # per-dielectric-loop mechanism above (see fill_layers_by_ref_metal/
            # handled_fill_layers) is excluded here - everything else (real vias, and any
            # dielectric-fill layer that mechanism left on the old path, e.g. LBE/
            # BACKSIDEGND) still renders exactly as before
            if metal.is_via or (metal.is_dielectric and metal not in handled_fill_layers):
                if visible_layers is not None and metal not in visible_layers:
                    continue
                if metal in row_dielectrics:
                    continue    # drawn in a metal's row

                material = materials_list.get_by_name(metal.material)
                label_suffix = via_label_suffix_fn(metal, material)

                # metal_color_fn(material) can override this box's default
                # color too (e.g. setupThermal's thermal-conductivity scale) -
                # None means "no override", same default color as before
                override_color = metal_color_fn(material)
                default_color = DIELECTRIC_VIA_COLOR if metal.is_dielectric else VIA_COLOR
                setBrush(override_color if override_color is not None else default_color)

                y1 = z_to_y(zlo(metal))
                y2 = upper_y.get(zhi(metal), z_to_y(zhi(metal)))
                # a via/dielectric-fill layer whose z-span falls (even partially) inside a
                # large, otherwise-empty dielectric - e.g. a thin conformal passivation layer
                # poking into a 200um AIR region - interpolates to a near-invisible sliver:
                # that dielectric's own schematic box is a single fixed-height slot regardless
                # of its real thickness (same "big empty slot, tiny real feature" cause as the
                # intrusion-overlay visibility floor above), so a small fraction of it is a
                # small fraction of an already-small pixel budget. Floor at the same 3px
                # minimum already used for zero-extrusion "sheet" metals elsewhere in this
                # function - anchored at y1 (its start), which is unaffected and often exactly
                # correct (e.g. matches a Reference-anchored metal's own real edge), so only
                # the far edge grows when needed.
                h = max(abs(y2 - y1), 3)

                if pos == 1:
                    xvia = (xmax + xmin) / 2 - 4 * w / 2
                    pos = 2
                elif pos == 2:
                    xvia = (xmax + xmin) / 2 - w / 2
                    pos = 3
                else:
                    xvia = (xmax + xmin) / 2 + w
                    pos = 1

                setPen(penBlack)
                drawRect(xvia, flipy(y1), w, -h)
                interactive_entries.append({
                    "kind": "layer",
                    "key": metal.name,
                    "rect": QRectF(xvia, flipy(y1), w, -h).normalized(),
                    "ref": metal,
                    "tooltip": _build_layer_tooltip(metal),
                    "chiplet_id": entry_chiplet_id(metal),
                })
                lane_boxes.append((xvia, float(y1), w, float(h)))
                # label near the via's upper end (baseline one text height below the top
                # edge); a box too short for that keeps it near the lower end, as before
                via_labels.append((xvia, float(y1 + max(h - VIA_LABEL_TOP_OFFSET, 5)), w,
                                   f"{metal.name} ({_layer_text(metal.layernum)})" + label_suffix, metal.name))

    # Labels, last: a via label may run past its box into free space, but not into a metal row or another
    # box; a row label keeps clear of the boxes that pass its row. What is cut here is in the hover tooltip.
    # Text widths are estimates from the character count (no QFontMetrics, see name_width above).
    def text_width(text):
        return len(text) * LABEL_CHAR_WIDTH

    def fit_text(text, available):
        max_chars = int(available / LABEL_CHAR_WIDTH)
        return text if len(text) <= max_chars else text[:max(1, max_chars - 1)] + "…"

    def overlaps(a0, a1, b0, b1, tol=1.0):
        return a0 < b1 - tol and b0 < a1 - tol

    for xvia, baseline, wvia, text, short in via_labels:
        right = xvia + 5 + text_width(text)
        blocked = False
        if right > xvia + wvia:
            # the part of the label right of the box, one text height above the baseline
            for (rx, ry, rw, rh, _, _, _) in row_labels:
                if overlaps(xvia + wvia, right, rx, rx + rw) and overlaps(baseline, baseline + 12, ry, ry + rh):
                    blocked = True
            for (bx, by, bw, bh) in lane_boxes:
                if bx > xvia and overlaps(xvia + wvia, right, bx, bx + bw) and overlaps(baseline, baseline + 12, by, by + bh):
                    blocked = True
        if blocked:
            text = short if text_width(short) <= wvia - 8 else fit_text(short, wvia - 8)
        setPen(penBlack)
        drawTextAt(xvia + 5, flipy(baseline), text)

    for xmetal, ymetal, wmetal, text_h, name_string, short, label_string in row_labels:
        # boxes that pass this row's text band, left to right
        passing = sorted((bx, bx + bw) for (bx, by, bw, bh) in lane_boxes
                         if overlaps(ymetal, ymetal + text_h, by, by + bh, tol=2.0)
                         and overlaps(xmetal, xmetal + wmetal, bx, bx + bw))

        def clear(a0, a1):
            return not any(overlaps(a0 - 2, a1 + 2, b0, b1) for b0, b1 in passing)

        x0 = xmetal + 10
        limit = xmetal + wmetal - 5
        name_x, name_text = x0, name_string
        if passing and not clear(x0, x0 + text_width(name_string)):
            placed = False
            texts = [name_string] if short == name_string else [name_string, short]
            if clear(x0, x0 + text_width(short)):
                name_text, placed = short, True          # without the layer number it ends before the box
            if not placed:
                for _, box_right in passing:             # right of a box, whole
                    start = box_right + 5
                    for candidate in texts:
                        if start + text_width(candidate) <= limit and clear(start, start + text_width(candidate)):
                            name_x, name_text, placed = start, candidate, True
                            break
                    if placed:
                        break
            if not placed:
                before = passing[0][0] - 4 - x0
                after_start = passing[-1][1] + 5
                if before >= 4 * LABEL_CHAR_WIDTH:        # shortened, before the first box
                    name_text = fit_text(short, before)
                elif limit - after_start >= 3 * LABEL_CHAR_WIDTH:    # shortened, right of the last box
                    name_x, name_text = after_start, fit_text(short, limit - after_start)
        setPen(penBlack)
        drawText_left(name_x, flipy(ymetal), wmetal - (name_x - x0), text_h, name_string if name_x == x0 and name_text == name_string else name_text,
                      clip=(name_x == x0 and name_text == name_string))
        if label_string:
            right = xmetal + wmetal - 10
            label_w = text_width(label_string)
            name_end = name_x + text_width(name_text)
            setPen(penGray)
            if not passing or clear(right - label_w, right):
                if not passing or right - label_w > name_end + 6:
                    drawText_right(xmetal, flipy(ymetal), wmetal - 10, text_h, label_string)
            else:
                # left of the box it would lie under, if there is room after the name; else left out
                for box_left, _ in reversed(passing):
                    end = box_left - 5
                    if end < right and end - label_w > name_end + 6 and clear(end - label_w, end):
                        drawText_right(xmetal, flipy(ymetal), end - xmetal, text_h, label_string)
                        break

    return draw_calls, interactive_entries


def compute_topology_overview_layout(dielectrics_list, materials_list, width, height,
                                      dielectric_color_fn, dielectric_label_fn):
    """Pure layout computation for the "topology overview" sketch: the shared/interposer
    dielectrics drawn as one full-width slab stack, with each detected chiplet's own
    dielectrics drawn as an equal-width column placed side by side on top of it - a
    NOT-to-GDS-scale sketch of "small chiplets sitting side by side on a shared dielectric
    base". Deliberately limited to dielectric blocks only (no metal/via boxes, no
    z-interpolation) - see compute_stackup_layout() for that fuller, more fragile rendering
    this is a simplified sibling of, not a variant of.

    Only meaningful for a stackup with 2+ detected chiplets (dielectrics_list.chiplet_groups.
    chiplets) - returns ([], []) otherwise, so a caller that forgets to gate on chiplet count
    gets an empty scene rather than a crash. Real gating is in the UI (see VectorWidget.
    set_topology_mode() / StackupPreviewWindow's topology toggle, which only becomes visible
    at the same 2+ chiplets threshold ChipletSwitcher already uses).

    Returns (draw_calls, interactive_entries) - same contract as compute_stackup_layout()/
    render_stackup_layout(), so this is a drop-in alternative source of draw_calls for
    StackupBackgroundItem, and interactive_entries follow the same {"kind": "dielectric",
    "key", "rect", "ref", "tooltip", "chiplet_id"} shape (kind is always "dielectric" here -
    there is no "layer" kind in this mode) so InteractiveRegionItem/VectorWidget's existing
    click/hover/selection machinery works unchanged.
    """
    chiplet_groups = getattr(dielectrics_list, "chiplet_groups", None)
    if chiplet_groups is None or len(chiplet_groups.chiplets) < 2:
        return [], []

    draw_calls = []
    interactive_entries = []

    # same draw-call-recorder-closure pattern as compute_stackup_layout() (setPen/setBrush/
    # drawRect/drawLine/flipy), duplicated locally rather than factored into a shared helper -
    # keeps compute_stackup_layout() completely untouched, zero regression risk there
    def flipy(y):
        return height - y

    def setPen(pen):
        draw_calls.append(("setPen", (pen,)))

    def setBrush(brush):
        draw_calls.append(("setBrush", (brush,)))

    def drawRect(x, y, w, h):
        draw_calls.append(("drawRect", (x, y, w, h)))

    def drawLine(x1, y1, x2, y2):
        draw_calls.append(("drawLine", (x1, y1, x2, y2)))

    def drawText_center(x, y, w, h, text):
        rect = QRect(int(x), int(y - h), int(w), int(h))
        draw_calls.append(("drawText", (rect, Qt.AlignVCenter | Qt.AlignHCenter, text)))

    penBlack = QPen(Qt.black, 1)
    penDivider = QPen(QColor(134, 132, 130), 1, Qt.DashLine)

    def dielectric_color(dielectric):
        material = materials_list.get_by_name(dielectric.material)
        return dielectric_color_fn(material) if material is not None else INVALID_MATERIAL_COLOR

    # purely cosmetic pseudo-3D extrusion: a right-side face (darker shade) on every slab,
    # and a top face (lighter shade) only on the topmost slab of each "tower" (an
    # interposer stack or one chiplet column) - a top face on every slab would just get
    # overdrawn by the slab stacked directly above it, since there's no gap there to show
    # it in; the right-side face has no such conflict since nothing else is drawn to the
    # right of a slab within its own tower. DEPTH is in pixels, not model units - purely a
    # fixed visual bevel size regardless of zoom/window size.
    DEPTH = 6

    def draw_side_face(x, y, w, h, color):
        top, bottom = (y, y + h) if h >= 0 else (y + h, y)
        right = x + w
        face = QPolygonF([
            QPointF(right, top), QPointF(right, bottom),
            QPointF(right + DEPTH, bottom - DEPTH), QPointF(right + DEPTH, top - DEPTH),
        ])
        setPen(penBlack)
        setBrush(QBrush(color.darker(130)))
        draw_calls.append(("drawPolygon", (face,)))

    def draw_top_face(x, y, w, h, color):
        top = y if h >= 0 else y + h
        face = QPolygonF([
            QPointF(x, top), QPointF(x + w, top),
            QPointF(x + w + DEPTH, top - DEPTH), QPointF(x + DEPTH, top - DEPTH),
        ])
        setPen(penBlack)
        setBrush(QBrush(color.lighter(130)))
        draw_calls.append(("drawPolygon", (face,)))

    interposer = sorted(chiplet_groups.interposer_dielectrics, key=lambda d: d.zmin)
    chiplets = chiplet_groups.chiplets

    xmin = width * 0.02
    xmax = width * 0.98 - DEPTH  # leave room for the side-face extrusion on the right edge
    w_total = xmax - xmin
    n_chiplets = len(chiplets)
    gutter = width * 0.035  # a bit more breathing room between chiplets on the carrier
    col_w = (w_total - gutter * (n_chiplets - 1)) / n_chiplets

    # HEADER_HEIGHT is reserved *above* ymax for the chiplet column header labels (drawn
    # below), not squeezed into the top margin - the header band needs real budget of its
    # own, or it clips against the scene's own top edge (y=0) at typical preview window
    # heights, since the margin alone is only ~2.5% of height. DEPTH is reserved on top of
    # that so each column's top-face extrusion has room too, above the columns but below
    # the header text (see the header draw call below, shifted up by DEPTH to clear it).
    HEADER_HEIGHT = 20
    ymin = height * 0.025
    ymax = height * 0.975 - HEADER_HEIGHT - DEPTH

    # schematic sizing: unlike compute_stackup_layout()'s "1 part per metal level" rule
    # (parts = max(1, metals_count), setup_common.py:1373), no metals are drawn here at all,
    # so every dielectric simply gets 1 part
    base_parts = max(1, len(interposer))
    chiplet_parts = max(1, max(len(chiplet.dielectrics) for chiplet in chiplets))
    total_parts = base_parts + chiplet_parts
    part_height = (ymax - ymin) / total_parts
    base_height = part_height * base_parts
    # every chiplet's column gets the SAME total height (driven by whichever chiplet has the
    # most dielectrics), so all columns reach the same top y and visually "sit side by side" -
    # a chiplet with fewer dielectrics gets a few taller slabs instead of a shorter column
    column_height = part_height * chiplet_parts

    # draw interposer slabs bottom-up, full width - every slab gets a side-face extrusion,
    # but only the topmost one also gets a top face (a lower slab's "top" is immediately
    # covered by the slab stacked on it, so there's no gap there to show one in)
    y = ymin
    for i, dielectric in enumerate(interposer):
        color = dielectric_color(dielectric)
        draw_side_face(xmin, flipy(y), w_total, -part_height, color)
        setPen(penBlack)
        setBrush(color)
        drawRect(xmin, flipy(y), w_total, -part_height)
        if i == len(interposer) - 1:
            draw_top_face(xmin, flipy(y), w_total, -part_height, color)
        interactive_entries.append({
            "kind": "dielectric",
            "key": dielectric.name,
            "rect": QRectF(xmin, flipy(y), w_total, -part_height).normalized(),
            "ref": dielectric,
            "tooltip": _build_dielectric_tooltip(dielectric),
            "chiplet_id": None,
        })
        drawText_center(xmin + 5, flipy(y), w_total - 10, part_height, dielectric.name)
        y += part_height

    setPen(penDivider)
    drawLine(xmin, flipy(y), xmax, flipy(y))

    # draw each chiplet's column, side by side, starting where the interposer stack ends
    for i, chiplet in enumerate(chiplets):
        x = xmin + i * (col_w + gutter)
        chip_dielectrics = sorted(chiplet.dielectrics, key=lambda d: d.zmin)
        col_part_height = column_height / len(chip_dielectrics)

        setPen(penBlack)
        # shifted up by DEPTH so the topmost slab's top-face extrusion (drawn below)
        # doesn't overlap the label text
        drawText_center(x, flipy(y + column_height) - DEPTH, col_w, HEADER_HEIGHT, chiplet.id)

        cy = y
        for j, dielectric in enumerate(chip_dielectrics):
            color = dielectric_color(dielectric)
            draw_side_face(x, flipy(cy), col_w, -col_part_height, color)
            setPen(penBlack)
            setBrush(color)
            drawRect(x, flipy(cy), col_w, -col_part_height)
            if j == len(chip_dielectrics) - 1:
                draw_top_face(x, flipy(cy), col_w, -col_part_height, color)
            interactive_entries.append({
                "kind": "dielectric",
                "key": dielectric.name,
                "rect": QRectF(x, flipy(cy), col_w, -col_part_height).normalized(),
                "ref": dielectric,
                "tooltip": _build_dielectric_tooltip(dielectric),
                "chiplet_id": chiplet.id,
            })
            # narrow columns have no room for the wide slab's left-name/right-material
            # two-sided label - centered name only, material stays available via tooltip
            drawText_center(x + 2, flipy(cy), col_w - 4, col_part_height, dielectric.name)
            cy += col_part_height

    return draw_calls, interactive_entries


def render_stackup_layout(draw_calls, painter, width, height):
    """Replays draw_calls (from compute_stackup_layout()) onto painter - the exact
    same QPainter calls the previous paintEvent()-based VectorWidget made directly."""
    painter.fillRect(QRectF(0, 0, width, height), Qt.white)
    painter.setRenderHint(QPainter.Antialiasing)
    for method_name, args in draw_calls:
        getattr(painter, method_name)(*args)


class StackupBackgroundItem(QGraphicsItem):
    """Renders the stackup cross-section preview's static visuals (dielectric slabs,
    metal/via boxes, labels, connector lines) by replaying draw_calls captured by
    compute_stackup_layout(). Kept separate from InteractiveRegionItem so hover/
    selection support never has to re-derive any of that layout math.
    """

    def __init__(self, draw_calls, width, height):
        super().__init__()
        self._draw_calls = draw_calls
        self._width = width
        self._height = height
        self.setZValue(-1)  # stay behind the interactive overlay items

    def boundingRect(self):
        return QRectF(0, 0, self._width, self._height)

    def paint(self, painter, option, widget=None):
        render_stackup_layout(self._draw_calls, painter, self._width, self._height)


class InteractiveRegionItem(QGraphicsRectItem):
    """Transparent overlay for one dielectric slab / metal / via box: gives it a
    click-triggered info flyout and native click-to-select highlighting, without
    StackupBackgroundItem's rendering having to know anything about interactivity.

    The info flyout is shown explicitly from mousePressEvent() (QToolTip.showText()),
    not via setToolTip() - setToolTip() would make Qt show it automatically on mere
    hover, which is deliberately not wanted here: the flyout should only appear when
    a shape is actually clicked.
    """

    _HIGHLIGHT_PEN = QPen(QColor(255, 140, 0), 3)
    # a dielectric whose resolved z-range overlaps another same-scope dielectric (see
    # dielectric_layers_list.find_z_overlap_pairs()) - distinct red/dashed vs. the orange/
    # solid selection highlight so both are visually distinguishable if a slab is both
    # selected and overlapping at once. Always drawn (not just on hover/click), unlike the
    # selection highlight - this needs to be visible without the user doing anything, since
    # it's the primary, contextual signal for what would otherwise only be a status-bar line
    _OVERLAP_PEN = QPen(QColor(220, 0, 0), 2, Qt.DashLine)

    def __init__(self, rect, kind, key, ref, tooltip, chiplet_id=None, has_overlap=False):
        super().__init__(rect)
        self.setPen(Qt.NoPen)
        self.setBrush(Qt.NoBrush)
        self.setFlag(QGraphicsItem.ItemIsSelectable, True)
        self.info_text = tooltip
        self.kind = kind          # "dielectric" or "layer"
        self.key = key            # element Name, matching row_elements lookup in the editor
        self.ref = ref            # dielectric_layer or metal_layer instance
        # None (interposer) or the active chiplet's id - only used to build VectorWidget's
        # _item_lookup compound key (see _rebuild_scene()), not part of the external
        # elementSelected/select_element(kind, name) contract, which stays plain-name
        self.chiplet_id = chiplet_id
        self.has_overlap = has_overlap

    def paint(self, painter, option, widget=None):
        # unselected/non-overlapping: draw nothing, StackupBackgroundItem already drew the
        # real colors/labels underneath.
        if self.has_overlap:
            painter.setPen(self._OVERLAP_PEN)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.rect())
        # Selected: a highlight outline instead of Qt's default dashed selection rectangle,
        # which would look wrong here - drawn last/on top so it stays visually dominant.
        if self.isSelected():
            painter.setPen(self._HIGHLIGHT_PEN)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.rect())

    def mousePressEvent(self, event):
        # just record pre-click state here; deciding to deselect has to wait
        # until mouseReleaseEvent (see below) - QGraphicsScene re-selects a
        # lone already-selected item on release (to support dragging a multi-
        # selection), which would silently undo a deselect made here on press
        self._was_selected_before_press = self.isSelected()
        super().mousePressEvent(event)  # keeps native click-to-select behavior

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if getattr(self, "_was_selected_before_press", False) and self.isSelected():
            # clicking (press+release) an already-selected shape deselects it,
            # instead of Qt's default of leaving a lone selected item selected
            # - matches Layout Preview's legend row click-to-toggle behavior
            self.setSelected(False)
        if self.isSelected() and self.info_text:
            QToolTip.showText(event.screenPos(), self.info_text)


class VectorWidget(QGraphicsView):
    """This widget draws the stackup preview, and supports hovering a shape for a
    tooltip and clicking a shape to select it (see elementSelected/select_element).

    The color/label logic for dielectrics and metals is genuinely different
    between setupEM (permittivity/sheet resistance) and setupThermal
    (thermal conductivity), so those bits are injected as callables instead
    of being hardcoded here:

        dielectric_color_fn(material) -> QColor
        dielectric_label_fn(dielectric, material) -> str
        metal_label_fn(metal, material, is_sheet) -> str
        via_label_suffix_fn(metal, material) -> str
        metal_color_fn(material) -> QColor | None (None = use the default
            hardcoded type-based color - setupEM/stackupEditor's standalone
            stand-in both return None; only setupThermal overrides this)
    """

    # emitted when a shape is clicked/selected in the preview: (kind, key), where
    # kind is "dielectric" or "layer" and key is the element's Name
    elementSelected = Signal(str, str)

    def __init__(self, materials_list, dielectrics_list, metals_list,
                 dielectric_color_fn, dielectric_label_fn,
                 metal_label_fn, via_label_suffix_fn, metal_color_fn):
        super().__init__()
        self.materials_list = materials_list
        self.dielectrics_list = dielectrics_list
        self.metals_list = metals_list
        self.dielectric_color_fn = dielectric_color_fn
        self.dielectric_label_fn = dielectric_label_fn
        self.metal_label_fn = metal_label_fn
        self.via_label_suffix_fn = via_label_suffix_fn
        self.metal_color_fn = metal_color_fn

        self.setRenderHint(QPainter.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        # StrongFocus (not the QGraphicsView default of NoFocus/ClickFocus ambiguity
        # across styles) so a click into the view reliably grabs keyboard focus - needed
        # for keyPressEvent()'s Left/Right chiplet-switching below to ever fire
        self.setFocusPolicy(Qt.StrongFocus)

        self._item_lookup = {}         # (kind, chiplet_id, key) -> InteractiveRegionItem
        self._item_by_kind_name = {}   # (kind, key) -> InteractiveRegionItem, for select_element()
        # which chiplet to show, for a stackup with more than one detected (see
        # compute_stackup_layout()'s active_chiplet_id) - None means "let
        # compute_stackup_layout() pick the first one", not "no chiplets"; irrelevant
        # (ignored) for an ordinary, non-chiplet stackup
        self._active_chiplet_id = None
        # True shows the simplified "topology overview" sketch (compute_topology_overview_
        # layout()) instead of the normal detailed cross-section (compute_stackup_layout())
        # - see set_topology_mode()
        self._topology_mode = False
        # True only while _rebuild_scene() is restoring a previous selection
        # programmatically (see below) - distinguishes that from a genuine user click, so
        # _on_scene_selection_changed()'s "clicking a chiplet in topology mode switches to
        # it" behavior doesn't misfire just because a chiplet-owned item happened to carry
        # its selection over into a freshly-entered topology view
        self._restoring_selection = False
        # True while the drawing no longer matches the data being edited (e.g. the
        # Stackup Editor's file is invalid and the last good drawing is kept) - see
        # set_stale()/drawForeground()
        self._stale = False
        # set via set_chiplet_switcher() by whoever constructs this widget, once its
        # own ChipletSwitcher exists too - lets Left/Right (see keyPressEvent below)
        # drive the same single source of truth (the switcher's combo index) as
        # clicking the combo directly does, instead of a second, separately-tracked
        # "current chiplet" that could drift out of sync with the combo's own display
        self._chiplet_switcher = None
        scene = QGraphicsScene(self)
        self.setScene(scene)
        scene.selectionChanged.connect(self._on_scene_selection_changed)

        self._rebuild_scene()

    def refresh(self, materials_list, dielectrics_list, metals_list):
        """Replaces the stackup data and rebuilds the scene - the refresh entry point
        used by the editor every time the underlying XML changes (replaces the old
        "mutate materials_list/dielectrics_list/metals_list then call .update()"
        pattern, since there's no per-shape geometry to mutate in place anymore).
        """
        self.materials_list = materials_list
        self.dielectrics_list = dielectrics_list
        self.metals_list = metals_list
        self._rebuild_scene()

    def set_active_chiplet(self, chiplet_id):
        """Switches which chiplet is shown (called by a ChipletSwitcher combo box) and
        rebuilds the scene. A no-op-safe call on a stackup with 0 or 1 chiplets - it just
        gets ignored by compute_stackup_layout(), same as any other chiplet_id would be
        for such a file.
        """
        self._active_chiplet_id = chiplet_id
        self._rebuild_scene()

    def set_chiplet_switcher(self, chiplet_switcher):
        """Links this widget to its ChipletSwitcher combo box, so Left/Right (see
        keyPressEvent()) can step it - called once by whichever window constructs both
        (see PopUpWindow/StackupEditorWindow), right after building the switcher itself
        with this widget's set_active_chiplet as its callback.
        """
        self._chiplet_switcher = chiplet_switcher

    def set_topology_mode(self, enabled):
        """Switches between the normal cross-section preview and the "topology overview"
        sketch (see compute_topology_overview_layout()) and rebuilds the scene - called by
        ChipletSwitcher when its "Topology Overview" entry (always item 0) is selected/
        deselected.
        """
        self._topology_mode = bool(enabled)
        self._rebuild_scene()

    def set_stale(self, stale):
        """Marks the drawing as out of date (True) or current (False). A stale
        drawing stays visible but is dimmed and struck through by a thin red
        diagonal line, so it isn't mistaken for the current state - used by the
        Stackup Editor while its file is invalid and only the last good drawing
        can be shown.
        """
        stale = bool(stale)
        if stale != self._stale:
            self._stale = stale
            self.viewport().update()

    def drawForeground(self, painter, rect):
        super().drawForeground(painter, rect)
        if not self._stale:
            return
        # drawn here rather than as a scene item: _rebuild_scene() clears the
        # scene on every resize/chiplet switch, the view's foreground survives it.
        # Viewport coordinates, so the line always spans the whole visible pane.
        painter.save()
        painter.resetTransform()
        viewport_rect = self.viewport().rect()
        painter.fillRect(viewport_rect, QColor(255, 255, 255, 120))
        pen = QPen(QColor(210, 0, 0))
        pen.setWidthF(2)
        painter.setPen(pen)
        painter.drawLine(QPointF(viewport_rect.left(), viewport_rect.bottom()),
                         QPointF(viewport_rect.right(), viewport_rect.top()))
        painter.restore()

    def keyPressEvent(self, event):
        if self._chiplet_switcher is not None and event.key() in (Qt.Key_Left, Qt.Key_Right):
            # steps through the switcher's combo - "Topology Overview" plus every real
            # chiplet, in that order - as one unified list
            self._chiplet_switcher.step(-1 if event.key() == Qt.Key_Left else 1)
            event.accept()
            return
        super().keyPressEvent(event)

    def _rebuild_scene(self):
        # keep whatever was selected (by identity of (kind, chiplet_id, key), not by
        # item, since every item is recreated below) selected across the rebuild, so an
        # edit to the currently-selected layer doesn't make its preview highlight
        # vanish. Using the chiplet_id-qualified triple (not just (kind, key)) means a
        # selection made in one chiplet is deliberately NOT restored after switching to
        # a different chiplet - even if both happen to have a same-named element -
        # since re-selecting "the same name in a different, unrelated chiplet" would be
        # surprising, not helpful.
        previously_selected = self._selected_key()

        # compute_stackup_layout() is computed directly against the viewport's actual
        # pixel size (matching what the old paintEvent()-based widget did with
        # self.width()/self.height()), not a fixed logical canvas scaled to fit via
        # fitInView() - text is drawn at a plain, unscaled font size, and scaling a
        # smaller fixed canvas up/down to fit the actual (usually smaller) preview
        # window would have shrunk that text along with the boxes. Rebuilding the
        # layout on every resize (see resizeEvent below) costs a bit more than just
        # re-scaling a cached scene, but keeps text legible at any window size.
        width = max(self.viewport().width(), 1)
        height = max(self.viewport().height(), 1)

        scene = self.scene()
        scene.clear()
        self._item_lookup = {}
        self._item_by_kind_name = {}

        if self._topology_mode:
            draw_calls, interactive_entries = compute_topology_overview_layout(
                self.dielectrics_list, self.materials_list, width, height,
                self.dielectric_color_fn, self.dielectric_label_fn)
        else:
            draw_calls, interactive_entries = compute_stackup_layout(
                self.materials_list, self.dielectrics_list, self.metals_list,
                width, height,
                self.dielectric_color_fn, self.dielectric_label_fn,
                self.metal_label_fn, self.via_label_suffix_fn, self.metal_color_fn,
                active_chiplet_id=self._active_chiplet_id)

        scene.addItem(StackupBackgroundItem(draw_calls, width, height))

        for entry in interactive_entries:
            item = InteractiveRegionItem(entry["rect"], entry["kind"], entry["key"],
                                          entry["ref"], entry["tooltip"], entry["chiplet_id"],
                                          has_overlap=entry.get("has_overlap", False))
            scene.addItem(item)
            self._item_lookup[(entry["kind"], entry["chiplet_id"], entry["key"])] = item
            self._item_by_kind_name[(entry["kind"], entry["key"])] = item

        scene.setSceneRect(0, 0, width, height)

        if previously_selected is not None and previously_selected in self._item_lookup:
            self._restoring_selection = True
            try:
                self._item_lookup[previously_selected].setSelected(True)
            finally:
                self._restoring_selection = False

    def _selected_key(self):
        for triple, item in self._item_lookup.items():
            if item.isSelected():
                return triple
        return None

    def _on_scene_selection_changed(self):
        selected = self.scene().selectedItems()
        if not selected:
            # clicking empty background clears selection - dismiss any flyout left
            # showing from the previously-selected shape rather than stranding it
            QToolTip.hideText()
            # emit the "nothing selected" sentinel too, so listeners outside this
            # editor (e.g. Layout Preview's cross-window highlight) can tell a
            # clear apart from "no signal yet" - existing consumers of a real
            # (kind, key) pair already no-op safely on empty strings
            self.elementSelected.emit("", "")
            return
        item = selected[0]
        kind, key, chiplet_id = item.kind, item.key, item.chiplet_id
        if self._restoring_selection:
            # _rebuild_scene() is merely restoring whatever was already selected before
            # the rebuild - not a fresh user click - so this must not re-fire
            # elementSelected: a listener like StackupEditorWindow._on_preview_element_
            # selected() switches the editor's active tab to Dielectrics/Layers on every
            # emission, which would otherwise happen after *any* unrelated edit anywhere
            # in the editor (e.g. adding a Variable) as long as some shape was ever
            # selected in the preview earlier - yanking the user back out of whichever
            # tab they're actually working in. Nor does it qualify for the topology-mode
            # click-switch behavior below, for the same reason.
            return
        if (self._topology_mode and chiplet_id is not None
                and self._chiplet_switcher is not None):
            # clicking a chiplet's own slab in the topology overview switches straight to
            # that chiplet's detail view (dropdown included), instead of just selecting it
            # in place (the _restoring_selection case above already excludes a
            # programmatic selection-carryover from triggering this - e.g. a chiplet-owned
            # item selected just before switching into topology mode, and also present
            # there, would otherwise immediately bounce back out of the topology view the
            # user just chose). Deferred via QTimer.singleShot(0, ...): this handler is running
            # from inside the very item/scene the switch is about to tear down (switching
            # mode rebuilds the scene), so acting immediately would touch already-deleted
            # Qt objects once control returns to InteractiveRegionItem.mouseReleaseEvent()'s
            # own remaining code. elementSelected still ends up emitted for cross-window
            # sync (e.g. Layout Preview) once the deferred re-select below runs, via the
            # normal (non-topology) path this same handler takes for that new selection.
            QTimer.singleShot(0, self._deferred_switch_to_chiplet(chiplet_id, kind, key))
            return
        self.elementSelected.emit(kind, key)

    def _deferred_switch_to_chiplet(self, chiplet_id, kind, key):
        """Returns a zero-arg callable for QTimer.singleShot(0, ...) (see
        _on_scene_selection_changed()): switches out of topology mode into chiplet_id's
        detail view via the ChipletSwitcher (so its combo reflects the change too), then
        re-selects the same (kind, key) element there, carrying the highlight across the
        mode switch. No-ops safely if this widget was destroyed (window closed) before the
        deferred call fires.
        """
        def run():
            if not shiboken6.isValid(self):
                return
            self._chiplet_switcher.set_current_chiplet(chiplet_id)
            self.select_element(kind, key)
        return run

    def select_element(self, kind, name):
        """Selects/highlights the shape for (kind, name) - kind is "dielectric" or
        "layer". Called by the editor when a table row is selected, to keep the
        preview in sync with the table (also reached from a cross-window click in the
        Layout Preview - see _forward_stackup_selection_to_layout_preview()'s reverse
        direction). A no-op if that shape is already the sole selection, so this
        doesn't bounce back into elementSelected/the editor's own selection-changed
        handling.

        The Dielectrics/Layers tables list every element in the file regardless of
        chiplet, so (kind, name) may refer to an element that belongs to a chiplet
        other than the one currently shown - in that case, switch to the chiplet that
        actually contains it first (via the attached ChipletSwitcher, so its combo box
        stays the single source of truth - see ChipletSwitcher.set_current_chiplet()),
        then select it there.
        """
        item = self._item_by_kind_name.get((kind, name))
        if item is None:
            owning_chiplet_id = self._find_owning_chiplet_id(kind, name)
            if owning_chiplet_id is not None and owning_chiplet_id != self._active_chiplet_id:
                if self._chiplet_switcher is not None:
                    self._chiplet_switcher.set_current_chiplet(owning_chiplet_id)
                else:
                    self.set_active_chiplet(owning_chiplet_id)
                item = self._item_by_kind_name.get((kind, name))
        if self.scene().selectedItems() == ([item] if item is not None else []):
            return
        self.scene().clearSelection()
        if item is not None:
            item.setSelected(True)

    def _find_owning_chiplet_id(self, kind, name):
        """Which chiplet's subtree (kind, name) belongs to, or None if it's an
        interposer element (always shown, no switch needed) or doesn't exist at all -
        used by select_element() to jump to the right chiplet before selecting.
        """
        chiplet_groups = getattr(self.dielectrics_list, "chiplet_groups", None)
        if chiplet_groups is None:
            return None
        attr = "dielectrics" if kind == "dielectric" else "layers"
        for chiplet in chiplet_groups.chiplets:
            if any(element.name == name for element in getattr(chiplet, attr)):
                return chiplet.id
        return None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._rebuild_scene()


class ChipletSwitcher(QWidget):
    """Combo box + "Chiplet N of M" label for picking which chiplet a Stackup Preview
    shows in detail, for a stackup where dielectric_layers_list.detect_chiplet_groups()
    found more than one chiplet sharing a common interposer base (see
    util_stackup_reader.py). "Topology Overview" (see compute_topology_overview_layout())
    is listed as the combo's first entry, alongside the real chiplets, rather than as a
    separate control - selecting it shows every chiplet at once instead of one in detail.
    Hidden entirely (never even shown) when there are 0 or 1 chiplet groups, since neither
    per-chiplet detail switching nor a topology overview is meaningful then - same "only
    offer a picker when there's a real choice" convention as field_viewer.py's Result File
    combo.
    """

    TOPOLOGY_LABEL = "Topology Overview"
    # unique per-class sentinel (not a chiplet id, which is always a real dielectric name)
    # marking "Topology Overview is/was the selection" - see set_groups()
    _TOPOLOGY = object()

    def __init__(self, on_chiplet_changed, on_topology_changed):
        """Args:
            on_chiplet_changed (callable): called with a chiplet id (str) whenever a real
              chiplet is selected - wire this straight to a VectorWidget's
              set_active_chiplet().
            on_topology_changed (callable): called with True when "Topology Overview" is
              selected, and False whenever switching away from it to a real chiplet - wire
              this straight to a VectorWidget's set_topology_mode().
        """
        super().__init__()
        self._on_chiplet_changed = on_chiplet_changed
        self._on_topology_changed = on_topology_changed
        self._chiplet_ids = []  # real chiplet ids only - combo index 0 is always Topology
                                 # Overview, so combo index i>=1 maps to _chiplet_ids[i-1]

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel("")
        layout.addWidget(self.label)
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self._on_index_changed)
        layout.addWidget(self.combo, 1)
        self.setVisible(False)

    def set_groups(self, groups):
        """Call whenever the stackup is (re)loaded - groups is a stackup's
        dielectrics_list.chiplet_groups (may be None, or have zero/one chiplets, in which
        case this stays/becomes hidden and does nothing else).

        In the Stackup Editor this runs after every single edit (see _refresh_preview()),
        not just an actual file (re)load - so it keeps showing whichever selection was
        already active - a chiplet by id, or Topology Overview - if it's still valid in the
        new grouping, rather than always snapping back to the first chiplet and disorienting
        the user mid-edit. A genuinely fresh start (no previous selection at all - opening/
        creating a multi-chiplet file for the first time in this widget) instead leads with
        Topology Overview, so the viewer sees the whole picture before drilling into any one
        chiplet. Falls back to the first real chiplet (not Topology Overview) when the
        previously-active chiplet no longer exists (e.g. renamed/removed), or when Topology
        Overview was active but chiplets just dropped below 2 (no longer a meaningful choice
        - matches Topology Overview effectively "closing" the same way this whole combo
        already hides itself in that case).
        """
        chiplets = groups.chiplets if groups is not None else []
        new_ids = [chiplet.id for chiplet in chiplets]

        old_index = self.combo.currentIndex()
        if self._chiplet_ids and old_index == 0:
            previous = self._TOPOLOGY
        elif self._chiplet_ids and 1 <= old_index <= len(self._chiplet_ids):
            previous = self._chiplet_ids[old_index - 1]
        else:
            previous = None

        self._chiplet_ids = new_ids

        if previous is self._TOPOLOGY and len(self._chiplet_ids) >= 2:
            index = 0
        elif previous in self._chiplet_ids:
            index = self._chiplet_ids.index(previous) + 1
        elif previous is None and len(self._chiplet_ids) >= 2:
            # a genuinely fresh start (no previous selection at all - e.g. this file was
            # just opened/created) leads with Topology Overview, so the viewer sees the
            # whole multi-chiplet picture before drilling into any one chiplet's detail.
            # Deliberately distinct from the next branch below: a previous selection that
            # existed but became invalid mid-edit (e.g. the active chiplet was just
            # renamed/removed) still falls back to a real chiplet, not Topology Overview -
            # jumping to a whole different view mode as a side effect of an unrelated edit
            # would be more surprising than helpful there.
            index = 0
        else:
            index = 1 if self._chiplet_ids else 0

        # setCurrentIndex() is also kept inside the signals-blocked region (not just
        # clear()/addItems()) - whether it actually changes anything is unpredictable
        # (Qt only emits when the resulting index differs from whatever clear()/
        # addItems() already left it at), so relying on it to reach _on_index_changed()
        # would sometimes fire the update and sometimes silently not; the explicit calls
        # below every time this method runs are the one reliable path instead.
        self.combo.blockSignals(True)
        self.combo.clear()
        if self._chiplet_ids:
            self.combo.addItem(self.TOPOLOGY_LABEL)
            self.combo.addItems(self._chiplet_ids)
            self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)

        self.setVisible(len(chiplets) > 1)
        if chiplets:
            self._update_label(index, len(chiplets))
            self._fire(index)
        elif previous is self._TOPOLOGY:
            # no chiplets left at all (not just fewer than 2) - there's no real chiplet
            # entry left to fire _fire() with, but we still owe VectorWidget an explicit
            # exit from Topology Overview, or it would stay stuck showing a sketch for a
            # chiplet grouping that no longer exists
            self._on_topology_changed(False)

    def _on_index_changed(self, index):
        if index < 0 or index > len(self._chiplet_ids):
            return
        self._update_label(index, len(self._chiplet_ids))
        self._fire(index)

    def _fire(self, index):
        if index == 0:
            self._on_topology_changed(True)
        else:
            self._on_topology_changed(False)
            self._on_chiplet_changed(self._chiplet_ids[index - 1])

    def _update_label(self, index, total):
        if index == 0:
            self.label.setText(f"{self.TOPOLOGY_LABEL} ({total} chiplets):")
        else:
            self.label.setText(f"Chiplet {index} of {total}:")

    def step(self, direction):
        """Moves the combo box by one entry (Topology Overview counts as one), wrapping
        around at either end - called by VectorWidget.keyPressEvent() for Left(-1)/
        Right(+1). Goes through setCurrentIndex() (not a direct call to the on_*_changed
        callbacks), so this stays the single source of truth: the combo's own display
        always matches what's actually shown, however the switch was triggered. A no-op
        with 0-1 chiplets, same as the combo being hidden then.
        """
        if len(self._chiplet_ids) < 2:
            return
        total_items = len(self._chiplet_ids) + 1  # +1 for the Topology Overview entry
        new_index = (self.combo.currentIndex() + direction) % total_items
        self.combo.setCurrentIndex(new_index)

    def set_current_chiplet(self, chiplet_id):
        """Programmatically switches to a specific real chiplet by id (never to Topology
        Overview) - called by VectorWidget.select_element() when a selection made
        elsewhere (a table row, or a cross-window click from the Layout Preview) refers to
        an element that isn't part of the currently active chiplet, or is part of one while
        Topology Overview is active. Goes through setCurrentIndex(), same
        single-source-of-truth reasoning as step(). A no-op if chiplet_id isn't a currently
        known chiplet.
        """
        if chiplet_id not in self._chiplet_ids:
            return
        self.combo.setCurrentIndex(self._chiplet_ids.index(chiplet_id) + 1)


# the 4 sides of gds2palace's settings['margin'] list. No z sides: the stackup
# sets the z range of the dielectrics.
MARGIN_SIDES = ("xmin", "xmax", "ymin", "ymax")

# messages of Qt's platform layer in a child process's output (snp2le's window on Wayland, gmsh's), not the tool's:
# harmless, and many of them, so they stay out of the log
QT_PLATFORM_NOISE = ("QtWaylandClient::QWaylandTextInputv3", "This plugin does not support propagateSizeHints()")


def is_qt_platform_noise(line):
    return any(text in line for text in QT_PLATFORM_NOISE)


def as_side_values(value, count=6):
    """Normalize a saved per-side value (boundary, air_around, margin) to a list
    of count strings, or None if it's a single value. A native .simcfg stores a
    list, a .py import a tuple, or the raw text if it couldn't be resolved."""
    if isinstance(value, str):
        value = [v.strip().strip("'\"") for v in value.strip("[]() ").split(",")]
    if isinstance(value, (list, tuple)) and len(value) == count:
        return [str(v).strip() for v in value]
    return None


def format_number_text(value):
    """Plain text for a float: 200.0 -> "200", 12.5 -> "12.5"."""
    value = float(value)
    return str(int(value)) if value.is_integer() else str(value)


def most_common_value(values, preferred_order=()):
    """Most frequent entry of values. On a tie, the first one in
    preferred_order, else the first one in values."""
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    best = max(counts.values())
    tied = [v for v in counts if counts[v] == best]
    for v in preferred_order:
        if v in tied:
            return v
    return tied[0]


def margin_from_saved(value):
    """Split a saved settings['margin'] into the text of the margin field and the
    sides that differ from it ({side: float}). The most common value of a list
    becomes the field's text. Text that isn't 4 numbers (e.g. a variable in a
    script) stays as it is in the field."""
    values = as_side_values(value, len(MARGIN_SIDES))
    if values is None:
        return str(value), {}
    try:
        values = [float(v) for v in values]
    except ValueError:
        return str(value), {}
    default = most_common_value(values)
    return format_number_text(default), {side: v for side, v in zip(MARGIN_SIDES, values) if v != default}


def margin_to_saved(default, overrides):
    """settings['margin'] from the margin field's value and {side: value}: a single
    value unless some side differs, then a list [xmin, xmax, ymin, ymax]."""
    values = [overrides.get(side, default) for side in MARGIN_SIDES]
    return default if len(set(values)) == 1 else values


class MarginSidesDialog(QDialog):
    """Popup editor for the dielectric oversize per side, opened from setupThermal's
    "Advanced..." button (setupEM has it as a column of its box sides dialog).
    Blank uses the default from the tab. overrides: {side: value}."""

    def __init__(self, parent, default_text, current_overrides):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Dielectric Oversize per Side")
        self.setModal(True)

        try:
            self._default = float(default_text)
        except ValueError:
            self._default = None
        self._result = {}

        layout = QVBoxLayout()
        layout.addWidget(QLabel("Override the dielectric oversize for single sides\n"
                                "(blank = default from the tab)."))
        grid = QGridLayout()
        self._edits = {}
        for row, side in enumerate(MARGIN_SIDES):
            grid.addWidget(QLabel(side), row, 0)
            edit = QLineEdit()
            edit.setStyleSheet(EDIT_STYLE_OPTIONAL)
            edit.setPlaceholderText(default_text)
            if side in current_overrides:
                edit.setText(format_number_text(current_overrides[side]))
            grid.addWidget(edit, row, 1)
            grid.addWidget(QLabel(" µm"), row, 2)
            self._edits[side] = edit
        layout.addLayout(grid)

        button_layout = QHBoxLayout()
        reset_btn = QPushButton("Reset all")
        reset_btn.clicked.connect(self._reset_all)
        button_layout.addWidget(reset_btn)
        button_layout.addStretch()
        ok_btn = QPushButton("OK")
        ok_btn.clicked.connect(self._on_ok)
        button_layout.addWidget(ok_btn)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        layout.addLayout(button_layout)

        self.setLayout(layout)

    def _reset_all(self):
        for edit in self._edits.values():
            edit.clear()

    def _on_ok(self):
        overrides = {}
        for side, edit in self._edits.items():
            text = edit.text().strip()
            if text:
                try:
                    value = float(text)
                    if value < 0:
                        raise ValueError
                except ValueError:
                    QMessageBox.warning(self, "Error", f"Not a valid dielectric oversize for side '{side}'")
                    return
                if value != self._default:
                    overrides[side] = value
        self._result = overrides
        self.accept()

    def get_overrides(self):
        return self._result


class RefinedCellsizeOverrideDialog(QDialog):
    """Popup editor for settings['refined_cellsize_override'], opened from
    MeshTab's "Advanced..." button. Lets the user set a different mesh
    size for specific layers instead of the single global value. The Layer
    column is restricted to layer_choices: in setupEM the planar metals
    (conductor/sheet layers) - vias and dielectrics never produce boundary
    curves in gds2palace's meshing code, so a name outside that list would
    silently have no effect if it were allowed to be typed in; in
    setupThermal also the heat sources (source_<GDS layer>).
    """

    def __init__(self, parent, layer_choices, current_overrides,
                 info_text="Override the mesh refinement cell size for specific layers\n"
                           "(all other layers keep using the default set above)."):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Mesh Refinement Overrides")
        self.resize(420, 400)
        self.setModal(True)

        self._layer_choices = layer_choices
        self._result = []

        layout = QVBoxLayout()

        info = QLabel(info_text)
        layout.addWidget(info)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["Layer", "Cell size (µm)", ""])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table)

        for name, value in current_overrides:
            self._add_row(name, value)

        add_row_layout = QHBoxLayout()
        add_btn = QPushButton("+ Add Row")
        add_btn.clicked.connect(lambda: self._add_row())
        add_row_layout.addWidget(add_btn)
        add_row_layout.addStretch()
        layout.addLayout(add_row_layout)

        button_layout = QHBoxLayout()
        button_layout.addStretch()
        ok_btn = QPushButton("OK")
        ok_btn.clicked.connect(self._on_ok)
        button_layout.addWidget(ok_btn)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        button_layout.addWidget(cancel_btn)
        layout.addLayout(button_layout)

        self.setLayout(layout)

    def _add_row(self, name="", value=""):
        row = self.table.rowCount()
        self.table.insertRow(row)

        combo = QComboBox()
        combo.setStyleSheet(COMBO_STYLE_OPTIONAL)
        combo.addItem("")
        combo.addItems(self._layer_choices)
        if name and name not in self._layer_choices:
            # tolerate a saved override for a layer no longer in the current
            # stackup, same tolerant style as the Cellname combo box
            combo.addItem(name)
        if name:
            combo.setCurrentText(name)
        self.table.setCellWidget(row, 0, combo)

        value_text = "" if value == "" else str(value)
        self.table.setItem(row, 1, QTableWidgetItem(value_text))

        remove_btn = QPushButton("✕")
        remove_btn.setFixedWidth(28)
        remove_btn.clicked.connect(lambda: self._remove_row_containing(remove_btn))
        self.table.setCellWidget(row, 2, remove_btn)

    def _remove_row_containing(self, button):
        # look up the row by identity rather than a captured index, since
        # row indices shift whenever an earlier row is removed
        for row in range(self.table.rowCount()):
            if self.table.cellWidget(row, 2) is button:
                self.table.removeRow(row)
                return

    def _on_ok(self):
        overrides = []
        seen_layers = set()
        for row in range(self.table.rowCount()):
            combo = self.table.cellWidget(row, 0)
            layer = combo.currentText().strip() if combo else ""
            if not layer:
                continue  # blank row - not yet configured, skip silently

            value_item = self.table.item(row, 1)
            value_text = value_item.text().strip() if value_item else ""
            try:
                value = float(value_text)
                if value <= 0:
                    raise ValueError
            except ValueError:
                QMessageBox.warning(self, "Error", f"Not a valid cell size for layer '{layer}'")
                return

            if layer in seen_layers:
                QMessageBox.warning(self, "Error", f"Layer '{layer}' is selected more than once")
                return
            seen_layers.add(layer)
            overrides.append([layer, value])

        self._result = overrides
        self.accept()

    def get_overrides(self):
        return self._result


class PopUpWindow(QDialog):
    """This window shows the substrate stackup preview.

    Uses MainWindow.stackup_dielectric_color / stackup_dielectric_label /
    stackup_metal_label / stackup_via_label_suffix hooks so the same window
    class works for both the EM (permittivity/Rs) and thermal (thermal
    conductivity) apps.

    Non-modal (see open_popup()'s lazy-singleton guard) so the user can keep
    it open side by side with the Layout Preview window - e.g. to pan/zoom
    there while clicking through layers here to see them highlighted.
    MainWindowBase.read_XML() pushes fresh materials_list/dielectrics_list/
    metals_list into this window's vector_widget (via VectorWidget.refresh(),
    the same call the Stackup Editor uses to stay live during its own edits)
    whenever the stackup is reloaded elsewhere, so it doesn't go stale while
    left open.
    """

    def __init__(self, MainWindow):
        super().__init__()
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Stackup Preview")
        self.resize(700, 800)
        self.MainWindow = MainWindow

        layout = QVBoxLayout()

        # Add the custom painting widget
        self.vector_widget = VectorWidget(self.MainWindow.materials_list,
                                          self.MainWindow.dielectrics_list,
                                          self.MainWindow.metals_list,
                                          dielectric_color_fn=self.MainWindow.stackup_dielectric_color,
                                          dielectric_label_fn=self.MainWindow.stackup_dielectric_label,
                                          metal_label_fn=self.MainWindow.stackup_metal_label,
                                          via_label_suffix_fn=self.MainWindow.stackup_via_label_suffix,
                                          metal_color_fn=self.MainWindow.stackup_metal_color)
        self.chiplet_switcher = ChipletSwitcher(self.vector_widget.set_active_chiplet,
                                                 self.vector_widget.set_topology_mode)
        self.vector_widget.set_chiplet_switcher(self.chiplet_switcher)
        layout.addWidget(self.chiplet_switcher)

        self.chiplet_switcher.set_groups(self.MainWindow.dielectrics_list.chiplet_groups)
        layout.addWidget(self.vector_widget)

        # optional color-scale legend (e.g. setupThermal's thermal-conductivity
        # colorbar) - getattr'd rather than required on every MainWindow-like
        # object, since this is purely additive and most callers have nothing
        # to show here (color already comes straight from the XML's Color=)
        legend_fn = getattr(self.MainWindow, "stackup_color_legend", None)
        legend_widget = legend_fn() if legend_fn is not None else None
        if legend_widget is not None:
            layout.addWidget(legend_widget)

        # Close button
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        layout.addWidget(close_button)

        self.setLayout(layout)

        # Ctrl+C copies the stackup cross-section (not the legend/Close button) to
        # the clipboard as an image - window-scoped (default QShortcut context) so
        # it fires regardless of which child widget currently has focus
        QShortcut(QKeySequence.Copy, self).activated.connect(
            lambda: QApplication.clipboard().setPixmap(self.vector_widget.grab()))


# ---------- CREATE MODEL TAB (shared base) ----------

class CreateModelTabBase(QWidget):
    """Shared base for the "Create Model" tab.

    Target dir/model name fields, preview/create-mesh buttons, the log
    panel and the QProcess wiring are identical between setupEM and
    setupThermal. What differs per app:
      - create_model(): the "is the model complete enough to build" check
        (simulation ports vs. thermal source+boundary) and its warning text
      - run_model(): how the solver is actually launched (Palace via WSL,
        Elmer via a Windows .bat rename, or plain ElmerSolver for thermal)
    Both are left undefined here and implemented in each app's subclass.
    """

    def __init__(self, MainWindow):
        super().__init__()

        self.MainWindow = MainWindow  # parent = MainWindow

        self.main_layout = QVBoxLayout()
        self.main_layout.setAlignment(Qt.AlignTop)

        # File group

        self.file_group = QGroupBox("Output files for simulation model")
        self.file_layout = QVBoxLayout()

        self.targetdir_layout = QHBoxLayout()
        self.label2 = QLabel("Target directory:")
        self.label2.setFixedWidth(120)
        self.targetdir_layout.addWidget(self.label2)
        self.targetdir_edit = QLineEdit("")
        self.targetdir_edit.setStyleSheet(EDIT_STYLE_REQUIRED)
        self.targetdir_layout.addWidget(self.targetdir_edit)
        self.targetdir_btn = QPushButton("Browse ...")
        self.targetdir_btn.setFixedWidth(SECONDARY_BUTTON_WIDTH)
        self.targetdir_btn.clicked.connect(self.browse_directory)
        self.targetdir_layout.addWidget(self.targetdir_btn)
        self.file_layout.addLayout(self.targetdir_layout)

        self.modelname_layout = QHBoxLayout()
        self.label1 = QLabel("Model name:")
        self.label1.setFixedWidth(120)
        self.modelname_layout.addWidget(self.label1)
        self.modelname_edit = QLineEdit("")
        self.modelname_edit.setStyleSheet(EDIT_STYLE_OPTIONAL)
        # Both fields are stored while the user types. Saving all tabs (Create Model, Ctrl+S) saves the Input Files
        # tab first, and that loads this tab again: what was typed but not stored would be replaced by the old value.
        self.targetdir_edit.textEdited.connect(self.save_values)
        self.modelname_edit.textEdited.connect(self.save_values)
        self.modelname_layout.addWidget(self.modelname_edit)
        # Reserve the same width targetdir_btn ("Browse ...") occupies in the row
        # above, so modelname_edit's right edge lines up with targetdir_edit's -
        # and, in turn, with the Actions buttons' right edge - instead of stretching
        # further right just because this row has no trailing button of its own.
        # Uses an invisible placeholder widget (addWidget), not addSpacing(): a bare
        # addSpacing() doesn't get the automatic inter-item gap a real widget would,
        # so it ends up one layout-spacing() short of targetdir_btn's actual reserved
        # width, letting modelname_edit stretch a few pixels past targetdir_edit.
        self.modelname_spacer = QLabel("")
        self.modelname_spacer.setFixedWidth(SECONDARY_BUTTON_WIDTH)
        self.modelname_layout.addWidget(self.modelname_spacer)
        self.file_layout.addLayout(self.modelname_layout)

        self.file_group.setLayout(self.file_layout)

        # Actions group - kept visually separate (its own framed group) from the
        # input fields above. Preview/Create Mesh/Start Simulation/Terminate (plus,
        # in setupEM's subclass, View Results/Model Fit) all share this grid - a
        # QGridLayout keeps columns aligned across rows; independent QHBoxLayouts
        # can't guarantee that once some rows have two widgets (e.g. Start
        # Simulation/Terminate) and others have one (Preview/Create Mesh). Column 0
        # (primary actions) stretches to fill the remaining width so its right edge
        # lines up with targetdir_edit's right edge in the Output Files group above;
        # column 1 (secondary actions: Terminate/Model Fit) is a fixed
        # SECONDARY_BUTTON_WIDTH, matching targetdir_btn's "Browse ..." button, so
        # both group boxes present the same "wide field/button + narrow button"
        # proportions instead of an unrelated stretch ratio.
        self.actions_group = QGroupBox("Actions")
        self.actions_layout = QVBoxLayout()
        self.buttons_grid = QGridLayout()
        self.buttons_grid.setColumnStretch(0, 1)  # primary column: fills remaining width
        self.buttons_grid.setColumnStretch(1, 0)  # secondary column: fixed-width buttons only

        self.preview_model_btn = QPushButton("⚙️ Preview model geometry in gmsh")
        self.preview_model_btn.clicked.connect(self.preview_model)
        self.buttons_grid.addWidget(self.preview_model_btn, 0, 0)

        self.create_model_btn = QPushButton("⚙️ Create mesh and simulation settings file")
        self.create_model_btn.clicked.connect(self.create_mesh)
        self.buttons_grid.addWidget(self.create_model_btn, 1, 0)

        self.create_run_btn = QPushButton("▶️ Start Simulation")
        self.create_run_btn.clicked.connect(self.start_simulation)
        self.buttons_grid.addWidget(self.create_run_btn, 2, 0)
        self.kill_btn = QPushButton("🛑 Terminate ")
        self.kill_btn.setFixedWidth(SECONDARY_BUTTON_WIDTH)
        self.kill_btn.clicked.connect(self.terminate_run)
        self.buttons_grid.addWidget(self.kill_btn, 2, 1)

        self.actions_layout.addLayout(self.buttons_grid)

        # Models created by a script edited in place, when it builds more than one
        # (e.g. a parameter sweep): Start Simulation runs the ticked ones one
        # after another; the selected row is the one the result / field viewers use
        self.runs_group = QGroupBox("Models")
        self.runs_group.setToolTip("Models created by the script. Start Simulation runs the ticked ones.")
        runs_layout = QVBoxLayout()
        runs_layout.setContentsMargins(4, 4, 4, 4)
        self.runs_table = QTableWidget(0, 2)
        self.runs_table.horizontalHeader().setVisible(False)
        self.runs_table.verticalHeader().setVisible(False)
        self.runs_table.setShowGrid(False)
        self.runs_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.runs_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.runs_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.runs_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.runs_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        runs_layout.addWidget(self.runs_table)
        # a split region (klayout_em_export Export All): selecting a piece loads its settings; the pieces run one
        # after another and their results are joined at the cuts (piece_set.py, join_pieces.py)
        self.runs_table.itemSelectionChanged.connect(self._piece_row_selected)
        self._rows_updating = False
        self._piece_runner = None
        self._piece_status = {}
        self._ticks = {}            # {row sim_path: ticked}: the full check model of a split region starts unticked
        self.run_unchanged_check = QCheckBox("Run unchanged pieces too")
        self.run_unchanged_check.setToolTip(
            "A piece whose layout, settings and gds2palace version are unchanged since its last run is reused, "
            "not simulated again. Tick this after a Palace update or on another machine.")
        self.join_btn = QPushButton("Join Pieces")
        self.join_btn.setToolTip("Join the pieces' results at the cuts into the result of the whole region "
                                 "(done after Start Simulation; this button is for pieces run elsewhere)")
        self.join_btn.clicked.connect(self.join_pieces)
        self.piece_controls = QWidget()
        piece_row = QHBoxLayout(self.piece_controls)
        piece_row.setContentsMargins(0, 0, 0, 0)
        piece_row.addWidget(self.run_unchanged_check)
        piece_row.addStretch(1)
        piece_row.addWidget(self.join_btn)
        runs_layout.addWidget(self.piece_controls)
        self.piece_controls.setVisible(False)
        self.runs_group.setLayout(runs_layout)
        # as tall as the list, the log gets the rest
        self.runs_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.actions_layout.addWidget(self.runs_group)
        self.runs_group.setVisible(False)
        self.runs_table.setVisible(False)
        self._run_queue = []
        self._queue_total = 0
        self._active_run = None
        self._keep_log = False

        # Log area follows directly, no "Log file:" label - kept inside the Actions
        # frame (not its own group box) since it is the direct output of the actions
        # above (Preview/Create Mesh/Start Simulation), not an independent input
        # section, and the log content itself is self-explanatory.
        self.actions_layout.addSpacing(10)
        self.log_area = QPlainTextEdit()
        self.log_area.setReadOnly(True)
        log_font = QFont()
        # Consolas/Cascadia Mono: Windows. Ubuntu Mono: default on Ubuntu (this app's primary
        # Linux target, see the Ubuntu 24.04 notice below) and narrower than DejaVu Sans Mono.
        # Liberation Mono/DejaVu Sans Mono: broader Linux fallbacks. "monospace": generic
        # fontconfig alias, guaranteed to resolve to an installed monospace font on Linux.
        log_font.setFamilies(["Consolas", "Cascadia Mono", "Ubuntu Mono", "Liberation Mono", "DejaVu Sans Mono", "monospace"])
        log_font.setStyleHint(QFont.Monospace)
        log_font.setFixedPitch(True)
        log_font.setPointSize(9)
        self.log_area.setFont(log_font)
        self.actions_layout.addWidget(self.log_area)

        self.actions_group.setLayout(self.actions_layout)

        # edit-in-place mode shows the script instead of the output fields
        # (Create Model writes back to that script, there is nothing to choose)
        self.script_group = QGroupBox("Script")
        script_layout = QHBoxLayout()
        self.script_label = QLabel("")
        self.script_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        script_layout.addWidget(self.script_label)
        self.script_group.setLayout(script_layout)
        self.script_group.setVisible(False)
        self.main_layout.addWidget(self.script_group)
        self.main_layout.addWidget(self.file_group)
        self.main_layout.addSpacing(20)
        self.main_layout.addWidget(self.actions_group)
        self.setLayout(self.main_layout)

        # --- QProcess setup ---
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.on_stdout)
        self.process.readyReadStandardError.connect(self.on_stderr)
        self.process.finished.connect(self.on_finished)
        self.process.errorOccurred.connect(self.on_process_error)

    # ---------- models created by a script (e.g. a parameter sweep) ----------

    def refresh_runs_table(self):
        """Show the models the script edited in place created, when there is
        more than one; keeps the ticks of models that are listed again."""
        piece_set = getattr(self.MainWindow, "piece_set", None)
        runs = self.MainWindow.script_runs if (self.MainWindow.script_model is not None or piece_set is not None) else []
        show = len(runs) > 1
        self.runs_group.setVisible(show)
        self.runs_table.setVisible(show)
        self.piece_controls.setVisible(piece_set is not None and show)
        if piece_set is not None:
            self.runs_group.setTitle(f"Pieces of {piece_set.name} ({sum(1 for r in runs if not r.get('full'))})")
            self.runs_group.setToolTip("The pieces of a split region: each is its own model, with its own mesh "
                                       "settings (select a row to edit it); the frequencies are shared. Start "
                                       "Simulation runs the ticked ones and joins the results.")
        else:
            self.runs_group.setTitle(f"Models ({len(runs)})")
        unticked = set()
        for row in range(self.runs_table.rowCount()):
            item = self.runs_table.item(row, 0)
            if item is not None:
                # remembered across a rebuild of the list with no rows (a piece being loaded empties it briefly)
                self._ticks[item.data(Qt.UserRole)] = item.checkState() == Qt.Checked
                if item.checkState() != Qt.Checked:
                    unticked.add(item.data(Qt.UserRole))
        selected = self.runs_table.currentRow()
        self._rows_updating = True
        self.runs_table.setRowCount(len(runs))
        for row, run in enumerate(runs):
            # the parameters that differ name the model; its name and folder are the tooltip
            item = QTableWidgetItem(run["label"].replace("=", " = "))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            # a split region's full check model is not run unless ticked
            ticked = self._ticks.get(run["sim_path"], not run.get("full"))
            item.setCheckState(Qt.Checked if ticked and run["sim_path"] not in unticked else Qt.Unchecked)
            item.setData(Qt.UserRole, run["sim_path"])
            item.setToolTip(run["model_basename"] + "\n" + run["sim_path"])
            self.runs_table.setItem(row, 0, item)
            self._set_run_status(run, self._piece_status.get(run["sim_path"]) or self._run_status(run))
        # only as tall as its rows (up to 5, then it scrolls)
        visible_rows = min(max(len(runs), 1), 5)
        row_height = self.runs_table.verticalHeader().defaultSectionSize()
        self.runs_table.setFixedHeight(visible_rows * row_height + 2 * self.runs_table.frameWidth())
        if runs:
            if piece_set is not None:
                loaded = self.MainWindow.current_piece
                index = next((i for i, r in enumerate(runs) if loaded and r["sim_path"] == loaded["sim_path"]), None)
                self.runs_table.selectRow(index if index is not None else (selected if 0 <= selected < len(runs) else 0))
            else:
                self.runs_table.selectRow(selected if 0 <= selected < len(runs) else 0)
        self._rows_updating = False

    @staticmethod
    def _run_status(run):
        sim_path = run["sim_path"]
        for _dirpath, _dirs, files in os.walk(sim_path):
            if any(re.search(r"\.s\d+p$", f, re.IGNORECASE) for f in files):
                return "results"
        return "meshed" if os.path.isdir(sim_path) else "not created"

    _STATUS_COLORS = {"running": "#1565C0", "results": "#2E7D32", "meshed": "#616161",
                      "unchanged, reused": "#2E7D32", "joined": "#2E7D32"}

    def _set_run_status(self, run, status):
        for row in range(self.runs_table.rowCount()):
            item = self.runs_table.item(row, 0)
            if item is not None and item.data(Qt.UserRole) == run["sim_path"]:
                status_item = QTableWidgetItem(status)
                color = self._STATUS_COLORS.get(status, "#C62828")   # failed / not started: red
                status_item.setForeground(QColor(color))
                self.runs_table.setItem(row, 1, status_item)

    def ticked_runs(self):
        runs = {run["sim_path"]: run for run in self.MainWindow.script_runs}
        ticked = []
        for row in range(self.runs_table.rowCount()):
            item = self.runs_table.item(row, 0)
            if item is not None and item.checkState() == Qt.Checked and item.data(Qt.UserRole) in runs:
                ticked.append(runs[item.data(Qt.UserRole)])
        return ticked

    def active_run(self):
        """The script-created model to work on: the one running in a Start
        Simulation queue, else the selected row; None without a model list."""
        if self._active_run is not None:
            return self._active_run
        if not self.runs_table.isHidden():
            row = self.runs_table.currentRow()
            runs = self.MainWindow.script_runs
            if 0 <= row < len(runs):
                return runs[row]
        if self.MainWindow.script_model is not None and len(self.MainWindow.script_runs) == 1:
            return self.MainWindow.script_runs[0]
        return None

    def run_folder(self, solver_folder):
        """The run folder (where run_sim / run_elmer and the results are): the
        one the script created, else the one setupEM's own scripts use."""
        run = self.active_run()
        if run is not None:
            return run["sim_path"]
        saved_values = self.MainWindow.saved_values
        return saved_values['sim_path'] + "/" + solver_folder + "/" + saved_values['model_basename'] + "_data"

    def run_basename(self):
        run = self.active_run()
        if run is not None and run["model_basename"]:
            return run["model_basename"]
        return self.MainWindow.saved_values['model_basename']

    def start_simulation(self):
        """Start Simulation: one model, or each ticked model of a script that
        created several, one after another; for a split region, each ticked piece
        (Create Mesh, then the simulation) and then the join."""
        if getattr(self.MainWindow, "piece_set", None) is not None:
            self._start_pieces(simulate=True)
            return
        self._run_queue = []
        self._active_run = None
        self._queue_clear_choice = None
        if not self.runs_table.isHidden():
            runs = self.ticked_runs()
            if not runs:
                self.log_area.appendPlainText("⚠️ No model ticked in the list above.\n")
                return
            ask = getattr(self, "_ask_queue_previous_results", None)
            if ask is not None and not ask(runs):
                self.log_area.appendPlainText("Start Simulation cancelled, the existing results are kept.\n")
                return
            self._run_queue = list(runs)
            self._queue_total = len(runs)
            self._start_next_run()
            return
        self.run_model()

    def should_clear_log(self):
        """run_model() clears the log, except between the models of one queue."""
        return not self._keep_log

    def _start_next_run(self):
        run = self._run_queue.pop(0)
        number = self._queue_total - len(self._run_queue)
        if number == 1:
            self.log_area.clear()
        self._keep_log = True
        self._active_run = run
        self.log_area.appendPlainText(f"===== Model {number} of {self._queue_total}: "
                                      f"{run['model_basename']} ({run['label']}) =====\n")
        self._set_run_status(run, "running")
        self._run_cancelled = False
        self.run_model()
        if self.process.state() == QProcess.NotRunning:
            if self._run_cancelled:
                # "Cancel simulation" when asked about previous results
                self._set_run_status(run, self._run_status(run))
                self._finish_queue(stopped="cancelled")
                return
            # a pre-flight check stopped it (message already in the log)
            self._set_run_status(run, "not started")
            self._finish_queue(stopped=f"{run['model_basename']} could not be started")

    def _continue_run_queue(self, exit_code):
        run = self._active_run
        if run is None:
            return
        # results only when the solver run left result files behind
        self._set_run_status(run, self._run_status(run) if exit_code == 0 else f"failed ({exit_code})")
        if exit_code == 0 and self._run_queue:
            self._start_next_run()
            return
        self._finish_queue(stopped=None if exit_code == 0 else f"{run['model_basename']} failed")

    def _finish_queue(self, stopped):
        if stopped == "cancelled":
            if self._run_queue:
                self.log_area.appendPlainText(f"The other {len(self._run_queue)} model(s) are not run either.\n")
        elif stopped and self._run_queue:
            self.log_area.appendPlainText(f"\n⚠️ Stopped: {stopped}, "
                                          f"{len(self._run_queue)} more model(s) not run.\n")
        elif self._queue_total > 1 and not stopped:
            self.log_area.appendPlainText(f"\nAll {self._queue_total} models finished.\n")
        self._run_queue = []
        self._active_run = None
        self._keep_log = False

    def set_output_locked(self, locked):
        """Edit-in-place mode: the output is the script itself, so the target
        directory / model name fields are replaced by one line naming it."""
        model = self.MainWindow.script_model if locked else None
        if model is not None and model.path:
            path = os.path.abspath(model.path).replace("\\", "/")
            self.script_label.setText(f"<b>{os.path.basename(path)}</b>&nbsp;&nbsp;&nbsp;{os.path.dirname(path)}")
        self.script_group.setVisible(model is not None)
        self.file_group.setVisible(model is None)

    def on_stdout(self):
        data = self.process.readAllStandardOutput().data().decode()
        for line in data.splitlines():
            if line.strip() and not is_qt_platform_noise(line):  # Skip empty lines and Qt's platform messages
                self.log_area.appendPlainText(line)
                self._on_stdout_line(line)

    def _on_stdout_line(self, line):
        """Hook called with each stdout line as it arrives, after it's appended to
        log_area. No-op here; overridden by setupEM.py's CreateModelTab to parse
        live solver progress (MPI/memory/port/AMR) out of Palace's log output.
        """
        pass

    # ---------- model script for Create Model (generated, or the script edited in place) ----------

    def model_code(self, pymodel_filename):
        """The model script to run for pymodel_filename, or None to cancel.

        Edit-in-place mode: Preview runs unsaved changes from a temporary copy
        and leaves the script file alone; Create Mesh asks to save them first
        (Preferences can turn the question off), so mesh and results always
        come from a script that exists on disk. Otherwise create_model_text()'s
        generated script, as before."""
        MainWindow = self.MainWindow
        self._in_place_source = None
        if MainWindow.script_model is not None:
            if not MainWindow.preserve_mode_applies(pymodel_filename):
                # edit-in-place mode never falls back to a generated script
                QMessageBox.warning(
                    self, "Create Model",
                    f"While {os.path.basename(MainWindow.script_model.path)} is edited in place, "
                    f"Create Model writes back to\n\n{MainWindow.script_model.path}\n\n"
                    "and nowhere else. Use File > New, or File > Import from *.py model, "
                    "to make a new model.")
                return None
            if not MainWindow.check_script_on_disk(saving=False):
                return None
            code, written, refused, _snapshot = MainWindow.preserve_mode_patch(pymodel_filename)
            if code == MainWindow.script_model.text:
                if refused:
                    self._log_refused(refused)
                return code
            preview = MainWindow.saved_values.get("preview_only") is True
            if preview:
                if refused:
                    self._log_refused(refused)
                self.log_area.appendPlainText(
                    "Preview with unsaved changes (" + ", ".join(written) + "), the script file is not changed.\n")
                self._in_place_source = code
                return code
            if not get_preference_bool(MainWindow.APP_NAME, "in_place_save_without_asking", True):
                answer = QMessageBox.question(
                    self, "Create Model",
                    f"Save the changes to {os.path.basename(MainWindow.script_model.path)} first?\n\n"
                    "The mesh and the simulation results are created from the saved script.",
                    QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Save)
                if answer != QMessageBox.Save:
                    return None
            if not MainWindow.save_script_in_place(check_disk=False):
                return None
            return MainWindow.script_model.text
        MainWindow.modeleditor_tab.create_model_text()
        return MainWindow.modeleditor_tab.model_edit.toPlainText().strip()

    def _log_refused(self, refused):
        self.log_area.appendPlainText("⚠️ Not written into the script:\n" +
                                      "\n".join(f"  {what}: {why}" for what, why in refused) + "\n")

    def write_model_code(self, pymodel_filename, code):
        if self.MainWindow.script_model is not None:
            # edit-in-place mode: the script is only written by Save; a preview of
            # unsaved changes runs from a temporary copy (see model_launch_args())
            if getattr(self, "_in_place_source", None) is not None:
                self._preview_source_path = os.path.join(
                    tempfile.gettempdir(), f"setupEM_unsaved_{os.path.basename(pymodel_filename)}")
                with open(self._preview_source_path, "w", encoding="utf-8", newline="") as f:
                    f.write(self._in_place_source)
            return
        self._backup_before_first_overwrite(pymodel_filename)
        with open(pymodel_filename, "w", encoding="utf-8") as f:
            f.write(code)

    def _backup_before_first_overwrite(self, pymodel_filename):
        """A *.py opened with "Import from *.py model" is overwritten by the
        generated script (as setupEM always did); if setupEM didn't write that
        script itself, keep a copy of it first, once."""
        MainWindow = self.MainWindow
        source = getattr(MainWindow, "backup_before_overwrite", None)
        if not source or os.path.normcase(os.path.abspath(pymodel_filename)) != os.path.normcase(source):
            return
        if os.path.isfile(source):
            stem, ext = os.path.splitext(source)
            backup = f"{stem}_backup_{time.strftime('%Y%m%d_%H%M%S')}{ext}"
            shutil.copy2(source, backup)
            self.log_area.appendPlainText(f"Kept a copy of the original script: {os.path.basename(backup)}\n")
        MainWindow.backup_before_overwrite = None

    def model_launch_args(self, pymodel_filename):
        """Arguments for the Python process that runs the model script. In
        edit-in-place mode run_with_overrides.py applies the Preview / Create Mesh
        flags (instead of writing them into the script) and runs unsaved changes
        as the script itself."""
        MainWindow = self.MainWindow
        runner_flags = []
        if getattr(self, "_piece_runner", None) is not None and self._piece_runner.get("simulate"):
            # Start Simulation of a split region runs unattended: no gmsh window to close after each piece
            runner_flags = ["--set", "no_gui=True"]
        if MainWindow.preserve_mode_applies(pymodel_filename):
            runner = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_with_overrides.py")
            # the script may start the solver itself (start_simulation = True);
            # in setupEM, Start Simulation does that
            args = [runner, pymodel_filename, "--no-solver"]
            if getattr(self, "_in_place_source", None) is not None:
                args += ["--source", self._preview_source_path]
            for key in ("preview_only", "no_preview"):
                if key in MainWindow.saved_values:
                    args += ["--set", f"{key}={MainWindow.saved_values[key]!r}"]
            if MainWindow.saved_values.get("preview_only") is True:
                # a sweep script would open one preview per model
                args += ["--first-only"]
            else:
                # list the models the script creates, for Start Simulation; a sweep
                # shows the gmsh window for its first model only
                args += ["--record", MainWindow.script_models_file(), "--gui-first-only"]
            return args + runner_flags
        if runner_flags:
            runner = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_with_overrides.py")
            return [runner, pymodel_filename] + runner_flags
        return [pymodel_filename]

    def _reset_live_status(self):
        """Hook called whenever the loaded model changes (new *.py/*.simcfg loaded,
        or a fresh mesh/config is about to be created) - anywhere the previous
        run's status is no longer relevant to what's now loaded. No-op here;
        overridden by setupEM.py's CreateModelTab to clear the live solver-status
        line (MPI/memory/port/AMR) back to "n/a" rather than leave it showing a
        stale run's data for a model that's no longer the one on screen.
        """
        pass

    def on_stderr(self):
        data = self.process.readAllStandardError().data().decode()
        for line in data.splitlines():
            if line.strip() and not is_qt_platform_noise(line):  # Skip empty lines and Qt's platform messages
                self.log_area.appendPlainText(f"[Error] {line}")

    def on_finished(self, exit_code, exit_status):
        """Handle process completion."""
        self.log_area.appendPlainText(f"\n--- Process finished with exit code {exit_code} ---\n")
        purpose = getattr(self, "_process_purpose", None)
        if purpose == "create_mesh" and self.MainWindow.script_model is not None:
            # the script just recorded the models it created
            self.MainWindow.load_script_runs()
            self.refresh_runs_table()
        if self._piece_runner is not None:
            # a split region: the next step of this piece, or the next piece (after the app's own on_finished)
            if purpose in ("create_mesh", "run_simulation"):
                QTimer.singleShot(0, lambda code=exit_code, what=purpose: self._piece_step_done(what, code))
        elif purpose == "run_simulation" and self._active_run is not None:
            # after the app's own on_finished (results summary for this model)
            QTimer.singleShot(0, lambda code=exit_code: self._continue_run_queue(code))

    def on_process_error(self, error):
        """Handle QProcess itself failing to launch or run - most importantly
        FailedToStart (program not found, or not executable, e.g. a .bat with content
        the current shell can't run). Without this, such failures were silent: none of
        readyReadStandardOutput/readyReadStandardError/finished ever fire for a process
        that never actually started, leaving the log blank with no indication anything
        went wrong.
        """
        messages = {
            QProcess.FailedToStart: "the program could not be started (not found, or not executable)",
            QProcess.Crashed: "the process crashed",
            QProcess.Timedout: "the process timed out",
            QProcess.WriteError: "an error occurred while writing to the process",
            QProcess.ReadError: "an error occurred while reading from the process",
            QProcess.UnknownError: "an unknown error occurred",
        }
        detail = messages.get(error, f"error code {error}")
        self.log_area.appendPlainText(f"\n⚠️ Process error: {detail}\n")

    def _open_in_paraview(self, file_paths, not_found_message):
        """Locate ParaView and open it on file_paths (a list of .pvd/.vtu paths), or
        log not_found_message if file_paths is empty. Shared by setupEM.py (Palace
        field dumps / Elmer EM fields) and setupThermal.py (thermal_results.vtu) -
        each caller is responsible for finding its own result files and wording its
        own "nothing found" message; this only handles locating/launching ParaView.
        Detached, non-blocking launch (like klayout_setupEM.py's setupEM launch) -
        this is a fire-and-forget external GUI viewer, unrelated to self.process's
        solver-run lifecycle.
        """
        if not file_paths:
            self.log_area.appendPlainText(not_found_message)
            return

        paraview_exe = find_paraview_exe()
        if paraview_exe is None:
            self.log_area.appendPlainText(
                "⚠️ ParaView not found on PATH. Install it, or add it to PATH, "
                "then open manually:\n" + "\n".join(file_paths) + "\n"
            )
            return

        env = os.environ.copy()
        env.pop("PYTHONHOME", None)
        try:
            subprocess.Popen([paraview_exe, *file_paths], env=env)
            self.log_area.appendPlainText("Starting ParaView on:\n" + "\n".join(file_paths) + "\n")
        except OSError as e:
            self.log_area.appendPlainText(f"⚠️ Failed to launch ParaView: {e}\n")

    def browse_directory(self):
        directory = QFileDialog.getExistingDirectory(
            self,
            "Select Target Directory",
            "",  # Starting directory ("" = current)
            QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks
        )
        if directory:
            self.targetdir_edit.setText(str(directory))
            self.MainWindow.saved_values['sim_path'] = str(directory)

    def save_values(self):
        saved_values = self.MainWindow.saved_values
        saved_values['model_basename'] = self.modelname_edit.text()
        saved_values['sim_path'] = self.targetdir_edit.text().replace('\\', '/')

        return True  # Tab change only possible when returning True

    def target_folder_exists(self):
        """False, with a message, if the target directory is not there: the script could not be written."""
        folder = self.MainWindow.saved_values.get('sim_path', '')
        if self.MainWindow.script_model is not None or not folder or os.path.isdir(folder):
            return True
        QMessageBox.warning(self, "Create Model", f"The target directory does not exist:\n\n{folder}\n\n"
                            "Create it, or choose another one.")
        return False

    def load_values(self):
        saved_values = self.MainWindow.saved_values
        # set target dir to GDSII directory by default
        gdsfile = saved_values.get("GdsFile", "")

        model_basename = saved_values.get('model_basename', '')
        if model_basename == "":
            if gdsfile != "":
                model_basename = os.path.basename(gdsfile).replace('.gds', '')
                if "===" in model_basename:
                    model_basename = ""

        # Strip a stale simulator-name prefix left over from a different solver choice
        # (e.g. "elmer_..." after switching to Palace mode) - but never strip a prefix
        # that already matches the current choice, otherwise importing an existing
        # model and reusing its filename would silently rename it to a different file
        # (setupThermal has no PalaceMode attribute at all; it's always Elmer, so only
        # a "palace_" prefix would ever be considered stale there).
        palace_mode = getattr(self.MainWindow, 'PalaceMode', False)
        mismatched_prefix = 'elmer_' if palace_mode else 'palace_'
        model_basename = model_basename.replace(mismatched_prefix, '')

        self.modelname_edit.setText(model_basename)

        sim_path = saved_values.get('sim_path', '')
        if sim_path == "":
            if gdsfile != "":
                gds_dir = os.path.normcase(os.path.dirname(gdsfile))
            else:
                gds_dir = os.getcwd()
            if os.path.isdir(gds_dir):
                self.targetdir_edit.setText(gds_dir)
            else:
                self.targetdir_edit.setText("")
        else:
            if os.path.exists(sim_path):
                self.targetdir_edit.setText(sim_path)

    def preview_model(self):
        # create model and run gmsh, but skip the final mesh and output file creation
        saved_values = self.MainWindow.saved_values

        # check if filenames are valid, maybe they are from different machine
        gdsfile = saved_values.get("GdsFile")
        XMLfile = saved_values.get("SubstrateFile")
        if os.path.isfile(gdsfile):
            if os.path.isfile(XMLfile):
                saved_values['preview_only'] = True
                saved_values['no_preview'] = False
                self.create_model()
                del saved_values['preview_only']
                del saved_values['no_preview']
            else:
                self.log_area.appendPlainText("⚠️ Cannot load XML stackup file!\n" + saved_values.get("SubstrateFile") + "\n")
        else:
            self.log_area.appendPlainText("⚠️ Cannot load GDSII layout stackup file!\n" + saved_values.get("GdsFile") + "\n")

    def create_mesh(self):
        # a split region: every ticked piece, one after another
        if getattr(self.MainWindow, "piece_set", None) is not None and self._piece_runner is None:
            self._start_pieces(simulate=False)
            return
        self._create_mesh_now()

    def _create_mesh_now(self):
        # create model and run gmsh, but skip the final mesh and output file creation
        saved_values = self.MainWindow.saved_values

        # check if filenames are valid, maybe they are from different machine
        gdsfile = saved_values.get("GdsFile")
        XMLfile = saved_values.get("SubstrateFile")
        if os.path.isfile(gdsfile):
            if os.path.isfile(XMLfile):
                self._reset_live_status()  # a fresh mesh/config invalidates the last run's status
                saved_values['preview_only'] = False
                saved_values['no_preview'] = True
                self.create_model()
                del saved_values['preview_only']
                del saved_values['no_preview']
            else:
                self.log_area.appendPlainText("⚠️ Cannot load XML stackup file!\n" + saved_values.get("SubstrateFile") + "\n")
        else:
            self.log_area.appendPlainText("⚠️ Cannot load GDSII layout stackup file!\n" + saved_values.get("GdsFile") + "\n")

    # ---------- a split region: the pieces one after another, then the join ----------

    def _piece_row_selected(self):
        """Selecting a piece loads its settings into the tabs (not while the pieces run or the list is rebuilt)."""
        piece_set = getattr(self.MainWindow, "piece_set", None)
        if piece_set is None or self._rows_updating or self._piece_runner is not None:
            return
        row = self.runs_table.currentRow()
        runs = self.MainWindow.script_runs
        if not 0 <= row < len(runs):
            return
        run = runs[row]
        current = self.MainWindow.current_piece
        if current is not None and current["sim_path"] == run["sim_path"]:
            return
        self.MainWindow.leave_piece(current)
        self.MainWindow.load_piece(run)

    def _start_pieces(self, simulate):
        """Create Mesh (simulate False) or Start Simulation for the ticked pieces: unchanged pieces are reused,
        the others are meshed and simulated one after another; after a simulation the results are joined."""
        main = self.MainWindow
        piece_set = main.piece_set
        if self.process.state() != QProcess.NotRunning:
            self.log_area.appendPlainText("⚠️ A process is still running.\n")
            return
        rows = self.ticked_runs()
        if not rows:
            self.log_area.appendPlainText("⚠️ No piece ticked in the list above.\n")
            return
        current = main.current_piece
        main.leave_piece(current)       # its settings into its .simcfg, the frequencies into all pieces
        self.log_area.clear()
        todo, reused = [], []
        force = self.run_unchanged_check.isChecked()
        for row in rows:
            if simulate and not force and not row.get("full") and piece_set.reusable(row):
                reused.append(row)
            else:
                todo.append(row)
        for row in reused:
            self._piece_status[row["sim_path"]] = "unchanged, reused"
            self._set_run_status(row, "unchanged, reused")
        if reused:
            self.log_area.appendPlainText(f"Unchanged since their last run, reused: {', '.join(r['piece'] for r in reused)}\n")
        if simulate and todo:
            ask = getattr(self, "_ask_queue_previous_results", None)
            self._queue_clear_choice = None
            if ask is not None and not ask(todo):
                self.log_area.appendPlainText("Start Simulation cancelled, the existing results are kept.\n")
                return
        self._piece_runner = {"todo": list(todo), "total": len(todo), "simulate": simulate, "row": None,
                              "selected": current}
        self._next_piece()

    def _next_piece(self):
        runner = self._piece_runner
        if not runner["todo"]:
            self._finish_pieces(stopped=None)
            return
        row = runner["todo"].pop(0)
        runner["row"] = row
        number = runner["total"] - len(runner["todo"])
        self.log_area.appendPlainText(f"===== {row['piece']} ({number} of {runner['total']}): "
                                      f"{'Create Mesh, then the simulation' if runner['simulate'] else 'Create Mesh'} =====\n")
        self._piece_status.pop(row["sim_path"], None)
        main = self.MainWindow
        self._keep_log = True
        main.load_piece(row, ask_unsaved=False)
        main.apply_piece_frequency()
        self._set_run_status(row, "running")
        self._active_run = row          # run_folder(): this piece's model folder
        if runner["simulate"] and main.piece_set.mesh_current(row):
            # meshed with these settings before (Create Mesh): straight to the simulation
            self.log_area.appendPlainText(f"{row['piece']}: the mesh is up to date, not made again.\n")
            self._piece_step_done("create_mesh", 0)
            return
        runner["step"] = "mesh"
        self._create_mesh_now()
        if self.process.state() == QProcess.NotRunning:
            self._set_run_status(row, "not started")
            self._finish_pieces(stopped=f"{row['piece']}: Create Mesh could not be started")

    def _piece_step_done(self, purpose, exit_code):
        runner = self._piece_runner
        if runner is None or runner["row"] is None:
            return
        row = runner["row"]
        if exit_code != 0:
            self._set_run_status(row, f"failed ({exit_code})")
            self._finish_pieces(stopped=f"{row['piece']} failed")
            return
        if purpose == "create_mesh" and runner.get("step") == "mesh":
            self.MainWindow.piece_set.store_mesh_key(row)
        if purpose == "create_mesh" and runner["simulate"]:
            runner["step"] = "simulate"
            self._run_cancelled = False
            self.run_model()
            if self.process.state() == QProcess.NotRunning:
                self._set_run_status(row, self._run_status(row) if self._run_cancelled else "not started")
                self._finish_pieces(stopped="cancelled" if self._run_cancelled else f"{row['piece']} could not be started")
            return
        if purpose == "run_simulation":
            self.MainWindow.piece_set.store_key(row)
        self._set_run_status(row, self._run_status(row))
        self._next_piece()

    def _finish_pieces(self, stopped):
        runner = self._piece_runner
        self._piece_runner = None
        self._active_run = None
        self._keep_log = False
        if stopped and runner and runner["todo"]:
            self.log_area.appendPlainText(f"\n⚠️ Stopped: {stopped}; not run: {', '.join(r['piece'] for r in runner['todo'])}.\n")
        elif stopped:
            self.log_area.appendPlainText(f"\n⚠️ Stopped: {stopped}.\n")
        if runner and runner["simulate"] and not stopped:
            self.join_pieces()
        self.refresh_runs_table()

    def join_pieces(self):
        """Join the pieces' results at the cuts (join_pieces.py) and say where the joined result is."""
        if __package__ in (None, ""):
            from join_pieces import JoinError, join_all
        else:
            from .join_pieces import JoinError, join_all
        piece_set = getattr(self.MainWindow, "piece_set", None)
        if piece_set is None:
            return
        try:
            for message in join_all(piece_set.path):
                self.log_area.appendPlainText(message)
            self.log_area.appendPlainText(
                "The joined result has the outer ports of the whole region. Not in it: coupling between the pieces "
                "other than through the lines that cross the cuts.\n")
        except JoinError as e:
            self.log_area.appendPlainText(f"⚠️ Not joined: {e}\n")
        except Exception as e:      # noqa: BLE001 - a broken result file must not take the window down
            self.log_area.appendPlainText(f"⚠️ Not joined: {type(e).__name__}: {e}\n")

    def terminate_run(self):
        if self._piece_runner is not None:
            left = self._piece_runner["todo"]
            if left:
                self.log_area.appendPlainText(f"\nTerminated: {', '.join(r['piece'] for r in left)} not run.\n")
            self._piece_runner["todo"] = []
            self._piece_runner["simulate"] = False      # no join of an interrupted set
        if self._run_queue:
            self.log_area.appendPlainText(f"\nTerminated: {len(self._run_queue)} more model(s) are not run.\n")
            self._run_queue = []
        if self.process.state() == QProcess.Running:
            self.process.terminate()
            if not self.process.waitForFinished(2000):
                self.process.kill()

    def process_running(self):
        """A simulation, a meshing or Model Fit is going on, or the pieces of a split region are."""
        return self.process.state() != QProcess.NotRunning or self._piece_runner is not None

    # ---------- Start Simulation pre-flight checks ----------
    #
    # Shared by both apps' run_model() overrides (setupEM.py / setupThermal.py):
    # confirm the solver/toolchain is actually reachable *before* calling
    # QProcess.start(), with a clear, actionable log message and an early abort
    # if not - instead of an uncaught exception (missing run_sim/run_elmer) or
    # a generic "the program could not be started" line that doesn't say which
    # program or why. Log-panel-only (no QMessageBox), matching the one
    # pre-existing check of this kind (the Elmer/Windows MPI check this
    # replaces) - log_area sits in the same group box as the Start Simulation
    # button itself, so there's no visibility gap a modal would fix.

    @staticmethod
    def _windows_to_wsl_path(win_path):
        """Convert a Windows-style path like C:\\Users\\... into a WSL-style
        path like /mnt/c/Users/... . Needed both for the WSL pre-flight checks
        below and for the actual wsl.exe launch (setupEM.py's run_model()).
        """
        win_path = win_path.strip()
        if not win_path or ":" not in win_path:
            return win_path  # already looks like a Linux path, or invalid
        drive, rest = win_path.split(":", 1)
        drive = drive.lower()
        rest = rest.replace("\\", "/").lstrip("/")
        return f"/mnt/{drive}/{rest}"

    def _check_run_script_ready(self, run_path, script_name):
        """Return the full path to script_name inside run_path if it's a real
        file, else log a "run Create Mesh first" message and return None.
        Fixes an uncaught FileNotFoundError os.chmod() would otherwise raise
        on Linux/Mac when "Create Mesh" was never run for this target dir/
        model name, and gives the same-quality message on Windows too
        (previously only caught generically, post-hoc, by on_process_error's
        "could not be started" line).
        """
        script_path = os.path.join(run_path, script_name)
        if not os.path.isfile(script_path):
            self.log_area.appendPlainText(
                f"⚠️ '{script_name}' not found in {run_path}.\n"
                "Click 'Create mesh and simulation settings file' first.\n"
            )
            return None
        return script_path

    def _check_command_on_path(self, command, hint, reason=None):
        """shutil.which() wrapper: return the resolved path if command is on
        PATH, else log a message and return None. `hint` is free-form
        guidance text (install link, PATH instructions, etc.). `reason`, if
        given, is prepended as "<reason>, but '<command>' was not found on
        PATH." instead of the bare "'<command>' was not found on PATH." -
        lets a check that only fires under an extra condition (e.g. MPI
        threads > 1) explain why it ran.
        """
        resolved = shutil.which(command)
        if resolved is None:
            lead = f"{reason}, but '{command}'" if reason else f"'{command}'"
            self.log_area.appendPlainText(
                f"⚠️ {lead} was not found on PATH.\n{hint}\n"
            )
            return None
        return resolved

    def _check_wsl_ready(self):
        """Windows-only: confirm wsl.exe is on PATH and at least one WSL
        distro is installed and enumerable. Returns True if both hold, else
        logs a message with the WSL install docs/command and returns False.
        Never raises: a hung/misbehaving wsl.exe is caught and logged, not
        left to crash the app or freeze it indefinitely.
        """
        if shutil.which("wsl.exe") is None and shutil.which("wsl") is None:
            self.log_area.appendPlainText(
                "⚠️ WSL (Windows Subsystem for Linux) was not found. Palace on "
                "Windows runs inside WSL - install it from an elevated PowerShell "
                "with 'wsl --install', restart Windows, then set up Palace inside "
                "WSL (see https://learn.microsoft.com/en-us/windows/wsl/install).\n"
            )
            return False

        env = os.environ.copy()
        # wsl.exe writes its own diagnostic/list output (like this -l -q
        # listing) as UTF-16LE by default when stdout isn't a real console -
        # WSL_UTF8=1 switches it to plain UTF-8. This only affects wsl.exe's
        # own text, not the piped stdout of a command run *inside* WSL (see
        # _check_wsl_commands_ready below, which needs no such handling).
        env["WSL_UTF8"] = "1"
        try:
            result = subprocess.run(
                ["wsl.exe", "-l", "-q"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=env, timeout=10,
            )
        except subprocess.TimeoutExpired:
            self.log_area.appendPlainText(
                "⚠️ 'wsl.exe -l -q' timed out; WSL may be in a bad state. Try "
                "'wsl --shutdown' in PowerShell, then retry.\n"
            )
            return False
        except OSError as e:
            self.log_area.appendPlainText(f"⚠️ Could not run wsl.exe: {e}\n")
            return False

        has_distro = bool(result.stdout.strip())
        if result.returncode != 0 or not has_distro:
            self.log_area.appendPlainText(
                "⚠️ WSL is installed, but no Linux distribution is set up in it. "
                "Run 'wsl --install' (or 'wsl --install -d Ubuntu') in an elevated "
                "PowerShell, then set up Palace inside that distro (see "
                "https://learn.microsoft.com/en-us/windows/wsl/install).\n"
            )
            return False
        return True

    def _check_wsl_commands_ready(self, wsl_path, commands):
        """Windows+Palace only: confirm each name in `commands` resolves
        inside a WSL login shell rooted at wsl_path, via the same 'bash -lc'
        invocation run_model() itself uses to launch run_sim - so PATH/
        ~/.profile is checked under the exact conditions the real run will
        use. Returns True only if every command resolves; else logs one
        combined message and returns False.
        """
        missing = []
        for command in commands:
            try:
                result = subprocess.run(
                    ["wsl.exe", "--cd", wsl_path, "--", "bash", "-lc", f"command -v {command}"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=10,
                )
            except subprocess.TimeoutExpired:
                self.log_area.appendPlainText(f"⚠️ Checking for '{command}' inside WSL timed out.\n")
                missing.append(command)
                continue
            except OSError as e:
                self.log_area.appendPlainText(f"⚠️ Could not check for '{command}' inside WSL: {e}\n")
                missing.append(command)
                continue
            if result.returncode != 0 or not result.stdout.strip():
                missing.append(command)

        if missing:
            self.log_area.appendPlainText(
                "⚠️ The following required command(s) were not found on PATH inside "
                "WSL: " + ", ".join(f"'{c}'" for c in missing) + ".\n"
                "Install Palace inside WSL (via apptainer/~/palace.sif, see "
                "https://awslabs.github.io/palace/stable/install/, or 'spack load "
                "palace'), and add the gds2palace scripts folder (run_palace, "
                "combine_snp) to PATH via ~/.profile inside WSL - see "
                "gds2palace's scripts/README.md.\n"
            )
            return False
        return True

    # create_model() and run_model() are app-specific and implemented in
    # each app's CreateModelTab subclass (see setupEM.py / setupThermal.py)


# ---------- MAIN WINDOW (shared base) ----------

class MainWindowBase(QMainWindow):
    """Shared base for the setupEM and setupThermal MainWindow classes.

    Holds the menu bar skeleton, native config (*.simcfg / *.tsimcfg) JSON
    load/save, tab-change validation gating, the *.py model import/export
    machinery, and the version window. App-specific bits (which tabs
    exist, the Simulator menu in setupEM, ports vs. thermal objects data)
    are provided by the subclass via plain attributes/overrides or via the
    small hook methods below.
    """

    TAB_HEADER_COLORS = ["#FFCDD2", "#C8E6C9", "#BBDEFB", "#FFF9C4", "#D1C4E9"]
    # GDS datatypes read by default (the Preferences can change it); setupThermal adds IHP's Activ.mask (1/20)
    DEFAULT_PURPOSE = "0"
    LAYOUT_OBJECTS = "ports"        # what a layout tool defines besides the files, for messages

    def __init__(self):
        super().__init__()
        # let the whole window accept a dropped *.simcfg / *.tsimcfg file,
        # not just the individual file-path fields (see FileDropLineEdit)
        self.setAcceptDrops(True)
        # set by load_configuration_from_file() when the imported *.py model script
        # is detected as an openEMS model (see is_openems_model_script()) - create_model()
        # in setupEM.py/setupThermal.py refuses to write its generated Palace/Elmer
        # code to this exact path, since setupEM can never regenerate an openEMS
        # script. Cleared/reset on every import (of either kind), not just set once.
        self.protected_source_model_path = None
        self.backup_before_overwrite = None
        # normalized (os.path.normcase) output paths that create_model() has already
        # either confirmed overwriting (always asked, see create_model()) or itself
        # written to in this session - so the normal iterative workflow
        # (tweak -> Create Model -> tweak -> Create Model ...) against the same output
        # file only prompts once, not on every click. Session-only, not persisted.
        self.confirmed_overwrite_paths = set()
        # preserve mode: an imported *.py model is edited in place on Create Model,
        # only values changed in the GUI are written (see script_model.py).
        # script_model is the parsed script, preserve_baseline the GUI state it
        # corresponds to; both None when not in preserve mode.
        self.script_model = None
        self.preserve_baseline = None
        self.script_runs = []
        self.piece_set = None       # a split region (piece_set.PieceSet), opened from its <export>.simcfg
        self._script_configs = {}   # {settings file of the script edited in place: its content when read or written here}
        self.current_piece = None   # its row whose settings are in the tabs

    # ---------- Drag & drop native config (*.simcfg/*.tsimcfg) or *.py model file
    # onto the window. Restricted to the "Input Files" tab so it doesn't fire while
    # the user is on another tab; within that tab, the GdsFile/XML fields have their
    # own FileDropLineEdit handling for .gds/.xml and ignore other extensions, so
    # drops on those fields still bubble up here for .simcfg/.tsimcfg/.py.
    def _droppable_file_from_drop(self, event):
        if not event.mimeData().hasUrls():
            return None
        tabs_widget = getattr(self, "tabs_widget", None)
        file_tab = getattr(self, "file_tab", None)
        if tabs_widget is None or file_tab is None or tabs_widget.currentWidget() is not file_tab:
            return None
        valid_suffixes = {"." + self.CONFIG_SUFFIX.upper(), ".PY"}
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path and pathlib.Path(path).suffix.upper() in valid_suffixes:
                return path
        return None

    def dragEnterEvent(self, event):
        if self._droppable_file_from_drop(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if self._droppable_file_from_drop(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        file_path = self._droppable_file_from_drop(event)
        if file_path:
            event.acceptProposedAction()
            self.open_file(file_path)
        else:
            event.ignore()

    # ---------- Menu Bar ----------
    def create_menu_bar(self):
        menu_bar = self.menuBar()
        file_menu = menu_bar.addMenu("&File")

        # browse_action = QAction("Browse Config File...", self)
        self.new_action = QAction("New", self)
        self.new_action.setShortcut(QKeySequence.New)
        self.load_settings_action = QAction("Load Config ...", self)
        self.save_action = QAction("Save Config ...", self)
        # a *.py model: its settings for a new, generated model (Import), or the
        # script itself, with only the changed values written back (Edit in place)
        self.import_model_action = QAction("Import from *.py model ...", self)
        self.edit_model_action = QAction("Edit *.py model in place ...", self)
        # only shown while a script is edited in place, named after it
        self.save_script_action = QAction("Save", self)
        self.save_script_action.setShortcut(QKeySequence.Save)
        self.revert_script_action = QAction("Revert", self)
        self.export_model_action = QAction("Export to *.py model ...", self)
        self.preferences_action = QAction("Preferences ...", self)
        exit_action = QAction("Exit", self)

        # disable export by default, only enable when on Code tab
        self.export_model_action.setEnabled(False)

        self.new_action.triggered.connect(lambda: self.new_configuration())
        self.load_settings_action.triggered.connect(lambda: self.load_configuration_dialog())
        self.save_action.triggered.connect(lambda: self.save_ask_filenamefile())

        self.import_model_action.triggered.connect(lambda: self.import_py_model())
        self.edit_model_action.triggered.connect(lambda: self.edit_py_model())
        self.save_script_action.triggered.connect(lambda: self.save_current_file())
        self.revert_script_action.triggered.connect(lambda: self.revert_script_in_place())
        self.export_model_action.triggered.connect(lambda: self.export_to_python())
        self.preferences_action.triggered.connect(lambda: self.open_preferences_dialog())
        exit_action.triggered.connect(self.close)

        file_menu.addAction(self.new_action)
        file_menu.addSeparator()
        file_menu.addAction(self.load_settings_action)
        file_menu.addAction(self.import_model_action)
        file_menu.addAction(self.edit_model_action)
        # one list for all three, in sections: a file reopens the way it was opened
        self.recent_menu = file_menu.addMenu("Open Recent")
        file_menu.addSeparator()
        file_menu.addAction(self.save_action)
        file_menu.addAction(self.save_script_action)
        file_menu.addAction(self.revert_script_action)
        file_menu.addAction(self.export_model_action)
        self._update_in_place_menu()
        file_menu.addSeparator()
        file_menu.addAction(self.preferences_action)
        file_menu.addSeparator()
        file_menu.addAction(exit_action)
        self._populate_recent_menus()
        self._create_info_bar()

        # hook for app-specific menus (e.g. setupEM's Simulator menu); no-op by default.
        # Placed before Tools so the menu order reads File, Simulator, Tools, Help.
        self.create_additional_menus(menu_bar)

        # Tools menu: shared between setupEM and setupThermal since the stackup XML
        # format (and its Materials list) is common to both, not app-specific
        tools_menu = menu_bar.addMenu("&Tools")
        self.edit_stackup_action = QAction("Edit Stackup XML...", self)
        self.edit_stackup_action.triggered.connect(lambda: self.open_stackup_editor())
        if not GDS2PALACE_SUPPORTS_STACKUP_EDITOR:
            self.edit_stackup_action.setEnabled(False)
            self.edit_stackup_action.setToolTip(
                "Requires a newer gds2palace than is currently installed.\n"
                "Update with: pip install gds2palace --upgrade")
        tools_menu.addAction(self.edit_stackup_action)

        self.layout_preview_action = QAction("Layout Preview...", self)
        self.layout_preview_action.triggered.connect(lambda: self.open_layout_preview())
        tools_menu.addAction(self.layout_preview_action)

        self.simplify_gds_action = QAction("Simplify GDS...", self)
        self.simplify_gds_action.triggered.connect(lambda: self.open_simplify_gds())
        tools_menu.addAction(self.simplify_gds_action)
        self.create_additional_tools_actions(tools_menu)

        # one-time, non-blocking heads-up if gds2palace is too old for some features -
        # deferred so it appears after the window itself, not stalling startup
        if GDS2PALACE_OUTDATED:
            QTimer.singleShot(0, self._warn_if_gds2palace_outdated)

        help_menu = menu_bar.addMenu("&Help")
        self.web_manual1_action = QAction("Documentation gds2palace", self)
        self.web_gds2palace_action = QAction("github gds2palace", self)
        self.web_manual2_action = QAction("github setupEM", self)
        self.web_examples_action = QAction("Examples", self)
        self.version_action = QAction("Version information...", self)
        self.web_gds2palace_action.triggered.connect(lambda: webbrowser.open("https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2"))
        self.web_manual1_action.triggered.connect(lambda: webbrowser.open("https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/blob/main/doc/gds2palace_workflow_userguide.pdf"))
        self.web_manual2_action.triggered.connect(lambda: webbrowser.open("https://github.com/VolkerMuehlhaus/setupEM"))
        self.web_examples_action.triggered.connect(lambda: webbrowser.open("https://github.com/VolkerMuehlhaus/gds2palace_ihp_sg13g2/tree/main/workflow"))
        self.version_action.triggered.connect(lambda: self.show_version())
        help_menu.addAction(self.web_manual1_action)
        help_menu.addAction(self.web_gds2palace_action)
        help_menu.addAction(self.web_manual2_action)
        help_menu.addAction(self.web_examples_action)
        help_menu.addSeparator()
        help_menu.addAction(self.version_action)

    def create_additional_menus(self, menu_bar):
        # Hook for app-specific menus inserted between File and Help menus.
        # No-op by default; setupEM overrides this to add the Simulator menu.
        pass

    def create_additional_tools_actions(self, tools_menu):
        # Hook for app-specific entries at the end of the Tools menu. No-op by default; setupThermal adds
        # Check Elmer Installation (setupEM has it in its Simulator menu).
        pass

    # ---------- solver check: gds2palace's check_palace / check_elmer in a window, see solver_check.py ----------
    def _solver_check_module(self):
        if __package__ in (None, ""):
            import solver_check
        else:
            from . import solver_check
        return solver_check

    def _gds2palace_script(self, name):
        """gds2palace's scripts/<name>.py, or None after telling the user that gds2palace is too old."""
        solver_check = self._solver_check_module()
        script = solver_check.find_script(name)
        if script is None:
            try:
                installed = importlib.metadata.version("gds2palace")
            except importlib.metadata.PackageNotFoundError:
                installed = "unknown"
            QMessageBox.warning(self, "gds2palace too old",
                                f"{name} comes with gds2palace {solver_check.SCRIPTS_MIN_VERSION} and newer; the "
                                f"installed gds2palace is {installed}.\n\nUpdate it with:\n"
                                "pip install -U gds2palace")
        return script

    def check_solver_installation(self, solver, thermal_only=False):
        """Check the installation of 'Palace' or 'Elmer' with gds2palace's smoke test, in a window. Palace runs in
        WSL on Windows, Elmer natively. Without the solver, the window offers the install route of this machine.
        thermal_only: Elmer's thermal model only (setupThermal)."""
        window = getattr(self, "solver_check_window", None)
        if window is not None and window.process.state() != QProcess.NotRunning:
            window.raise_()
            window.activateWindow()
            return None
        solver_check = self._solver_check_module()
        palace = solver == "Palace"
        script = self._gds2palace_script("check_palace" if palace else "check_elmer")
        if script is None:
            return None
        testdata = solver_check.smoke_testdata("palace_smoke" if palace else "elmer_smoke")
        if testdata is None:
            QMessageBox.warning(self, "Test model missing", f"The {solver} smoke test model of gds2palace was not found.")
            return None
        if palace:
            program, arguments = solver_check.check_command(script, testdata, wsl=os.name == "nt")
            where = "in WSL, " if os.name == "nt" else ""
            intro = (f"Solves a small thru line {where}with run_palace on 1 and 2 cores, converts the result with "
                     "combine_snp and compares it with stored values. This checks the Palace installation that "
                     "Start Simulation uses. Run time is no criterion: seconds on a workstation, a minute or more "
                     "on a laptop.")
            kwargs = dict(missing_mark=solver_check.NO_PALACE,
                          missing_text=solver_check.PALACE_MISSING_WINDOWS if os.name == "nt"
                          else solver_check.PALACE_MISSING_LINUX,
                          install=None if os.name == "nt" else self._confirm_palace_install)
        else:
            program, arguments = solver_check.check_command(script, testdata, wsl=False,
                                                            extra=("--thermal-only",) if thermal_only else ())
            models = "a small thermal model" if thermal_only else "a small thermal model and a small EM model"
            intro = (f"Solves {models} with ElmerGrid and ElmerSolver, found as gds2palace finds them (ELMER_HOME, "
                     "else PATH), and compares with stored values"
                     + ("" if thermal_only else "; the EM model also on 2 MPI processes, if mpiexec or mpirun is "
                        "found. Elmer EM models need an Elmer build with the direct solver MUMPS") + ".")
            kwargs = dict(missing_mark=solver_check.NO_ELMER, missing_text=solver_check.ELMER_MISSING)
        if window is not None:
            window.close()
        window = solver_check.SolverCheckDialog(f"Check {solver} Installation", intro, program, arguments,
                                                solver=solver, **kwargs)
        # clear the reference only for this window: the one closed above is destroyed after the new one is stored
        window.destroyed.connect(lambda _=None, w=window: self._forget_solver_check_window(w))
        self.solver_check_window = window
        window.show()
        return window

    def _forget_solver_check_window(self, window):
        if getattr(self, "solver_check_window", None) is window:
            self.solver_check_window = None

    def _confirm_palace_install(self):
        """The install button of the Palace check window (Linux, no Palace found): asks, then returns the command
        that runs gds2palace's install_palace, which ends with the smoke test; None when the user declines."""
        script = self._gds2palace_script("install_palace")
        if script is None:
            return None
        solver_check = self._solver_check_module()
        bin_dir = solver_check.default_bin_dir()
        answer = QMessageBox.question(
            self, "Install Palace",
            "This installs Palace from the pip package palace-solver (about 100 MB download) into the Python "
            f"environment of this program, writes the run_palace command into {bin_dir} and runs the check again. "
            "No sudo is needed. It takes a few minutes.\n\nContinue?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if answer != QMessageBox.Yes:
            return None
        # Start Simulation looks for run_palace on this process's PATH: add the folder for this session if it is
        # missing (install_palace prints the line for ~/.profile, for the next sessions)
        path = os.environ.get("PATH", "")
        if os.path.realpath(bin_dir) not in [os.path.realpath(p) for p in path.split(os.pathsep) if p]:
            os.environ["PATH"] = bin_dir + os.pathsep + path
        return solver_check.install_command(script)

    def _warn_if_gds2palace_outdated(self):
        missing = []
        if not GDS2PALACE_SUPPORTS_STACKUP_EDITOR:
            missing.append("- Editing stackup XML files (Tools > Edit Stackup XML...)")
        if not GDS2PALACE_SUPPORTS_FILE_DESCRIPTION:
            missing.append("- Showing a stackup file's description on the Input Files tab")
        QMessageBox.warning(
            self, "Outdated gds2palace",
            "The installed gds2palace is older than what this version of "
            + getattr(self, "APP_NAME", "this application") + " expects, so these "
            "features are disabled for now:\n\n" + "\n".join(missing)
            + "\n\nEverything else works as usual. To enable these features, update with Help > Version information, or "
              "with:\n  pip install gds2palace --upgrade")

    # ---------- Versions and update ----------
    def show_version(self):
        """Help > Version information: installed and newest versions, and the button for the update."""
        if __package__ in (None, ""):
            from version_window import VersionWindow
        else:
            from .version_window import VersionWindow
        self.version_window = VersionWindow(self)
        self.version_window.show()

    def confirm_model_without_file(self):
        """Before the update restarts the program: offer to save a model that is in no file yet, for example after New or
        an import. Returns False to stay."""
        if self.model_to_reopen() is not None:
            return True
        self._config_fingerprint()      # takes over what is in the tabs
        layout = self.saved_values.get("GdsFile") or ""
        if not layout or layout.endswith("===>"):       # still "Please choose a file ===>"
            return True
        answer = QMessageBox.question(
            self, "Unsaved model", "This model is not saved in a file yet. Save it before the update?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if answer == QMessageBox.Save:
            return bool(self.save_current_file())
        return answer == QMessageBox.Discard

    def model_to_reopen(self):
        """(file, True for a model script edited in place) of what is open: the script, the settings file, or the one of a
        split region. None without a file."""
        if self.script_model is not None:
            return os.path.abspath(self.script_model.path), True
        path = self.piece_set.path if self.piece_set is not None else self._current_config_file()
        return (os.path.abspath(path), False) if path else None

    # ---------- Tab header coloring ----------
    def apply_tab_header_colors(self):
        style = "QTabBar::tab { color: black; font-weight: bold; padding: 10px; }\n"
        for i, color in enumerate(self.TAB_HEADER_COLORS, start=1):
            style += f"QTabBar::tab:nth-child({i}) {{ background: {color}; }}\n"
        self.tabs_widget.setStyleSheet(style)

    # ---------- Tab change handling ----------
    def on_tab_change(self, index):
        # check if we are ready to leave the tab, i.e. all values are valid
        previous_widget = self.tabs_widget.widget(self._previous_index)
        if hasattr(previous_widget, "save_values"):
            if not previous_widget.save_values():
                self.tabs_widget.blockSignals(True)
                self.tabs_widget.setCurrentIndex(self._previous_index)
                self.tabs_widget.blockSignals(False)
                return
        self._previous_index = index

        # check if we switch to the Model editor tab, in that case store all other tabs
        # and regenerate the code preview from their current values (tab count/order
        # differs between apps, e.g. setupThermal has no Frequencies tab, so look up the
        # Code tab's index instead of hardcoding it). This overwrites any manual edits
        # made directly in the Code tab's text box - deliberate, so the preview always
        # reflects the other tabs' current settings (e.g. Input Files' Variable
        # overrides) the moment you switch to Code, not just after Preview/Create Mesh/
        # Start Simulation/Export.
        modeleditor_index = self.tabs_widget.indexOf(self.modeleditor_tab)
        if index == modeleditor_index:
            # edit-in-place mode shows the script itself, with the pending changes
            if not self.show_preserve_preview(self.modeleditor_tab.model_edit):
                self.save_all_tabs()
                self.modeleditor_tab.create_model_text()
        elif self.script_model is not None:
            # keep the unsaved-changes * in the title current
            self.script_has_unsaved_changes()
        # a newer settings file of the same layout (e.g. after an export from KLayout): offer the update
        self.refresh_config_notice()

        # Save model code only when model tab active
        self.export_model_action.setEnabled(index == modeleditor_index)

    # ---------- Tab load/save orchestration ----------
    def load_all_tabs(self):
        # load saved_values into every tab that supports it, generic over
        # however many tabs this app's MainWindow added (apps have different tabs).
        # Skip the Model editor tab: its load_values()/save_values() regenerate the
        # code preview by calling save_all_tabs() on the OTHER tabs, so including it
        # here would recurse into itself.
        for i in range(self.tabs_widget.count()):
            widget = self.tabs_widget.widget(i)
            if widget is self.modeleditor_tab:
                continue
            if hasattr(widget, "load_values"):
                widget.load_values()
        if hasattr(self.modeleditor_tab, "load_values"):
            self.modeleditor_tab.load_values()

    def save_all_tabs(self):
        # save every tab's current values into saved_values; returns False if
        # any tab reported invalid input (mirrors the single-tab save_values() contract).
        # Skip the Model editor tab here too, for the same recursion reason.
        all_ok = True
        for i in range(self.tabs_widget.count()):
            widget = self.tabs_widget.widget(i)
            if widget is self.modeleditor_tab:
                continue
            if hasattr(widget, "save_values"):
                if not widget.save_values():
                    all_ok = False
        return all_ok

    # ---------- User input persistence ----------

    def new_configuration(self):
        """File > New: reset to the same blank state as a freshly started app.
        Mirrors __init__'s startup sequence (empty saved_values, no ports/thermal
        objects, no cached stackup data) rather than loading any file, so every
        field falls back to its built-in/Preferences default exactly like a
        first launch would.
        """
        if not self.confirm_unsaved_script():
            return
        self.hide_info_bar()
        self._stop_preserve_mode()
        self.protected_source_model_path = None
        self.backup_before_overwrite = None
        self.config_file = None                 # a new model: no settings file yet (Ctrl+S asks for one)
        self._config_baseline = None
        self._relative_file_paths = {}
        self.saved_values.clear()
        self.materials_list = None
        self.dielectrics_list = None
        self.metals_list = None
        self.update_target_layer_choices(None)
        self.apply_native_config_data({})
        self.load_all_tabs()
        self.create_model_tab.log_area.clear()
        self.create_model_tab._reset_live_status()
        self._update_in_place_menu()

    def load_user_inputs(self, filename):
        # load of native configuration file
        if os.path.exists(filename):
            try:
                with open(filename, "r") as f:
                    return json.load(f)
            except Exception:
                QMessageBox.warning(self, "Error", f"Failed to load config from {filename}")
                return {}
        return {}

    def _open_dialog_folder(self):
        """Where Load Config / Import / Edit in place start: the folder of the script edited in place or of the
        settings file loaded last, else of the GDSII file; '' (the process' working folder) if there is none.
        Started from a layout tool, that working folder is the tool's, not the one of its export."""
        candidates = [getattr(getattr(self, "script_model", None), "path", None),
                      getattr(self, "user_inputs_file", None), self.saved_values.get("GdsFile")]
        for path in candidates:
            if path and os.path.isdir(os.path.dirname(os.path.abspath(path))):
                return os.path.dirname(os.path.abspath(path))
        return ""

    def load_configuration_dialog(self):
        file_path, _ = QFileDialog.getOpenFileName(self, "Select Config File", self._open_dialog_folder(),
                                                   filter=f"*.{self.CONFIG_SUFFIX};;Python model code *.py")
        # we can load JSON or Python models, decide which suffix we have
        if file_path:
            self.open_file(file_path)

    def _warn_wrong_app_file(self, file_path, owner_app):
        owner_kind = next(kind for kind, app in MODEL_KIND_APPS.items() if app == owner_app)
        QMessageBox.warning(
            self, "Wrong application",
            f"'{os.path.basename(file_path)}' is a {owner_app} configuration file, which sets up "
            f"{MODEL_KIND_DESCRIPTIONS[owner_kind]}. This is {self.APP_NAME}.\n\n"
            f"Open the file with {owner_app} instead.")

    def load_configuration_from_file(self, file_path, in_place=False, ask_unsaved=True, quiet=False,
                                     script_choice=None):
        # in_place: *.py only, from edit_py_model() - edit this script in
        # place (preserve mode) instead of importing its values for a new script.
        # ask_unsaved: offer to save a script edited in place first (False for Revert / Reload)
        # quiet: a piece of a split region (piece_set.py): no "Loaded" message, no question which model to continue
        # with (its own script if Create Model wrote the file with it, else the file), the set stays open
        # script_choice: "script" or "config" answers the question whether to continue with the model script
        # linked to the settings file (command line --continue-with-script / --start-from-config); None: setupEM
        # decides, and asks only if the two have other settings
        saved_values = self.saved_values
        unlinked_note = ""
        if file_path:
            if not os.path.isfile(file_path):
                # e.g. a recent file that was moved; said as that, not as "Unknown data format" further down
                QMessageBox.warning(self, "File not found", f"File not found:\n{file_path}")
                return
            if ask_unsaved and not self.confirm_unsaved_script():
                return

            def leave_current_script():
                # only once the file is accepted - a wrong-app file that's refused
                # leaves a script edited in place as it was
                self.hide_info_bar()
                self._stop_preserve_mode()
                self.protected_source_model_path = None
                self.backup_before_overwrite = None

            extension = pathlib.Path(file_path).suffix
            # *.simcfg is setupEM's, *.tsimcfg setupThermal's - tell the user which
            # app a file belongs to instead of a generic failure
            other_app_suffixes = {"." + app_suffix.upper(): app for app_suffix, app in
                                   (("simcfg", "setupEM"), ("tsimcfg", "setupThermal"))
                                   if app != self.APP_NAME}
            if extension.upper() in other_app_suffixes:
                self._warn_wrong_app_file(file_path, other_app_suffixes[extension.upper()])
            elif self.CONFIG_SUFFIX.upper() in extension.upper():
                # regular data storage
                data = self.load_user_inputs(file_path)
                if data.get("application", "") != self.APP_NAME and \
                        data.get("application", "") in MODEL_KIND_APPS.values():
                    self._warn_wrong_app_file(file_path, data["application"])
                    return
                if self._refuse_unsupported(file_path, data, "The file was not opened."):
                    return
                if data.get("application", "") == self.APP_NAME and not quiet:
                    if __package__ in (None, ""):
                        from piece_set import is_set_file
                    else:
                        from .piece_set import is_set_file
                    if is_set_file(data):
                        self._open_piece_set(file_path, data)
                        return
                    if self.piece_set is not None:
                        self.piece_set = None       # another file: the split region is closed
                        self.current_piece = None
                        self.script_runs = []
                        self.create_model_tab.refresh_runs_table()
                if quiet and self.script_model is not None:
                    leave_current_script()          # another piece: its own script, if it has one
                if data.get("application", "") == self.APP_NAME and self.config_update_supported():
                    if self.script_model is not None:
                        # a script is edited in place: update it from this config, or open the config instead
                        choice = self._ask_update_script_from_config(file_path, data)
                        if choice == "cancel":
                            return
                        if choice == "update":
                            self._update_script_from_config(file_path, data)
                            return
                    else:
                        # the model script linked to this settings file has the settings made in setupEM since
                        script, written_with = self._model_script_for_config(file_path, data)
                        if script is None:
                            choice = "config"
                            if not quiet:
                                unlinked_note = self._unlinked_scripts_note(file_path, data)
                        elif script_choice in ("script", "config"):
                            choice = script_choice
                        elif written_with:
                            choice = "script"       # Create Model wrote the config with this script: no question
                        elif quiet:
                            choice = "config"
                        else:
                            differences = self._script_config_differences(file_path, data, script)
                            if differences == []:
                                choice = "script"   # the same settings: continuing with the script loses nothing
                            else:
                                choice = self._ask_continue_with_script(file_path, script, differences)
                        if choice == "cancel":
                            return
                        if choice == "script":
                            self.load_configuration_from_file(script, in_place=True, ask_unsaved=False, quiet=quiet)
                            if self.script_model is not None:
                                self.user_inputs_file = file_path   # Create Model keeps the link (model_script)
                                self.hide_info_bar()
                                self._update_script_from_config(file_path, data)
                            return
                leave_current_script()
                self.user_inputs_file = file_path
                if data.get("application", "") == self.APP_NAME:
                    # update internal data structure
                    saved_values.clear()
                    saved_values.update(data.get("saved_values"))
                    # a relative GdsFile/SubstrateFile is taken from this settings file's folder (and saved
                    # relative again); paths saved on a different OS/network-drive mapping often don't resolve
                    # here - fall back to a same-named file next to this settings file before populating the
                    # tabs with them
                    folder = os.path.dirname(os.path.abspath(file_path))
                    stored = {key: saved_values.get(key) for key in FILE_KEYS}
                    path_messages = resolve_missing_file_paths(saved_values, folder)
                    self._relative_file_paths = relative_file_paths(stored, saved_values, folder)
                    # update ports/thermal objects, separate from the other internal data
                    self.apply_native_config_data(data)
                    self.load_all_tabs()
                    self._add_recent_file(RECENT_SETTINGS_KEY, file_path)
                    self.config_file = file_path    # Ctrl+S saves to this file
                    self._mark_config_saved()       # the baseline for unsaved changes
                    if not quiet:
                        # in the log, not a message box: nothing to decide, and a box blocks a start with no display
                        log_area = self.create_model_tab.log_area
                        log_area.clear()
                        self.create_model_tab._reset_live_status()
                        log_area.appendPlainText(f"Config loaded from {shorten_path_for_display(file_path)}")
                        for message in path_messages:
                            log_area.appendPlainText(message)
                        if unlinked_note:
                            log_area.appendPlainText(unlinked_note)
                        log_area.appendPlainText("")
                    if not quiet and data.get("piece_of"):
                        self.create_model_tab.log_area.appendPlainText(
                            f"This is piece {data.get('piece')} of a split region. Open {data['piece_of']} to run "
                            "all pieces and join their results.\n")
                else:
                    QMessageBox.information(self, "Failed", "Unknown data format")
            elif extension.upper() == ".PY":
                script_kind = detect_model_script_kind(file_path)
                if script_kind is not None and script_kind != self.MODEL_KIND:
                    answer = QMessageBox.question(
                        self, "Import Model",
                        f"'{os.path.basename(file_path)}' looks like a model script for "
                        f"{MODEL_KIND_DESCRIPTIONS[script_kind]}, but {self.APP_NAME} sets up "
                        f"{MODEL_KIND_DESCRIPTIONS[self.MODEL_KIND]}.\n\n"
                        f"Use {MODEL_KIND_APPS[script_kind]} for this file. Importing it here "
                        "would only pick up the settings that both share (GDSII file, "
                        "stackup, frequencies ...) and none of its "
                        f"{'heat sources/boundaries' if script_kind == MODEL_KIND_THERMAL else 'ports'}.\n\n"
                        "Import anyway?",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                    if answer != QMessageBox.Yes:
                        return
                leave_current_script()
                self.config_file = None         # a model from a script: no settings file for Ctrl+S to write
                self._config_baseline = None
                self._relative_file_paths = {}
                self._update_in_place_menu()
                if not quiet and self.piece_set is not None:
                    self.piece_set = None       # another model: the split region is closed
                    self.current_piece = None
                    self.script_runs = []
                    self.create_model_tab.refresh_runs_table()
                import_mapping = {
                    "gds_filename": "GdsFile",
                    "XML_filename": "SubstrateFile",
                    "GdsFile": "GdsFile",
                    "purpose": "purpose",
                    "cellname": "cellname",
                    "variable_overrides": "variable_overrides",
                    "SubstrateFile": "SubstrateFile",
                    "merge_polygon_size": "merge_polygon_size",
                    "preprocess_gds": "preprocess_gds",
                    "margin": "margin",
                    "air_around": "air_around",
                    "boundary": "boundary",
                    "fstart": "fstart",
                    "fstop": "fstop",
                    "fstep": "fstep",
                    "fpoint": "fpoint",
                    "fdump": "fdump",
                    "refined_cellsize": "refined_cellsize",
                    "refined_cellsize_override": "refined_cellsize_override",
                    "cells_per_wavelength": "cells_per_wavelength",
                    "meshsize_max": "meshsize_max",
                    "adaptive_mesh_iterations": "adaptive_mesh_iterations",
                    "amr_tol": "amr_tol",
                    "amr_max_dof": "amr_max_dof",
                    "adaptive_mesh_conformal": "adaptive_mesh_conformal",
                    "order": "order",
                    "conductor_model": "conductor_model",
                    # scripts from gds2palace before 0.9.0, mapped to conductor_model in MeshTab.load_values()
                    "filled_metals": "filled_metals",
                    "fill_factor_correction": "fill_factor_correction",
                    "iterative": "iterative",
                    # Elmer thermal: heat flux and temperature gradient in the result file
                    "heat_flux_output": "heat_flux_output",
                    "complex_coarse_solve": "complex_coarse_solve",
                    "solver_maxits": "solver_maxits",
                    "solver_tol": "solver_tol",
                    "ELMER_MPI_THREADS": "ELMER_MPI_THREADS",
                    # port walls (the Ports tab's Port walls group): read back, or a script edited in place
                    # forgets them although it keeps them
                    "port_wall_extension": "port_wall_extension",
                    "reference_plane_shift": "reference_plane_shift",
                    "deembedding_length": "deembedding_length",
                    # a piece of a split region: its stretch of a region port wall without a port, moved with it
                    "wall_extension": "wall_extension",
                }

                # remove old settings, so that we don't keep old values that don't exist in loaded file
                saved_values.clear()
                # set values that are not included in import
                saved_values["unit"] = 1e-6
                saved_values["purpose"] = [0]
                # a script without settings['fill_factor_correction'] runs without the correction (gds2palace's
                # default): keep that, the File tab's default is for new models and settings files without it
                saved_values["fill_factor_correction"] = False

                # check what directory the Python code is in, we might use that to prefix gdsfile and XML file
                modelcode_path = os.path.dirname(file_path)

                # values that can't be resolved here, e.g. a loop variable in a sweep
                # script (variable_overrides = {'Temp_Celsius': Temp_Celsius} inside
                # "for Temp_Celsius in ..."): skipped and listed, instead of a crash
                unresolved = []
                try:
                    script = ScriptModel.from_file(file_path)
                except (SyntaxError, ValueError, OSError, UnicodeDecodeError):
                    script = None
                # Import runs the script with gds2palace's slow steps replaced
                # (script_probe.py), so it gets what gds2palace would get, also
                # values and ports the script computes (e.g. in a loop). Edit in
                # place reads the text: it must know where each value is written.
                probe = None
                if not in_place and script is not None and not is_openems_model_script(file_path):
                    QApplication.setOverrideCursor(Qt.WaitCursor)
                    try:
                        probe = probe_script(file_path)
                    finally:
                        QApplication.restoreOverrideCursor()
                self._import_probe = probe if probe is not None and probe.ok else None
                if self._import_probe is not None:
                    self._import_values_from_probe(probe, set(import_mapping.values()),
                                                   modelcode_path, unresolved)
                    imported_parameters = {}
                elif script is not None:
                    # read with the same parser that edits a script in place, so the
                    # GUI shows exactly the values Save would find and write back
                    self._import_values_from_script(script, set(import_mapping.values()),
                                                    modelcode_path, unresolved)
                    imported_parameters = {}
                else:
                    # not valid Python: the older line-based reader, which resolves
                    # simple module-level variables/expressions (settings['fstart'] =
                    # ftarget) - see collect_module_level_constants() / resolve_value_text()
                    known_constants = collect_module_level_constants(file_path)
                    imported_parameters = parse_assignments(file_path)
                for import_key, import_value in imported_parameters.items():
                        if import_key in import_mapping.keys():
                            if import_key not in import_value:  # skip the section where key might appear in different context
                              # get the internal name for this variable
                              varname = import_mapping.get(import_key, '')
                              try:
                                if varname in ("fpoint", "fdump"):
                                    # same Hz-in-code / GHz-in-GUI unit split as fstart/fstop/fstep below,
                                    # just per-element since these are lists - but a script may also
                                    # assign a bare scalar here (e.g. "settings['fpoint'] = faked_dc"
                                    # instead of "[faked_dc]"), so normalize to a list first
                                    values = resolve_value_text(import_value, known_constants)
                                    if not isinstance(values, (list, tuple)):
                                        values = [values]
                                    saved_values[varname] = [f / 1e9 for f in values]
                                elif varname == "purpose":
                                    # scalar or list in the script, always a flat list here
                                    # (stripping "[]" and resolving would give a tuple for
                                    # [0, 35, 4], which then never matched any datatype)
                                    try:
                                        value = resolve_value_text(import_value, known_constants)
                                    except (SyntaxError, ValueError, TypeError, ZeroDivisionError):
                                        value = import_value
                                    saved_values[varname] = normalize_purpose_list(value)
                                elif varname in ("variable_overrides", "refined_cellsize_override"):
                                    saved_values[varname] = resolve_value_text(import_value, known_constants)
                                elif varname in ["gds_filename", "XML_filename", "GdsFile", "SubstrateFile"]:
                                    # a relative path in the script is relative to the script's
                                    # folder (also "../XML_stackup/..."), not to setupEM's own
                                    # working directory
                                    if not is_absolute_path(import_value):
                                        import_value = os.path.normpath(
                                            os.path.join(modelcode_path, import_value)).replace('\\', '/')
                                    saved_values[varname] = import_value
                                elif varname != '':
                                    raw = import_value.strip("[]")
                                    if varname in ['fstart', 'fstop', 'fstep']:
                                        saved_values[varname] = float(resolve_value_text(raw, known_constants)) / 1e9
                                    elif varname == 'ELMER_MPI_THREADS':
                                        # MeshTab.load_values() does numeric comparisons
                                        # on this value directly, so it must be an int,
                                        # not the raw string parsed from the .py file
                                        saved_values[varname] = int(resolve_value_text(raw, known_constants))
                                    else:
                                        # not resolvable (e.g. a loop variable, settings['order'] =
                                        # order): handled below, the field keeps its default - the
                                        # raw text "order" would only be an invalid entry in a
                                        # number field
                                        saved_values[varname] = resolve_value_text(raw, known_constants)
                              except (SyntaxError, ValueError, TypeError, ZeroDivisionError, KeyError):
                                unresolved.append((varname or import_key, f"computed by the script: {import_value}"))

                # GdsFile/SubstrateFile paths saved on a different OS/network-drive mapping
                # often don't resolve here even as a full absolute path (the bare-relative-
                # path fallback above only fires when there's no directory component at
                # all) - fall back to a same-named file next to this model script instead
                script_paths = {key: saved_values.get(key) for key in ("GdsFile", "SubstrateFile")}
                path_messages = resolve_missing_file_paths(saved_values, modelcode_path)
                # the paths swapped here are not what the script says: edited in place, the script gets the
                # path the GUI shows (see _start_preserve_mode)
                self._swapped_script_paths = {key: path for key, path in script_paths.items()
                                              if path and saved_values.get(key) != path}
                for key, label in (("GdsFile", "GDSII file"), ("SubstrateFile", "Stackup file")):
                    path = saved_values.get(key)
                    if path and not os.path.isfile(path):
                        path_messages.append(f"⚠️ {label} not found: {path}")

                is_openems_import = is_openems_model_script(file_path)

                # where Create Model writes. Same folder as the opened script in both
                # cases, so its relative GDS / XML paths still work.
                saved_values['sim_path'] = os.path.dirname(file_path).replace('\\', '/')
                if in_place:
                    # edit-in-place mode: the output is always this script itself;
                    # trusted right away, so Create Model doesn't also ask "this will
                    # overwrite an existing file" for the very file being edited
                    saved_values['model_basename'] = pathlib.Path(file_path).stem
                    self.protected_source_model_path = None
                    self.backup_before_overwrite = None
                    self.confirmed_overwrite_paths.add(os.path.normcase(os.path.abspath(file_path)))
                else:
                    # a new model from the script's settings: as setupEM always did,
                    # Create Model writes it back into the opened script - unless the
                    # "Ask before reusing..." preference is on and the user says no,
                    # or it's an openEMS script (setupEM can't regenerate those), then
                    # it goes next to it as <script>_new.py and the script is protected.
                    # A script setupEM didn't generate is backed up before the first
                    # overwrite (see CreateModelTabBase.write_model_code()).
                    reuse = not is_openems_import
                    if reuse and get_preference_bool(self.APP_NAME, "confirm_reuse_import_filename", False):
                        reuse = QMessageBox.question(
                            self, "Import from *.py model",
                            f"Use {os.path.basename(file_path)} as the output file for this model too?\n\n"
                            "Yes: Create Model overwrites it (a backup copy is kept).\n"
                            f"No: the new model is written as {pathlib.Path(file_path).stem}_new.py.",
                            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) == QMessageBox.Yes
                    if reuse:
                        saved_values['model_basename'] = pathlib.Path(file_path).stem
                        self.protected_source_model_path = None
                        self.confirmed_overwrite_paths.add(os.path.normcase(os.path.abspath(file_path)))
                        self.backup_before_overwrite = (None if is_setupem_generated(file_path)
                                                        else os.path.abspath(file_path))
                    else:
                        saved_values['model_basename'] = pathlib.Path(file_path).stem + "_new"
                        self.protected_source_model_path = os.path.abspath(file_path)

                # read port/thermal assignments in workflow syntax for gds2palace Python code, and
                # apply any app-specific post-import state (e.g. setupEM's simulator mode);
                # definitions it can't import are added to self._import_notes
                self._import_notes = []
                self.apply_python_import_data(file_path)

                self.load_all_tabs()

                # everything not imported / not editable: (name, reason), shown as one
                # short line in the dialog and in full in the Create Model log
                not_editable = []
                name = os.path.basename(file_path)
                if in_place:
                    not_editable = self._start_preserve_mode(file_path)
                    status = f"Editing {name}"
                else:
                    status = f"New model {saved_values['model_basename']} from the settings of {name}"
                # Revert / Reload re-open the same script, that's not a new recent entry
                if ask_unsaved:
                    self._add_recent_file(RECENT_EDIT_KEY if in_place else RECENT_MODEL_KEY, file_path)
                known = {key for key, _reason in not_editable}
                for key, reason in unresolved + self._import_notes:
                    if key not in known:
                        not_editable.append((key, reason))
                        known.add(key)

                # no popup: one status bar line, the details in the Create Model log
                # (greyed-out fields show what the script sets itself, see
                # _grey_out_script_settings())
                self.create_model_tab.log_area.clear()
                self.create_model_tab._reset_live_status()
                log_lines = [status + "."]
                if is_openems_import:
                    log_lines.append("It is an openEMS script: setupEM writes a new Palace/Elmer model "
                                     "from its settings, the openEMS script is not changed.")
                if not in_place:
                    output = f"{saved_values['model_basename']}.py"
                    if output == name:
                        keep = (", a backup copy of it is kept first"
                                if getattr(self, "backup_before_overwrite", None) else "")
                        log_lines.append(f"Create Model writes the generated script over {name}{keep}.")
                    else:
                        log_lines.append(f"Create Model writes {output} next to {name}, which itself is not changed.")
                    can_edit = not self._in_place_problem(file_path)
                    edit = (lambda path=file_path: self.edit_py_model(path)) if can_edit else None
                    if self._import_probe is not None:
                        log_lines.append(f"Read by running {name} up to {probe.create_call}() "
                                         "(no GDSII file read, no mesh).")
                        if script is not None and script.builds_in_loop:
                            log_lines.append("The script builds several models (a loop), "
                                             "the import uses the first one.")
                    elif probe is not None:
                        log_lines.append(f"Running {name} to read it failed ({probe.error}), "
                                         "its values were read from the script text instead.")
                        self.show_info_bar(
                            f"Could not run {name} to read it ({probe.error}). Its values were read "
                            "from the script text instead, see the Create Model log for any that are missing.",
                            "Edit in place instead" if can_edit else "", edit)
                    if not is_setupem_generated(file_path) and can_edit:
                        log_lines.append(f"{name} has its own code (loops, comments). To keep it as it is, "
                                         "use File > Edit *.py model in place instead.")
                        if probe is None or probe.ok:
                            self.show_info_bar(
                                f"{name} has its own code (loops, comments). Import uses only its settings "
                                "for a new, generated script.",
                                "Edit in place instead", edit)
                log_lines.extend(path_messages)
                if not_editable:
                    log_lines.append("Set by the script, not editable here:" if in_place else
                                     "Computed by the script:")
                    log_lines.extend(f"  {key}: {reason}" for key, reason in not_editable)
                self.create_model_tab.log_area.appendPlainText("\n".join(log_lines) + "\n")
                if path_messages or not_editable:
                    status += " - see the log on the Create Model tab"
                self.statusBar().showMessage(status, 15000)
                if in_place:
                    self.refresh_config_notice()

            else:
                QMessageBox.information(self, "Error", f"Could not load file {file_path}")

    def _import_values_from_script(self, script, keys, modelcode_path, unresolved):
        """Fill saved_values from a parsed model script (ScriptModel), in GUI
        units: GHz instead of Hz, purpose as a flat list, paths relative to the
        script resolved. A value the script computes (e.g. from a loop variable)
        is added to unresolved and keeps its default."""
        saved_values = self.saved_values
        for key in sorted(keys):
            site = script.site(key)
            if site is None:
                continue
            if not site.resolved:
                unresolved.append((key, site.reason or "computed by the script, default shown"))
                continue
            if site.reason.startswith("swept"):
                # a sweep in the script: the GUI shows (and a new model uses) the first value
                unresolved.append((key, site.reason + ", the first value is shown"))
            try:
                saved_values[key] = self._import_value(key, site.value, modelcode_path)
            except (TypeError, ValueError):
                unresolved.append((key, f"not a valid value: {script.source(site.node)}"))

    def _import_values_from_probe(self, probe, keys, modelcode_path, unresolved):
        """Fill saved_values from a run of the script (script_probe.py), in GUI units."""
        for key in sorted(keys):
            if key not in probe.values:
                continue
            try:
                self.saved_values[key] = self._import_value(key, probe.values[key], modelcode_path)
            except (TypeError, ValueError):
                unresolved.append((key, f"not a valid value: {probe.values[key]!r}"))
        unresolved.extend((key, reason) for key, reason in probe.notes if key in keys)

    @staticmethod
    def _import_value(key, value, modelcode_path):
        """A value from a model script (Hz, paths relative to the script) in GUI
        units: GHz, purpose as a flat list, absolute paths."""
        if key in ("fpoint", "fdump"):
            values = value if isinstance(value, (list, tuple)) else [value]
            return [float(f) / 1e9 for f in values]
        if key in ("fstart", "fstop", "fstep"):
            return float(value) / 1e9
        if key == "purpose":
            return normalize_purpose_list(value)
        if key == "ELMER_MPI_THREADS":
            return int(value)
        if key in ("GdsFile", "SubstrateFile"):
            value = str(value)
            if not is_absolute_path(value):
                value = os.path.normpath(os.path.join(modelcode_path, value)).replace('\\', '/')
            return value
        if isinstance(value, tuple):
            return list(value)
        return value

    # ---------- Preserve mode: edit an imported *.py model in place ----------

    # tools whose scripts this app can patch (set by the subclass), and settings
    # that are only GUI/run control and never written into the script
    PRESERVE_TOOLS = ()
    PRESERVE_IGNORE_KEYS = ("model_basename", "sim_path", "preview_only", "no_preview")

    def preserve_objects(self):
        """Hook: current ports / thermal objects as a list of dicts."""
        return []

    def preserve_object_kwargs(self, baseline_objects, current_objects):
        """Hook: patch_script() keyword arguments for the ports / thermal objects."""
        return {}

    def preserve_create_call(self):
        """Hook: the workflow function the current settings need (create_palace, ...)."""
        return None

    def preserve_extra(self, baseline_values, current_values):
        """Hook: (extra ignore keys, raw_values dict) for app-specific settings."""
        return (), {}

    def _preserve_snapshot(self):
        return {"values": copy.deepcopy(dict(self.saved_values)),
                "objects": copy.deepcopy(self.preserve_objects()),
                "create_call": self.preserve_create_call()}

    # ---------- Update a script edited in place from a settings file of the same layout ----------
    # A layout tool (e.g. the KLayout plug-in klayout_em_export) writes the GDS file and a settings file next to
    # it, and writes both again when the layout changes. The model script holds everything set later (Create Model
    # also copies the settings to <model>.simcfg, write_model_config). So the settings that belong to the layout
    # (ports, GDS file, stackup, cell, purpose) come from the settings file, everything else stays as in the
    # script. See config_update.py.

    def config_update_supported(self):
        """Hook: True if this app can update a script edited in place from its settings file."""
        return False

    def config_update_differences(self, data, base_dir):
        """Hook: readable differences between the current settings and the layout part of data (a loaded
        settings file from base_dir), [] if none. The caller saves the tabs first if needed."""
        return []

    def apply_layout_objects(self, data):
        """Hook: the ports (setupEM) or the heat sources and boundaries (setupThermal) of data into their tab."""
        raise NotImplementedError

    def apply_config_update(self, data, base_dir):
        """Take the layout part of data (ports or heat sources, GDS file, stackup, cell and purpose) into the tabs;
        everything else stays."""
        self.save_all_tabs()        # what was just typed is shown again below
        saved = data.get("saved_values") or {}
        layout = {key: saved[key] for key in LAYOUT_KEYS if key in saved}
        for key in ("GdsFile", "SubstrateFile"):
            if layout.get(key):
                layout[key] = join_path(base_dir, layout[key]).replace("\\", "/")
        resolve_missing_file_paths(layout, base_dir)
        self.saved_values.update(layout)
        self.apply_layout_objects(data)
        self.load_all_tabs()
        self.save_all_tabs()

    def _refuse_unsupported(self, file_path, data, consequence):
        """True, with a message, if the settings file needs something that this program can't do."""
        problem = unsupported(data, self.APP_NAME)
        if problem:
            QMessageBox.warning(self, "Load Config", f"{os.path.basename(file_path)} {problem}. {consequence}")
        return bool(problem)

    def _update_script_from_config(self, file_path, data):
        """Take the layout part of a settings file into the script edited in place (written on Create Model or
        Save, like every change in edit-in-place mode)."""
        if self._refuse_unsupported(file_path, data, "Nothing was taken from it."):
            return
        self.apply_config_update(data, os.path.dirname(os.path.abspath(file_path)))
        self._remember_script_config(file_path, data)
        dirty = self.script_has_unsaved_changes()
        if self.tabs_widget.currentWidget() is self.modeleditor_tab:
            self.show_preserve_preview(self.modeleditor_tab.model_edit)
        self.show_info_bar(f"Ports and layout settings taken from {os.path.basename(file_path)}. "
                           + ("Create Model or File > Save writes them into the script." if dirty
                              else "The script already had them.")
                           + " " + port_wall_note(self.saved_values, data.get("saved_values") or {}))

    def _ask_update_script_from_config(self, file_path, data):
        """Loading a settings file while a script is edited in place: "update", "new" or "cancel"."""
        self.save_all_tabs()
        differences = self.config_update_differences(data, os.path.dirname(os.path.abspath(file_path)))
        name, script = os.path.basename(file_path), os.path.basename(self.script_model.path)
        if differences:
            found = (f"{name} has other ports or layout settings than the script:\n  "
                     + "\n  ".join(differences[:8]) + ("\n  ..." if len(differences) > 8 else ""))
        else:
            found = f"{name} has the same ports and layout settings as the script."
        box = QMessageBox(self)
        box.setWindowTitle("Load Config")
        box.setIcon(QMessageBox.Question)
        box.setText(f"You are editing {script} in place.\n\n{found}\n\n"
                    "Update the script from it: ports, GDSII file, stackup, cell and purpose come from the "
                    "config, everything else (frequencies, mesh, your own code) stays.\n\n"
                    "Open it as a new model: leave the script, the config's settings replace all.")
        update = box.addButton("Update the script from it", QMessageBox.AcceptRole)
        new = box.addButton("Open it as a new model", QMessageBox.ActionRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(update)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return "update" if clicked is update else "new" if clicked is new else "cancel"

    def _model_script_for_config(self, file_path, data):
        """(script, written_with) of the model script the settings file is linked to and that can be edited in place,
        else (None, False). written_with: Create Model wrote the settings file together with the script; else the
        file names the script as "model_script" (Create Model of a model opened from it, see
        _link_config_to_script). The script holds the settings made in setupEM after the settings file was last
        saved; the settings file itself is written again by the layout tool on every export, so it is usually the
        newer file and its age says nothing. A script that only reads the same GDS file is not linked (see
        _unlinked_scripts_note)."""
        for script, written_with in linked_scripts(file_path, data):
            if not self._in_place_problem(script):
                return script, written_with
        return None, False

    def _unlinked_scripts_note(self, file_path, data):
        """A line for the log about model scripts that read the settings file's GDS file but are not linked to it
        (e.g. made before setupEM 0.18.1 under another name), "" if there are none: setupEM no longer guesses that
        such a script is the model."""
        saved = data.get("saved_values") or {}
        gds = saved.get("GdsFile")
        if not gds:
            return ""
        base = os.path.dirname(os.path.abspath(file_path))
        gds = os.path.join(base, gds)
        folders = [base, os.path.dirname(os.path.abspath(gds))]
        if saved.get("sim_path"):
            folders.append(os.path.join(base, saved["sim_path"]))
        names = [os.path.basename(s) for s in model_scripts(gds, folders) if not self._in_place_problem(s)]
        if not names:
            return ""
        listed = ", ".join(names[:3]) + (", ..." if len(names) > 3 else "")
        return (f"{listed} also read{'s' if len(names) == 1 else ''} this layout. To continue with "
                f"{'it' if len(names) == 1 else 'one of them'}: File > Edit *.py model in place. Create Model links "
                f"the script it writes to {os.path.basename(file_path)}, so that it is opened with it next time.")

    def _script_config_differences(self, file_path, data, script):
        """The settings in which the script and the settings file differ (settings_differences), [] if none, None if
        that can't be told (the script was changed after Create Model saved its settings with it)."""
        snapshot = model_settings_snapshot(script, "." + self.CONFIG_SUFFIX, self.APP_NAME)
        if snapshot is None:
            return None
        return settings_differences(snapshot, data)

    def _script_config_files(self, script_path):
        """[(path, data, whole)] of the settings files that hold the model together with script_path. whole: the one
        Create Model wrote with it (<model>.simcfg, "written_with"), it has all settings. The others name the script
        ("model_script"): the file the model was opened from, and the layout tool's export of the same GDS file."""
        suffix = "." + self.CONFIG_SUFFIX.lower()
        script_path = os.path.abspath(script_path)
        own = os.path.splitext(script_path)[0] + suffix
        gds = join_path(os.path.dirname(script_path), self.saved_values.get("GdsFile") or "")
        candidates = [own]
        if getattr(self, "piece_set", None) is None:        # a split region's file is not that of one piece
            candidates += [getattr(self, "user_inputs_file", None), os.path.splitext(gds)[0] + suffix]
        found = []
        for path in candidates:
            if not path or not path.lower().endswith(suffix) or any(same_path(path, p) for p, _, _ in found):
                continue
            data = self._read_config(path) if os.path.isfile(path) else None
            if data is None or data.get("application") != self.APP_NAME:
                continue
            link = next(iter(linked_scripts(path, data)), None)     # the one that opening the file continues with
            if link is None or not same_path(link[0], script_path) or link[1] != same_path(path, own):
                continue
            file_gds = (data.get("saved_values") or {}).get("GdsFile")
            if link[1] or file_gds and same_path(file_gds, gds, os.path.dirname(os.path.abspath(path))):
                found.append((path, data, link[1]))
        return found

    def _layout_objects_struct(self, data):
        """The ports (setupEM) or heat sources and boundaries (setupThermal) for a settings file with the content data.
        If the script edited in place computes some of them, the tab doesn't have them all: then those of the file stay,
        because a layout tool takes a port that is missing there for removed."""
        struct = {key: value for key, value in self.native_config_extra_struct().items() if key in ("ports", "thermal")}
        model = getattr(self, "script_model", None)
        if model is not None and not all(c.static for c in model.ports + model.thermal):
            struct = {key: data[key] if key in data else value for key, value in struct.items()}
        return struct

    def _write_linked_configs(self, script_path):
        """The ports and layout settings of the model into the settings files that name the script: opening such a file
        takes them from there, and so does the next export of a layout tool, which keeps what was changed here.
        Returns the names of the files that could not be written."""
        failed = []
        for path, data, whole in self._script_config_files(script_path):
            if whole:
                continue                                            # write_model_config
            folder = os.path.dirname(os.path.abspath(path))
            new = {**data, **self._layout_objects_struct(data)}
            if layout_differences(self.saved_values, data["saved_values"], folder):
                values = self._portable_values(path)
                new["saved_values"] = {**data["saved_values"], **{key: values[key] for key in LAYOUT_KEYS if key in values}}
            if new != data:
                try:
                    with open(path, "w", encoding="utf-8") as f:
                        json.dump(new, f, indent=4)
                except OSError:
                    failed.append(os.path.basename(path))
                    continue
            self._remember_script_config(path, new)
        return failed

    def _save_script_configs(self, script_path):
        """File > Save of a script edited in place: its settings files get what was saved in the script."""
        files = self._script_config_files(script_path)
        if not files:
            return
        failed = [] if not any(whole for _, _, whole in files) or self.write_model_config(script_path) else \
            [os.path.basename(files[0][0])]
        failed += self._write_linked_configs(script_path)
        log = self.create_model_tab.log_area
        written = [os.path.basename(path) for path, _, _ in files if os.path.basename(path) not in failed]
        if written:
            log.appendPlainText(f"Settings saved with it: {', '.join(written)}\n")
        if failed:
            log.appendPlainText(f"⚠️ Could not save {', '.join(failed)}.\n")

    # What the settings files of the script had when they were read or written here: what is different in the file after
    # that was changed by another program, e.g. by the next export of a layout tool.

    def _remember_script_config(self, path, data):
        self._script_configs[os.path.normcase(os.path.abspath(path))] = data

    def _remember_script_configs(self):
        """A script was opened for editing in place"""
        self._script_configs = {}
        script = self.script_model.path
        for path, data, _ in self._script_config_files(script) if script else ():
            newer = os.path.getmtime(path) > os.path.getmtime(script)
            if not newer or not self.config_update_differences(data, os.path.dirname(os.path.abspath(path))):
                self._remember_script_config(path, data)

    def _changed_script_config(self, path, data):
        """Readable differences of the ports, heat sources and layout settings in a settings file of the script (data: its
        content now) that another program has made, [] if none."""
        folder = os.path.dirname(os.path.abspath(path))
        known = self._script_configs.get(os.path.normcase(os.path.abspath(path)))
        return self.config_update_differences(data, folder) if known is None else file_differences(known, data, folder)

    def _link_config_to_script(self, script_path, model_config_path):
        """Create Model of a model opened from a settings file of another name, e.g. a layout tool's
        <layout>.simcfg: name the script in that file ("model_script", relative to its folder), so that opening it
        again (e.g. after the next export, which keeps the key) continues with the script. Only a settings file of
        this application for the same GDS file; not for a piece of a split region (its file is the piece's own)."""
        source = getattr(self, "user_inputs_file", None)
        if not source or not self.config_update_supported() or getattr(self, "piece_set", None) is not None:
            return
        if not source.lower().endswith("." + self.CONFIG_SUFFIX.lower()) or not os.path.isfile(source):
            return
        if same_path(source, model_config_path or ""):
            return                                      # the settings file Create Model writes (written_with)
        try:
            with open(source, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict) or data.get("application") != self.APP_NAME:
            return
        folder = os.path.dirname(os.path.abspath(source))
        gds = (data.get("saved_values") or {}).get("GdsFile")
        if not gds or not same_path(gds, self.saved_values.get("GdsFile") or "", folder):
            return                                      # the model is not of this layout (any more)
        try:
            link = os.path.relpath(os.path.abspath(script_path), folder)
        except ValueError:                              # another drive (Windows)
            link = os.path.abspath(script_path)
        link = link.replace("\\", "/")
        if data.get("model_script") == link:
            return
        data["model_script"] = link
        try:
            with open(source, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
        except OSError:
            pass

    def _open_piece_set(self, file_path, data):
        """Open a split region: its pieces in the Models list, the first one's settings in the tabs."""
        if __package__ in (None, ""):
            from piece_set import PieceSet
        else:
            from .piece_set import PieceSet
        self.hide_info_bar()
        self._stop_preserve_mode()
        self.piece_set = PieceSet(file_path, data)
        self._add_recent_file(RECENT_SETTINGS_KEY, file_path)
        rows = self.piece_set.rows()
        self.script_runs = rows
        tab = self.create_model_tab
        tab._ticks = {}
        tab._piece_status = {}
        self.load_piece(rows[0], ask_unsaved=False)
        self.script_runs = self.piece_set.rows()
        tab.log_area.clear()
        tab._reset_live_status()
        tab.refresh_runs_table()
        pieces = [r["piece"] for r in rows if not r.get("full")]
        for message in self.piece_set.path_messages:
            tab.log_area.appendPlainText("Written on another machine: " + message)
        if self.piece_set.stacked:
            tab.log_area.appendPlainText(
                f"Assembly {self.piece_set.name}, split at the bumps: {len(pieces)} pieces ({', '.join(pieces)}), "
                "each its own model with its own stackup, joined at the tube ports of the signal bumps. The other "
                "settings (frequencies, mesh, solver, boundaries) are the same for all pieces. A piece can have its "
                f"own mesh (Mesh tab). Start Simulation runs the ticked pieces and joins their results into "
                f"{self.piece_set.name}'s result.\n")
            kind = "Assembly split at the bumps"
        else:
            tab.log_area.appendPlainText(
                f"Split region {self.piece_set.name}: {len(pieces)} pieces ({', '.join(pieces)}), each its own model. "
                "The settings (frequencies, mesh, solver, boundaries) are those of the whole region, the same for all "
                "pieces; a cut is a port wall in both pieces. A piece can have its own mesh (Mesh tab). Start Simulation "
                f"runs the ticked pieces and joins their results into {self.piece_set.name}'s result.\n")
            kind = "Split region"
        QMessageBox.information(self, "Loaded", f"{kind} loaded from {shorten_path_for_display(file_path)}: "
                                f"{len(pieces)} pieces")

    def load_piece(self, row, ask_unsaved=True):
        """A piece's settings into the tabs: its .simcfg, or the model script Create Model wrote for it, then the
        settings of the whole region it is built with (piece_set.effective_values)."""
        self.current_piece = row        # before: the list, rebuilt while the piece loads, selects this row
        self.load_configuration_from_file(row["simcfg"], ask_unsaved=ask_unsaved, quiet=True)
        if self.piece_set is not None:
            self.apply_piece_frequency()
            self.script_runs = self.piece_set.rows()        # leaving a script edited in place empties the list
            self.create_model_tab.refresh_runs_table()
        self.mesh_tab.show_piece(self.piece_set, row)

    def set_piece_own_mesh(self, on):
        """The Mesh tab's "Own mesh settings for <piece>": on, the mesh settings in the tabs become the piece's own;
        off, the piece takes the region's mesh settings again."""
        row = self.current_piece
        if self.piece_set is None or row is None:
            return
        self.save_all_tabs()
        tab = self.create_model_tab
        if on:
            self.piece_set.set_own(row, self.saved_values)
            tab.log_area.appendPlainText(f"{row['piece']} has its own mesh settings now; the other settings stay "
                                         "those of the whole region.\n")
        else:
            self.piece_set.set_own(row, None)
            self.apply_piece_frequency()
            tab.log_area.appendPlainText(f"{row['piece']} has the mesh settings of the whole region again.\n")
        self.piece_set.write_pieces()
        self.script_runs = self.piece_set.rows()
        tab.refresh_runs_table()
        self.mesh_tab.show_piece(self.piece_set, row)

    def leave_piece(self, row):
        """Before another piece is loaded or the pieces run: the current piece's settings from the tabs into its
        .simcfg (kept with the file's other keys), and its frequency settings into all pieces when changed."""
        if self.piece_set is None or row is None:
            return
        self.save_all_tabs()
        # a piece with a model script is edited in place: its settings are in the script (a .simcfg written with
        # the script gives only ports and layout settings), so the changes go into the script first
        if self.script_model is not None and self.script_has_unsaved_changes():
            self.save_script_in_place(check_disk=False)
        # the shared settings into the set (the mesh ones into the piece's own, if it has its own mesh), then every
        # piece's .simcfg is written again with what it is built with
        changed = self.piece_set.store(row, dict(self.saved_values))
        if changed:
            own = " (the mesh stays " + row["piece"] + "'s own)" if self.piece_set.own(row) else ""
            self.create_model_tab.log_area.appendPlainText(
                f"Changed for all pieces: {', '.join(changed)}{own}.\n")
        try:
            with open(row["simcfg"], encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        data.update(self.native_config_extra_struct())      # its ports
        with open(row["simcfg"], "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)

    def apply_piece_frequency(self):
        """The settings the loaded piece is built with (the whole region's, its own mesh, its box sides) into the
        tabs; a script edited in place gets them on Create Model."""
        row = self.current_piece
        if self.piece_set is None or row is None:
            return
        values = self.piece_set.effective_values(row)
        folder = os.path.dirname(os.path.abspath(row["simcfg"]))
        for key in FILE_KEYS:
            # a file that the piece names relative to its folder: the tabs keep the file found when it was loaded
            if same_path(values.get(key) or "", self.saved_values.get(key) or "", folder):
                values[key] = self.saved_values[key]
        if any(self.saved_values.get(k) != v for k, v in values.items()):
            self.saved_values.update(values)
            self.load_all_tabs()

    def write_model_config(self, script_path):
        """Write <model>.simcfg / .tsimcfg next to the model script Create Model wrote, with the settings of Save
        Config, so that a layout tool's next export keeps them and the KLayout plug-in finds the stackup, datatypes
        and thermal objects of the layout. The script stays the model; the file is a copy of the settings. Overwrites
        only a settings file of this application (its own, or the layout tool's export file of the same name), never
        another file. Returns the path written, or None."""
        path = os.path.splitext(script_path)[0] + "." + self.CONFIG_SUFFIX
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    existing = json.load(f)
            except (OSError, ValueError):
                return None
            if not isinstance(existing, dict) or existing.get("application") != self.APP_NAME:
                return None
        struct = {"application": self.APP_NAME, "data_format": "1.0", "saved_values": self._portable_values(path),
                  "written_with": os.path.basename(script_path)}
        struct.update(self.native_config_extra_struct())
        if os.path.exists(path):
            struct.update(self._layout_objects_struct(existing))
            # a layout tool's own keys stay (a split region's piece name, fingerprint and pieces section)
            for key, value in existing.items():
                struct.setdefault(key, value)
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(struct, f, indent=4)
        except OSError:
            return None
        if same_path(path, self._current_config_file() or ""):
            self._remember_config_on_disk()         # written here, not by another program
        self._remember_script_config(path, self._read_config(path))
        self._link_config_to_script(script_path, path)
        self._write_linked_configs(script_path)
        return path

    def _ask_continue_with_script(self, file_path, script, differences=None):
        """The model script linked to the settings file has other settings than the file (differences, readable),
        or that can't be told (None): "script", "config" or "cancel"."""
        box = QMessageBox(self)
        box.setWindowTitle("Load Config")
        box.setIcon(QMessageBox.Question)
        def when(path):
            stamp = time.localtime(os.path.getmtime(path))
            return time.strftime("%H:%M" if stamp[:3] == time.localtime()[:3] else "%Y-%m-%d %H:%M", stamp)
        # the newer file has your latest settings: it is the default
        config_newer = os.path.getmtime(file_path) > os.path.getmtime(script)
        if differences:
            found = ("They have other settings:\n  " + "\n  ".join(differences[:8])
                     + ("\n  ..." if len(differences) > 8 else "") + "\n\n")
        else:
            found = "The script was changed after Create Model saved its settings, so they can't be compared.\n\n"
        box.setText(f"{os.path.basename(script)} (changed {when(script)}) is the model script for this layout, "
                    f"{os.path.basename(file_path)} was saved {when(file_path)}.\n\n" + found +
                    "Continue with the script: its settings (frequencies, mesh, boundaries, ...) and your own code "
                    "stay; ports and layout settings come from the config. Right when you set up the model in "
                    "setupEM after the config was written.\n\n"
                    "Start from the config: all settings from the config. Right when the config has settings the "
                    "script lacks, e.g. because it is newer" + (" (as here)." if config_newer else "."))
        script_button = box.addButton("Continue with the script", QMessageBox.AcceptRole)
        config_button = box.addButton("Start from the config", QMessageBox.ActionRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(config_button if config_newer else script_button)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        return "script" if clicked is script_button else "config" if clicked is config_button else "cancel"

    def _refresh_changed_config_notice(self):
        """The settings file that is open was written again by another program, e.g. by the next export from the
        layout tool, with other ports or layout settings: say so, with an Update button."""
        path, data, differences = self._config_changes_on_disk()
        if not differences or not self.info_bar.isHidden():
            return
        self.show_info_bar(f"{os.path.basename(path)} was changed outside this window: other ports or layout settings "
                           f"({len(differences)} difference(s)).", "Update from it",
                           lambda: self._take_config_from_disk(path, data))

    def refresh_config_notice(self):
        """Edit-in-place mode: point out a settings file of the same layout that is newer than the script and has
        other ports or layout settings, with an Update button (info bar; only when it shows nothing else)."""
        if self.script_model is None:
            self._refresh_changed_config_notice()
            return
        if not self.config_update_supported() or not self.info_bar.isHidden():
            return
        gds = self.saved_values.get("GdsFile")
        script = self.script_model.path
        if not gds or not script:
            return
        folders = [os.path.dirname(os.path.abspath(script)), os.path.dirname(os.path.abspath(gds))]
        for path, data in newer_configs(script, gds, folders, "." + self.CONFIG_SUFFIX, self.APP_NAME):
            differences = self.config_update_differences(data, os.path.dirname(os.path.abspath(path)))
            if differences and self._changed_script_config(path, data):
                stamp = time.localtime(os.path.getmtime(path))
                when = time.strftime("%H:%M" if stamp[:3] == time.localtime()[:3] else "%Y-%m-%d %H:%M", stamp)
                self.show_info_bar(f"{os.path.basename(path)} (saved {when}) has other ports or layout settings "
                                   f"than this script ({len(differences)} difference(s)).", "Update from it",
                                   lambda p=path, d=data: self._update_script_from_config(p, d))
                return

    def _in_place_problem(self, file_path):
        """Why a script can't be opened for editing in place, or "" if it can."""
        try:
            model = ScriptModel.from_file(file_path)
        except SyntaxError as e:
            return f"it is not valid Python (line {e.lineno})"
        except (ValueError, OSError, UnicodeDecodeError) as e:
            return f"it can't be read ({e})"
        if model.tool == "openems":
            return "it is an openEMS model, setupEM edits gds2palace (Palace / Elmer) models"
        if len(model.create_calls) > 1:
            return ("it builds several models (e.g. thermal and EM), editing such a script "
                    "in place is not supported yet")
        if model.tool is None:
            return "it doesn't call create_palace(), create_elmer() or create_elmer_thermal()"
        if model.tool not in self.PRESERVE_TOOLS:
            other = "setupThermal" if model.tool == "elmer_thermal" else "setupEM"
            label = {"palace": "a Palace", "elmer": "an Elmer", "elmer_thermal": "an Elmer thermal"}[model.tool]
            return f"it is {label} model, open it in {other}"
        return ""

    def open_file(self, file_path):
        """Open a file from Recent, drag & drop or Load Config: a *.py model is
        imported (File > Import from *.py model), anything else is a settings file."""
        self.load_configuration_from_file(file_path)

    def import_py_model(self):
        """File > Import from *.py model: its settings for a new, generated model."""
        file_path, _ = QFileDialog.getOpenFileName(self, "Import from *.py Model", self._open_dialog_folder(),
                                                   filter="*.py model code")
        if file_path:
            self.load_configuration_from_file(file_path)

    def edit_py_model(self, file_path=None):
        """File > Edit *.py model in place: Create Model / Save write only the
        changed values back into the script, its own code stays."""
        if not file_path:
            file_path, _ = QFileDialog.getOpenFileName(self, "Edit *.py Model in Place", self._open_dialog_folder(),
                                                       filter="*.py model code")
            if not file_path:
                return
        problem = self._in_place_problem(file_path)
        if problem:
            answer = QMessageBox.question(
                self, "Edit *.py model in place",
                f"{os.path.basename(file_path)} can't be edited in place ({problem}).\n\n"
                "Import its settings for a new model instead?",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Yes)
            if answer == QMessageBox.Yes:
                self.load_configuration_from_file(file_path)
            return
        self.load_configuration_from_file(file_path, in_place=True)

    def script_models_file(self):
        """Where run_with_overrides.py --record lists the models the script edited
        in place creates (next to the outputs, so it is found again later)."""
        if self.script_model is None:
            return None
        folder = "palace_model" if self.script_model.tool == "palace" else "elmer_model"
        script = self.script_model.path
        return os.path.join(os.path.dirname(os.path.abspath(script)), folder,
                            pathlib.Path(script).stem + "_models.json")

    def load_script_runs(self):
        """Read the recorded models; each gets a label from the parameters that
        differ between them (e.g. "Temp_Celsius=125.0" for a temperature sweep).
        A split region lists its pieces instead."""
        if self.piece_set is not None:
            self.script_runs = self.piece_set.rows()
            return
        self.script_runs = []
        path = self.script_models_file()
        if not path or not os.path.isfile(path):
            return
        try:
            with open(path, encoding="utf-8") as f:
                models = json.load(f)
        except (OSError, ValueError):
            return
        runs = []
        for model in models if isinstance(models, list) else []:
            if not isinstance(model, dict) or not isinstance(model.get("sim_path"), str):
                continue
            if (model.get("settings") or {}).get("_calibration_standard"):
                continue    # a port wall's standard (recorded by older versions): run by its model's run_sim
            params = {}
            for key, value in (model.get("variable_overrides") or {}).items():
                params[key] = value
            for key, value in (model.get("settings") or {}).items():
                params.setdefault(key, value)
            runs.append({"sim_path": model["sim_path"], "model_basename": model.get("model_basename") or "",
                         "solver": model.get("solver"), "params": params})
        varying = []
        for key in dict.fromkeys(k for run in runs for k in run["params"]):
            values = [json.dumps(run["params"].get(key), sort_keys=True) for run in runs]
            if len(set(values)) > 1:
                varying.append(key)
        for run in runs:
            label = ", ".join(f"{key}={run['params'].get(key)}" for key in varying)
            run["label"] = label or run["model_basename"]
        self.script_runs = runs

    def _create_info_bar(self):
        """A slim bar below the menu for a note with one action, e.g. after
        importing a script setupEM didn't write. Hidden until show_info_bar()."""
        self.info_bar = QToolBar(self)
        self.info_bar.setMovable(False)
        self.info_bar.setFloatable(False)
        self.info_bar.toggleViewAction().setVisible(False)   # not in the toolbar context menu
        frame = QFrame()
        frame.setObjectName("infoBar")
        # explicit text colors too: Windows dark mode would give light text on the light background
        frame.setStyleSheet("QFrame#infoBar { background-color: #E8F1FB; border: 1px solid #9DBCE0; "
                            "border-radius: 3px; } QLabel { color: #1F3A5A; } "
                            "QPushButton { color: #1F3A5A; background-color: #FFFFFF; "
                            "border: 1px solid #9DBCE0; border-radius: 3px; padding: 3px 10px; } "
                            "QPushButton:hover { background-color: #D6E6F7; } "
                            "QPushButton#infoBarClose { border: none; background: transparent; padding: 0 4px; }")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(8, 4, 4, 4)
        self.info_bar_label = QLabel()
        self.info_bar_label.setWordWrap(True)
        self.info_bar_button = QPushButton()
        self.info_bar_button.clicked.connect(self._info_bar_action_clicked)
        close_button = QPushButton("\u2715")
        close_button.setObjectName("infoBarClose")
        close_button.setToolTip("Close")
        close_button.clicked.connect(self.hide_info_bar)
        layout.addWidget(self.info_bar_label, 1)
        layout.addWidget(self.info_bar_button)
        layout.addWidget(close_button)
        self.info_bar.addWidget(frame)
        self.addToolBar(Qt.TopToolBarArea, self.info_bar)
        self._info_bar_action = None
        self.info_bar.hide()

    def show_info_bar(self, text, action_text="", action=None):
        self.info_bar_label.setText(text)
        self.info_bar_button.setText(action_text)
        self.info_bar_button.setVisible(bool(action_text) and action is not None)
        self._info_bar_action = action
        self.info_bar.show()

    def hide_info_bar(self):
        self._info_bar_action = None
        self.info_bar.hide()

    def _info_bar_action_clicked(self):
        action = self._info_bar_action
        self.hide_info_bar()
        if action is not None:
            action()

    def _update_in_place_menu(self):
        # Save (Ctrl+S) always: the script edited in place, the piece of a split region or the settings file the
        # model was opened from (save_current_file), named after it. Revert only in edit-in-place mode; Save Config
        # (*.simcfg) is hidden there, a config file next to the script would be a second, diverging copy of its
        # settings
        in_place = getattr(self, "script_model", None) is not None
        self.revert_script_action.setVisible(in_place)
        if in_place:
            name = os.path.basename(self.script_model.path)
            self.save_script_action.setText(f"Save {name}")
            self.revert_script_action.setText(f"Revert {name}")
        elif getattr(self, "piece_set", None) is not None and getattr(self, "current_piece", None) is not None:
            self.save_script_action.setText(f"Save {self.current_piece['piece']}")
        else:
            config = self._current_config_file()
            self.save_script_action.setText(f"Save {os.path.basename(config)}" if config else "Save ...")
        self.save_action.setVisible(not in_place)

    # saved_values key -> (tab attribute, [widget attributes]) of the fields that
    # show it; set by the subclass. Used to mark settings a script computes.
    SETTING_WIDGETS = {}

    # names for the "set by the script" info line at the top of a tab
    SETTING_LABELS = {
        "GdsFile": "GDSII file", "SubstrateFile": "Stackup file", "cellname": "Cell",
        "purpose": "Purpose", "merge_polygon_size": "Via merge distance",
        "preprocess_gds": "Preprocess GDSII", "fill_factor_correction": "Fill factor correction",
        "variable_overrides": "Stackup variables", "fstart": "fstart", "fstop": "fstop",
        "fstep": "fstep", "fpoint": "Discrete frequencies", "fdump": "Field dump",
        "refined_cellsize": "Mesh refinement", "refined_cellsize_override": "Mesh refinement overrides",
        "cells_per_wavelength": "Cells per wavelength", "meshsize_max": "Max. cell size",
        "order": "Mesh basis function", "conductor_model": "Conductor model",
        "filled_metals": "Conductor model",
        "adaptive_mesh_iterations": "Adaptive mesh iterations", "amr_tol": "AMR goal",
        "amr_max_dof": "AMR max. DOF", "adaptive_mesh_conformal": "Conformal AMR",
        "complex_coarse_solve": "Complex coarse solve", "iterative": "Solver",
        "boundary": "Boundary conditions", "margin": "Dielectric oversize",
        "air_around": "Air layer", "ELMER_MPI_THREADS": "Multithreading",
        "heat_flux_output": "Heat flux output",
    }

    # look of a field the script sets: the app's own field styles (e.g. the light
    # yellow of required fields) hide Qt's usual disabled look
    SCRIPT_SET_STYLE = "background-color: #E6E6E6; color: #7A7A7A; font-style: italic;"

    @staticmethod
    def _script_set_icon():
        # a small loop arrow, drawn so it needs no image file
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor("#7A7A7A"), 1.6)
        painter.setPen(pen)
        painter.drawArc(QRectF(3, 3, 10, 10), 60 * 16, 300 * 16)
        painter.setBrush(QColor("#7A7A7A"))
        painter.drawPolygon(QPolygonF([QPointF(9, 1.5), QPointF(13, 4), QPointF(9, 6.5)]))
        painter.end()
        return QIcon(pixmap)

    def _grey_out_script_settings(self, not_editable):
        """Mark the fields of settings the script edited in place sets itself (e.g.
        from a loop variable): disabled, in a grey italic "set by the script" look
        with a loop icon, the reason as tooltip, and one info line at the top of
        each tab listing them. {} restores everything."""
        for widget, enabled, tooltip, style, action in getattr(self, "_greyed_widgets", []):
            widget.setEnabled(enabled)
            widget.setToolTip(tooltip)
            widget.setStyleSheet(style)
            if action is not None:
                widget.removeAction(action)
        for banner in getattr(self, "_script_banners", []):
            banner.setParent(None)
            banner.deleteLater()
        self._greyed_widgets = []
        self._script_banners = []

        per_tab = {}
        for key, reason in not_editable.items():
            tab_name, widget_names = self.SETTING_WIDGETS.get(key, (None, []))
            tab = getattr(self, tab_name, None) if tab_name else None
            if tab is None:
                continue
            per_tab.setdefault(tab, []).append(f"{self.SETTING_LABELS.get(key, key)} ({reason})")
            for widget_name in widget_names:
                widget = getattr(tab, widget_name, None)
                if widget is None:
                    continue
                action = None
                if isinstance(widget, QLineEdit):
                    action = widget.addAction(self._script_set_icon(), QLineEdit.TrailingPosition)
                self._greyed_widgets.append((widget, widget.isEnabled(), widget.toolTip(),
                                             widget.styleSheet(), action))
                widget.setEnabled(False)
                widget.setToolTip(f"Set by the script ({reason}) - change it there")
                widget.setStyleSheet(f"{type(widget).__name__} {{ {self.SCRIPT_SET_STYLE} }}")

        for tab, items in per_tab.items():
            layout = tab.layout()
            if layout is None:
                continue
            banner = QLabel("Set by the script, not editable here: " + "; ".join(items))
            banner.setWordWrap(True)
            banner.setStyleSheet("QLabel { background-color: #FFF4CC; color: #5A4A00; "
                                 "border: 1px solid #E6C84F; border-radius: 3px; padding: 5px 8px; }")
            layout.insertWidget(0, banner)
            self._script_banners.append(banner)

    def _stop_preserve_mode(self):
        was_active = getattr(self, "script_model", None) is not None
        self.script_model = None
        self.preserve_baseline = None
        self._script_dirty = False
        self.script_runs = []
        if was_active:
            self._grey_out_script_settings({})
            self.create_model_tab.set_output_locked(False)
            self.create_model_tab.refresh_runs_table()
            self._update_in_place_menu()
            self._refresh_title()

    def _start_preserve_mode(self, file_path):
        """Enter edit-in-place mode for a script loaded by load_configuration_from_file().
        Returns the settings the GUI can't change, as (name, reason) pairs."""
        model = ScriptModel.from_file(file_path)
        # the GUI state right after the import, after one save of all tabs, is the
        # baseline: a value counts as changed only if it differs from this, so the
        # tabs' own number / list conversions never show up as changes
        self.save_all_tabs()
        self.script_model = model
        self.preserve_baseline = self._preserve_snapshot()
        # a GDS / stackup path of another machine, swapped on import for the same-named file next to the script
        # (resolve_missing_file_paths): the script still has the old path, so the swap is a change to write,
        # else the Code tab and Create Model keep a path the GUI doesn't show
        for key, path in (getattr(self, "_swapped_script_paths", None) or {}).items():
            self.preserve_baseline["values"][key] = path
        self._swapped_script_paths = {}
        # Create Model always writes back to this script
        self.create_model_tab.set_output_locked(True)
        self.load_script_runs()
        self.create_model_tab.refresh_runs_table()
        self._update_in_place_menu()
        self._set_script_dirty(False)
        self._remember_script_configs()

        not_editable = []
        never_written = set(self.PRESERVE_IGNORE_KEYS) | set(self.preserve_extra(self.saved_values, self.saved_values)[0])
        for key in sorted(self.saved_values):
            if key in never_written:
                continue
            site = model.site(key)
            if site is None and key in LEGACY_SETTINGS:
                site = model.site(LEGACY_SETTINGS[key][0])
            if site is not None and not site.writable:
                not_editable.append((key, site.reason))
        self._grey_out_script_settings(dict(not_editable))
        # the Code tab was filled with a generated script while the tabs were
        # loaded; show the script itself now (it's otherwise only refreshed on a
        # tab switch, so an already open Code tab kept the generated one)
        self.show_preserve_preview(self.modeleditor_tab.model_edit)
        return not_editable

    def setWindowTitle(self, title):
        # the title shows edit-in-place mode; the apps set their own title (e.g.
        # "setupEM Palace") at other times, so keep that and add the mode to it
        self._base_title = title
        model = getattr(self, "script_model", None)
        if model is not None and model.path:
            unsaved = "*" if getattr(self, "_script_dirty", False) else ""
            title = f"{title} - {os.path.basename(model.path)}{unsaved}"
        super().setWindowTitle(title)

    def _refresh_title(self):
        self.setWindowTitle(getattr(self, "_base_title", self.windowTitle()))

    def show_preserve_preview(self, editor):
        """Model editor tab in edit-in-place mode: show the script with the
        current changes. Returns False when not in that mode."""
        if self.script_model is None:
            return False
        self.save_all_tabs()
        code, _written, _refused, _snapshot = self.preserve_mode_patch(self.script_model.path)
        editor.setPlainText(code)
        self._set_script_dirty(code != self.script_model.text)
        return True

    def preserve_mode_applies(self, pymodel_filename):
        """True if Create Model writes pymodel_filename by patching the script
        that is edited in place."""
        if self.script_model is None or not self.script_model.path:
            return False
        return os.path.normcase(os.path.abspath(self.script_model.path)) == \
            os.path.normcase(os.path.abspath(pymodel_filename))

    def preserve_mode_patch(self, pymodel_filename):
        """The imported script with the current GUI changes applied.
        Returns (code, written, refused, snapshot)."""
        current = self._preserve_snapshot()
        baseline = self.preserve_baseline
        model = ScriptModel(self.script_model.text, pymodel_filename)
        refused = []
        if current["create_call"] != baseline["create_call"]:
            refused.append(("simulator", "switching between Palace and Elmer is not supported for "
                                         "an imported script, import or create a model in the other mode"))
        extra_ignore, raw_values = self.preserve_extra(baseline["values"], current["values"])
        written, more_refused = patch_script(
            model, baseline["values"], current["values"],
            ignore_keys=tuple(self.PRESERVE_IGNORE_KEYS) + tuple(extra_ignore),
            raw_values=raw_values,
            **self.preserve_object_kwargs(baseline["objects"], current["objects"]))
        refused.extend(more_refused)
        # start_simulation in the script stays as written: when setupEM runs the
        # script, run_with_overrides.py --no-solver skips its own solver start
        return model.result(), written, refused, current

    def preserve_mode_written(self, pymodel_filename, code, snapshot):
        """After writing the patched script: it is the new baseline."""
        self.script_model = ScriptModel(code, pymodel_filename)
        self.preserve_baseline = snapshot
        self._set_script_dirty(False)

    # ---------- edit-in-place: save, revert, unsaved changes ----------

    def _set_script_dirty(self, dirty):
        self._script_dirty = dirty
        self._update_in_place_menu()            # Save is always there (save_current_file), named after the file
        self._refresh_title()

    def script_has_unsaved_changes(self):
        """True if the GUI has changes not yet saved into the script (also
        updates the * in the title)."""
        if self.script_model is None:
            return False
        self.save_all_tabs()
        code = self.preserve_mode_patch(self.script_model.path)[0]
        dirty = code != self.script_model.text
        self._set_script_dirty(dirty)
        return dirty

    def _read_script_from_disk(self):
        try:
            with open(self.script_model.path, encoding="utf-8", newline="") as f:
                return f.read()
        except (OSError, UnicodeDecodeError):
            return None

    def check_script_on_disk(self, saving):
        """The script may have been edited outside setupEM since it was opened or
        saved. Returns True to go on (saving: overwrite those edits); offers to
        reload it instead."""
        on_disk = self._read_script_from_disk()
        if on_disk is None or on_disk == self.script_model.text:
            return True
        name = os.path.basename(self.script_model.path)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Script changed")
        box.setText(f"{name} was changed outside setupEM since it was opened here.\n\n"
                    "Reload it to work on the new version (changes made here are discarded)"
                    + (", or save over it (the outside changes are lost)?" if saving else "?"))
        reload_button = box.addButton("Reload", QMessageBox.AcceptRole)
        overwrite_button = box.addButton("Save over it", QMessageBox.DestructiveRole) if saving else None
        box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(reload_button)
        box.exec()
        if box.clickedButton() is reload_button:
            self.load_configuration_from_file(self.script_model.path, in_place=True, ask_unsaved=False)
            return False
        return overwrite_button is not None and box.clickedButton() is overwrite_button

    def save_script_in_place(self, check_disk=True):
        """File > Save script: write the GUI changes into the script edited in
        place, and into its settings files (_script_config_files). Returns True
        when the script on disk is up to date."""
        if self.script_model is None:
            return False
        if not self.save_all_tabs():
            return False
        if check_disk and not (self.check_script_on_disk(saving=True) and self.check_config_on_disk("Save script")):
            return False
        path = self.script_model.path
        code, written, refused, snapshot = self.preserve_mode_patch(path)
        log = self.create_model_tab.log_area
        if refused:
            details = "\n".join(f"  {what}: {why}" for what, why in refused)
            log.appendPlainText("⚠️ Not written into the script:\n" + details + "\n")
            answer = QMessageBox.question(
                self, "Save script",
                "These changes can't be written into the script:\n\n" + details +
                "\n\nSave the other changes?",
                QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Cancel)
            if answer != QMessageBox.Save:
                return False
        if code != self.script_model.text:
            try:
                # keep the script's own line endings exactly
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(code)
            except OSError as e:
                QMessageBox.warning(self, "Save script", f"Could not save {path}:\n{e}")
                return False
            log.appendPlainText(f"Saved {os.path.basename(path)}: " + ", ".join(written) + "\n")
        self.preserve_mode_written(path, code, snapshot)
        self._save_script_configs(path)
        return True

    def revert_script_in_place(self):
        """File > Revert script: discard the changes made here, reload from disk."""
        if self.script_model is None:
            return
        if self.script_has_unsaved_changes():
            answer = QMessageBox.question(
                self, "Revert script",
                f"Discard the changes made here and reload {os.path.basename(self.script_model.path)}?",
                QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel)
            if answer != QMessageBox.Discard:
                return
        self.load_configuration_from_file(self.script_model.path, in_place=True, ask_unsaved=False)

    # ---------- the settings file opened: Save (Ctrl+S) and its unsaved changes ----------

    def _current_config_file(self):
        """The settings file (*.simcfg / *.tsimcfg) the tabs were loaded from or last saved to, if it still exists;
        None for a script edited in place, a split region (its pieces save themselves), or a model from a script or
        File > New. (Not user_inputs_file: that stays set while a script is edited in place, for Create Model's link
        from a layout tool's settings file to the script.)"""
        if getattr(self, "script_model", None) is not None or getattr(self, "piece_set", None) is not None:
            return None
        path = getattr(self, "config_file", None)
        if path and path.lower().endswith("." + self.CONFIG_SUFFIX.lower()) and os.path.isfile(path):
            return path
        return None

    def _config_struct(self):
        """The settings as a settings file holds them (Save Config)."""
        struct = {"application": self.APP_NAME, "data_format": "1.0"}
        struct["saved_values"] = self.saved_values
        struct.update(self.native_config_extra_struct())
        return struct

    def _config_fingerprint(self):
        """The tabs' settings as text, for comparing: saved from the tabs without the tabs' warnings (an invalid field
        is the user's to find when saving, not when opening or closing)."""
        shown = {kind: getattr(QMessageBox, kind) for kind in ("warning", "critical", "information")}
        try:
            for kind in shown:
                setattr(QMessageBox, kind, staticmethod(lambda *args, **kwargs: QMessageBox.Ok))
            self.save_all_tabs()
        finally:
            for kind, function in shown.items():
                setattr(QMessageBox, kind, function)
        return json.dumps(self._config_struct(), sort_keys=True, default=str)

    def _mark_config_saved(self):
        """The tabs hold what the settings file holds (just loaded or saved): the baseline for unsaved changes."""
        self._config_baseline = self._config_fingerprint() if self._current_config_file() else None
        self._remember_config_on_disk()
        self._update_in_place_menu()

    # The file can change while it is open: a layout tool writes it again at every export, with the ports numbered
    # anew. The window has the old ports then, and the layout file already is the new one.

    @staticmethod
    def _read_config(path):
        """The content of a settings file, None if it can't be read."""
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _remember_config_on_disk(self):
        path = self._current_config_file()
        self._config_on_disk = (path, self._read_config(path)) if path else None

    def _config_changes_on_disk(self):
        """(path, content, differences) of the settings file that is open, or of one of the script edited in place, if
        another program has changed its ports, heat sources or layout settings since it was loaded or saved here; else
        (None, None, [])."""
        if self.script_model is not None:
            for path, data, _ in self._script_config_files(self.script_model.path) if self.piece_set is None else ():
                differences = self._changed_script_config(path, data)
                if differences:
                    return path, data, differences
            return None, None, []
        path, known = getattr(self, "_config_on_disk", None) or (None, None)
        if known is None or not same_path(path, self._current_config_file() or ""):
            return None, None, []
        data = self._read_config(path)
        if data is None or data.get("application") != self.APP_NAME:
            return None, None, []
        differences = file_differences(known, data, os.path.dirname(os.path.abspath(path)))
        return (path, data, differences) if differences else (None, None, [])

    def _seen_config_on_disk(self, path, data):
        """The designer knows this change of another program"""
        if self.script_model is not None:
            self._remember_script_config(path, data)
        else:
            self._config_on_disk = (path, data)

    def _take_config_from_disk(self, path, data):
        """Returns False if the file has something that this program can't do."""
        if self._refuse_unsupported(path, data, "Nothing was taken from it."):
            return False
        self.apply_config_update(data, os.path.dirname(os.path.abspath(path)))
        self._seen_config_on_disk(path, data)
        note = port_wall_note(self.saved_values, data.get("saved_values") or {})
        self.create_model_tab.log_area.appendPlainText(
            f"Ports and layout settings taken from {shorten_path_for_display(path)}\n" + (note + "\n" if note else ""))
        if note:
            self.show_info_bar(note)
        return True

    def check_config_on_disk(self, title):
        """Before the settings file that is open (or that of the script edited in place) is saved, and before a model is
        made of it: if another program has changed its ports or layout settings, ask which ones hold. Returns False to
        stop."""
        path, data, differences = self._config_changes_on_disk()
        if not differences:
            return True
        name = os.path.basename(path)
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Question)
        box.setText(f"{name} was changed outside this window, for example by a new export of the layout:\n  "
                    + "\n  ".join(differences[:8]) + ("\n  ..." if len(differences) > 8 else "") + "\n\n"
                    f"Take them from the file: {self.LAYOUT_OBJECTS}, GDSII file, stackup, cell and purpose come from "
                    f"{name}, everything else stays as it is in this window.\n\n"
                    "Keep the ones of this window: they may not fit the layout file any more.")
        take = box.addButton("Take them from the file", QMessageBox.AcceptRole)
        keep = box.addButton("Keep the ones of this window", QMessageBox.ActionRole)
        cancel = box.addButton(QMessageBox.Cancel)
        box.setDefaultButton(take)
        box.setEscapeButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is take:
            self.hide_info_bar()
            return self._take_config_from_disk(path, data)
        if clicked is keep:
            self.hide_info_bar()
            self._seen_config_on_disk(path, data)       # asked once for this change
            return True
        return False

    def config_has_unsaved_changes(self):
        if self._current_config_file() is None or getattr(self, "_config_baseline", None) is None:
            return False
        return self._config_fingerprint() != self._config_baseline

    def _portable_values(self, filename):
        """saved_values as the settings file filename gets them: a GdsFile/SubstrateFile that the loaded settings
        file named relative to its folder is written relative to filename's folder (the tabs keep the absolute
        path)."""
        return portable_file_paths(self.saved_values, getattr(self, "_relative_file_paths", {}),
                                   os.path.dirname(os.path.abspath(filename)))

    def _write_config(self, filename, keep_other_keys):
        """Write the settings file; keep_other_keys: keep the file's other top-level keys (e.g. a layout tool's
        model_script link or pieces). Returns True when written. A tab with invalid input says so (its warning) and
        keeps its last valid values, as Save Config always did."""
        self.save_all_tabs()
        if same_path(filename, self._current_config_file() or "") and not self.check_config_on_disk("Save"):
            return False
        data = {}
        if keep_other_keys and os.path.isfile(filename):
            try:
                with open(filename, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                data = {}
            if not isinstance(data, dict):
                data = {}
        data.update(self._config_struct())
        data["saved_values"] = self._portable_values(filename)
        try:
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4)
        except OSError as e:
            QMessageBox.warning(self, "Error", f"Failed to save config to {filename}: {e}")
            return False
        self._add_recent_file(RECENT_SETTINGS_KEY, filename)
        self.config_file = filename
        self._mark_config_saved()
        return True

    def save_current_file(self):
        """File > Save (Ctrl+S): the script edited in place, the current piece of a split region, or the settings
        file the model was opened from (an export of a layout tool too); with none of them, Save Config's dialog.
        Returns True when saved."""
        if self.script_model is not None:
            return self.save_script_in_place()
        if getattr(self, "piece_set", None) is not None and getattr(self, "current_piece", None) is not None:
            self.leave_piece(self.current_piece)
            self.create_model_tab.log_area.appendPlainText(f"Saved {self.current_piece['piece']}.\n")
            return True
        path = self._current_config_file()
        if path is None:
            self.save_ask_filenamefile()
            return self._current_config_file() is not None
        if self._write_config(path, keep_other_keys=True):
            self.create_model_tab.log_area.appendPlainText(f"Config saved to {shorten_path_for_display(path)}\n")
            return True
        return False

    def confirm_unsaved_config(self):
        """Before New, Load, Import, Open or Exit: offer to save changes to the settings file the model was opened
        from. Returns False to stay."""
        if not self.config_has_unsaved_changes():
            return True
        path = self._current_config_file()
        answer = QMessageBox.question(
            self, "Unsaved changes",
            f"Save the changes to {os.path.basename(path)}?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if answer == QMessageBox.Save:
            return self._write_config(path, keep_other_keys=True)
        return answer == QMessageBox.Discard

    def confirm_unsaved_script(self):
        """Before leaving edit-in-place mode (New, Load, Import, Open, Exit): offer
        to save unsaved changes. Returns False to stay. Without a script edited in place: the same for the settings
        file the model was opened from (confirm_unsaved_config)."""
        if not self.script_has_unsaved_changes():
            return self.confirm_unsaved_config()
        answer = QMessageBox.question(
            self, "Unsaved changes",
            f"Save the changes to {os.path.basename(self.script_model.path)}?",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if answer == QMessageBox.Save:
            return self.save_script_in_place()
        return answer == QMessageBox.Discard

    def closeEvent(self, event):
        if self.confirm_unsaved_script():
            self._save_window_layout()
            super().closeEvent(event)
        else:
            event.ignore()

    # ---------- window size, position and splitters, kept from one session to the next ----------

    def _keeps_window_layout(self):
        # offscreen (the automated tests): nothing is read or written, the user's settings stay as they are
        return QApplication.platformName() != "offscreen"

    def _restore_window_layout(self):
        """the window's size and position and the splitters (by object name) of the last session; on a first start a
        size that fits the screen instead of a small fixed one"""
        settings = QSettings(RECENT_FILES_ORG, self.APP_NAME)
        geometry = settings.value("window_geometry") if self._keeps_window_layout() else None
        if geometry is None or not self.restoreGeometry(geometry):
            screen = self.screen() or QApplication.primaryScreen()
            if screen is not None:
                available = screen.availableGeometry()
                width = min(1100, int(0.9 * available.width()))
                height = min(1100, int(0.9 * available.height()))
                self.setGeometry(available.x() + (available.width() - width) // 2,
                                 available.y() + (available.height() - height) // 2, width, height)
        if not self._keeps_window_layout():
            return
        from PySide6.QtWidgets import QSplitter
        for splitter in self.findChildren(QSplitter):
            if splitter.objectName():
                state = settings.value(f"splitter/{splitter.objectName()}")
                if state is not None:
                    splitter.restoreState(state)

    def _save_window_layout(self):
        if not self._keeps_window_layout():
            return
        from PySide6.QtWidgets import QSplitter
        settings = QSettings(RECENT_FILES_ORG, self.APP_NAME)
        settings.setValue("window_geometry", self.saveGeometry())
        for splitter in self.findChildren(QSplitter):
            if splitter.objectName():
                settings.setValue(f"splitter/{splitter.objectName()}", splitter.saveState())

    def _recent_files(self, key):
        files = QSettings(RECENT_FILES_ORG, self.APP_NAME).value(key, [])
        # QSettings collapses a saved one-item list back to a bare string on read -
        # a well-known quirk of the native (registry/plist) backends
        if isinstance(files, str):
            files = [files] if files else []
        return list(files)

    def _add_recent_file(self, key, filename):
        filename = os.path.abspath(filename)
        files = [f for f in self._recent_files(key) if os.path.normcase(f) != os.path.normcase(filename)]
        files.insert(0, filename)
        QSettings(RECENT_FILES_ORG, self.APP_NAME).setValue(key, files[:MAX_RECENT_FILES])
        self._populate_recent_menus()

    def _remove_recent_file(self, key, filename):
        filename = os.path.abspath(filename)
        files = [f for f in self._recent_files(key) if os.path.normcase(f) != os.path.normcase(filename)]
        QSettings(RECENT_FILES_ORG, self.APP_NAME).setValue(key, files)
        self._populate_recent_menus()

    def _clear_recent_files(self):
        settings = QSettings(RECENT_FILES_ORG, self.APP_NAME)
        for key, _heading in self.RECENT_SECTIONS:
            settings.setValue(key, [])
        self._populate_recent_menus()

    # File > Open Recent: (stored list, section heading), in menu order
    RECENT_SECTIONS = ((RECENT_SETTINGS_KEY, "Configs"),
                       (RECENT_MODEL_KEY, "Imported *.py models"),
                       (RECENT_EDIT_KEY, "*.py models edited in place"))

    def _populate_recent_menus(self):
        menu = self.recent_menu
        menu.clear()
        any_files = False
        for key, heading in self.RECENT_SECTIONS:
            files = self._recent_files(key)
            if not files:
                continue
            if any_files:
                menu.addSeparator()
            any_files = True
            # a disabled entry as heading: QMenu.addSection() shows no text in some styles
            heading_action = QAction(heading, self)
            heading_action.setEnabled(False)
            font = heading_action.font()
            font.setBold(True)
            heading_action.setFont(font)
            menu.addAction(heading_action)
            for filename in files:
                action = QAction(filename, self)
                action.triggered.connect(lambda checked=False, k=key, f=filename: self._open_recent_file(k, f))
                menu.addAction(action)
        if not any_files:
            empty_action = QAction("(none)", self)
            empty_action.setEnabled(False)
            menu.addAction(empty_action)
            return
        menu.addSeparator()
        clear_action = QAction("Clear Recent Files", self)
        clear_action.triggered.connect(lambda: self._clear_recent_files())
        menu.addAction(clear_action)

    def _open_recent_file(self, key, filename):
        if not os.path.isfile(filename):
            QMessageBox.warning(
                self, "File not found",
                f"Could not find {filename}.\n\nIt will be removed from the recent files list.")
            self._remove_recent_file(key, filename)
            return
        if key == RECENT_EDIT_KEY:
            self.edit_py_model(filename)
        else:
            self.open_file(filename)

    def apply_native_config_data(self, data):
        # Hook: update the app-specific tab (ports / thermal objects) from
        # native *.simcfg / *.tsimcfg JSON data. Implemented in subclass.
        raise NotImplementedError

    def apply_python_import_data(self, file_path):
        # Hook: parse app-specific definitions (ports / thermal objects) out
        # of an imported *.py model and apply any other app-specific state
        # (e.g. setupEM's Palace/Elmer mode). Implemented in subclass.
        raise NotImplementedError

    def save_user_inputs_to_file(self, filename):
        # Save Config: the file becomes the one File > Save (Ctrl+S) writes; saved over the file the model was
        # opened from, that file's other keys (e.g. a layout tool's) are kept
        current = self._current_config_file()
        keep = bool(current) and same_path(filename, current)
        try:
            if self._write_config(filename, keep_other_keys=keep):
                QMessageBox.information(self, "Saved", f"Config saved to {filename}")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Failed to save config to {filename}: {e}")

    def native_config_extra_struct(self):
        # Hook: extra top-level keys to merge into the saved *.simcfg /
        # *.tsimcfg struct (ports for setupEM, thermal objects for
        # setupThermal). Implemented in subclass.
        raise NotImplementedError

    def save_ask_filenamefile(self):
        # make sure all tabs save their values
        # set gds filename as default for saving config
        gds_name = self.saved_values.get("GdsFile")
        default_config = gds_name.replace('.gds', '.' + self.CONFIG_SUFFIX)
        file_path, _ = QFileDialog.getSaveFileName(self, "Select Config File", default_config, filter=f"{self.APP_NAME} (*.{self.CONFIG_SUFFIX})")
        # Ensure filename ends with CONFIG_SUFFIX
        if file_path:
            if not file_path.lower().endswith('.' + self.CONFIG_SUFFIX):
                file_path = file_path + '.' + self.CONFIG_SUFFIX
            self.save_user_inputs_to_file(file_path)

    def export_to_python(self):
        # make sure all tabs save their values
        self.save_all_tabs()
        in_place_code = None
        if self.script_model is not None:
            # edit-in-place mode exports the script with the changes (its relative
            # paths stay as written, so save it next to the original)
            in_place_code = self.preserve_mode_patch(self.script_model.path)[0]
            start_dir = os.path.dirname(self.script_model.path)
        else:
            self.modeleditor_tab.create_model_text(forExport=True)
            start_dir = ""

        file_path, _ = QFileDialog.getSaveFileName(self, "Select Python Model", start_dir, filter="Python model (*.py)")
        if file_path:
            try:
                if in_place_code is not None:
                    with open(file_path, 'w', encoding='utf-8', newline='') as f:
                        f.write(in_place_code)
                    QMessageBox.information(self, "Saved", f"Model code saved to {file_path}")
                    return
                code = self.modeleditor_tab.model_edit.toPlainText()
                with open(file_path, 'w', encoding='utf-8') as f:
                    f.write(code)
                QMessageBox.information(self, "Saved", f"Model code saved to {file_path}")
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Failed to export model code to {file_path}: {e}")

    def clear_modelname_and_targetdir(self):
        # clear model name in output settings, to avoid overwriting when changing data
        saved_values = self.saved_values
        saved_values['model_basename'] = ''
        # clear target directory if is the gds directory, but keep if other value
        gds_dir = os.path.dirname(saved_values['GdsFile'])
        target_dir = saved_values['sim_path']
        if target_dir.upper() == gds_dir.upper():
            saved_values['sim_path'] = ''

    # load technology stackup data
    def read_XML(self):
        filename = self.saved_values["SubstrateFile"]
        if pathlib.Path(filename).exists():
            captured_stdout = io.StringIO()
            try:
                with contextlib.redirect_stdout(captured_stdout):
                    materials_list, dielectrics_list, metals_list = stackup_reader.read_substrate(
                        filename, variable_overrides=self.saved_values.get("variable_overrides"))
            except (Exception, SystemExit) as e:
                # SystemExit is caught deliberately (not just Exception): the reader
                # reports hard validation failures (circular/ambiguous Reference,
                # Offset+Reference conflict, ...) via print(...); exit(1) instead of
                # raising - see the same pattern in stackupEditor.py's _refresh_preview().
                # Capture stdout so that printed ERROR text (otherwise invisible in a
                # GUI with no attached console) can be shown to the user. SystemExit
                # itself carries no useful message (that's only ever in what was
                # printed), but a genuinely raised exception's own message must not
                # be silently dropped just because something was also printed first.
                printed = captured_stdout.getvalue().strip()
                if isinstance(e, SystemExit):
                    details = printed or str(e)
                else:
                    details = (printed + "\n\n" + str(e)) if printed else str(e)
                QMessageBox.critical(self, "Error", f"Could not load stackup {filename}:\n\n{details}")
                return  # keep last-known-good materials_list/dielectrics_list/metals_list
            metals_list = self.stackup_layers_for_this_model(metals_list)
            self.materials_list, self.dielectrics_list, self.metals_list = materials_list, dielectrics_list, metals_list
            self.update_target_layer_choices(self.metals_list)
            self.file_tab.update_XML_description(filename)
            self.file_tab.update_variable_overrides_grid(filename)
            self.file_tab.update_purpose_hint(metals_list)
            self.file_tab.update_simulator_note(metals_list, self.stackup_simulator())
            # keep an open Stackup Preview popup in sync - it otherwise reads
            # this data only once at construction and would silently go stale
            # if the stackup is reloaded (e.g. a different model/settings file
            # loaded, or the XML field edited) while it's still open
            if getattr(self, "popup", None) is not None:
                self.popup.vector_widget.refresh(materials_list, dielectrics_list, metals_list)
                self.popup.chiplet_switcher.set_groups(dielectrics_list.chiplet_groups)

    def get_gds_layers_in_range(self, layer_min, layer_max):
        """Return the set of GDS layer numbers in [layer_min, layer_max] that
        have at least one polygon on a datatype in the current purpose filter
        - "present" here means the same thing it would during a real model
        build (same cellname/purpose). Returns an empty set if the GDS file
        or stackup isn't loaded/valid, rather than raising - this is only
        used for Ports/Thermal tab UI hints (next-available-layer suggestion,
        "(missing in layout)" annotations), never anything simulation-critical.

        Reads the Input Files tab's *live* widgets rather than saved_values,
        which only gets populated once that tab has been left at least once -
        a Ports/Thermal tab reached before that would otherwise see an empty
        GdsFile and silently find nothing.

        Answered via gds_hierarchy_scan.layers_present_in_range() (walks the
        cell hierarchy directly, no flatten) rather than gds2palace's own
        gds_reader.read_gds(), which unconditionally flattens the whole
        chosen cell first - fine for building a real model, but this is
        called automatically and repeatedly just from browsing to a GDS file
        or switching to the Ports/Thermal tab (see refresh_source_layer_hints()/
        showEvent() in setupEM.py/setupThermal.py), so a densely-arrayed
        layout (fill patterns, via arrays) made that flatten cost tens of
        seconds per call, multiple times, before the user did anything else.
        Falls back to the original read_gds()-based computation only when a
        stackup "derived layer" (util_stackup_reader.derived_layer - a
        synthetic layer computed via boolean ops on other real layers, whose
        polygons don't exist as literal raw-GDS geometry) could have its
        output layer number inside [layer_min, layer_max] - the fast
        hierarchy walk can't see those, so it isn't safe to use there.
        """
        gdsfile = self.file_tab.gds_file_edit.text()
        if not os.path.isfile(gdsfile) or self.metals_list is None:
            return set()
        cellname = cellname_from_display(self.file_tab.cellname_box.currentText())
        purposelist = normalize_purpose_list(self.file_tab.purpose_edit.text())

        if _derived_layer_range_is_safe(self.metals_list, layer_min, layer_max):
            try:
                return gds_hierarchy_scan.layers_present_in_range(
                    gdsfile, cellname, layer_min, layer_max, purposelist)
            except Exception:
                return set()

        # slow/exact path: only reached when a derived layer's synthetic
        # output number could fall inside [layer_min, layer_max] - unchanged
        # from the original implementation
        preprocess = self.file_tab.preprocess_gds_checkbox.isChecked()
        layernumbers = list(range(layer_min, layer_max + 1))
        captured_stdout = io.StringIO()
        try:
            with contextlib.redirect_stdout(captured_stdout):
                allpolygons = gds_reader.read_gds(
                    gdsfile, layernumbers,
                    cellname=cellname,
                    purposelist=purposelist,
                    metals_list=self.metals_list,
                    preprocess=preprocess,
                    merge_polygon_size=0, mirror=False, offset_x=0, offset_y=0,
                    layernumber_offset=0)
        except (Exception, SystemExit):
            return set()
        return {int(poly.layernum) for poly in allpolygons.polygons}

    def update_target_layer_choices(self, metals_list):
        # Hook: push the metal list to the app-specific tab that offers
        # target-layer choices (ports tab / thermal objects tab).
        raise NotImplementedError

    def stackup_layers_for_this_model(self, metals_list):
        """Hook: the stackup layers this kind of model has, as the window shows and offers them. All of them by
        default; setupEM leaves out the layers for thermal models only (Type="thermal")."""
        return metals_list

    def stackup_simulator(self):
        """Hook: the kind of simulation a stackup's Simulators="..." is checked against ("FEM_EM", "FEM_thermal"),
        or None for no check."""
        return None

    def temperature_unit(self):
        """"C" or "K": the unit temperatures are shown and typed in (File > Preferences). The Stackup Editor uses it
        for new thermal tables."""
        return temperature_unit_of(self.APP_NAME)

    def refresh_source_layer_hints(self):
        """Hook: re-check GDS-layer-derived hints (missing-in-layout
        annotations, next-available-source-layer suggestion) on the
        app-specific ports/thermal tab. update_target_layer_choices() already
        covers this after a stackup (re)load, but setting the GDS file alone
        doesn't trigger that - FileInputTab.set_gds_file() calls this
        separately so those hints aren't left stale until the user happens to
        leave/re-enter the Input Files tab (or never, e.g. after the -gdsfile
        CLI startup flag). No-op by default.
        """
        pass

    def open_preferences_dialog(self):
        # Hook: build and show the app-specific Preferences dialog (its tabs/
        # fields differ enough between setupEM and setupThermal - e.g. only
        # setupEM has a Frequencies tab - that each app implements its own
        # PreferencesDialog class rather than sharing one here).
        raise NotImplementedError

    def open_popup(self):
        if getattr(self, "popup", None) is not None:
            self.popup.raise_()
            self.popup.activateWindow()
            return

        if os.path.isfile(self.saved_values["SubstrateFile"]):
            self.popup = PopUpWindow(self)
            self.popup.vector_widget.elementSelected.connect(self._forward_stackup_selection_to_layout_preview)
            self.popup.destroyed.connect(lambda: setattr(self, "popup", None))
            # also clear the Layout Preview highlight when this window goes
            # away, since there's no longer a visible "what's selected"
            # context once it's closed
            self.popup.destroyed.connect(lambda: self._forward_stackup_selection_to_layout_preview("", ""))
            self.popup.show()
        else:
            QMessageBox.warning(self, "Error", "Substrate file not found")

    def _forward_stackup_selection_to_layout_preview(self, kind, key):
        """Slot for VectorWidget.elementSelected, connected from both the Stackup
        Preview popup and the Stackup Editor (they share the same VectorWidget
        class/signal shape) - mirrors the selected metal/via layer as a white
        outline in the Layout Preview window, if one is currently open. A
        Dielectric has no GDS polygon of its own, UNLESS it declares an
        optional Boundary layer (its lateral extent, drawn in GDSII rather
        than defaulting to the full simulation domain) - resolved to that
        layer's Layout Preview name via _dielectric_boundary_layer_name().
        Anything else (a plain Dielectric, or an empty selection) resolves to
        "no highlight" same as an empty selection.
        """
        self._stackup_selection = (kind, key)
        if getattr(self, "layout_preview_window", None) is None:
            return
        name = None
        if kind == "layer" and key:
            name = key
        elif kind == "dielectric" and key:
            name = self._dielectric_boundary_layer_name(key)
        self.layout_preview_window.set_highlighted_layer(name)

    def _dielectric_boundary_layer_name(self, dielectric_name):
        """Resolve a Dielectric's optional Boundary GDS layer number to the
        display name Layout Preview's legend uses for it: a real metal/via
        <Layer>'s own name, if the same GDS layer also happens to be drawn as
        one, else the "Layer N" fallback Layout Preview falls back to for a
        layer with no <Layer> entry of its own. None if the dielectric has no
        Boundary, or isn't found. Shared by both highlight-forwarding
        directions between Stackup Preview/Editor and Layout Preview.
        """
        if self.dielectrics_list is None:
            return None
        dielectric = next((d for d in self.dielectrics_list.dielectrics if d.name == dielectric_name), None)
        if dielectric is None or dielectric.gdsboundary is None:
            return None
        layernum = int(dielectric.gdsboundary)
        metal = self.metals_list.getbylayernumber(layernum) if self.metals_list is not None else None
        # the same name as the layout preview gives a layer without a stackup layer (68/5 with a datatype)
        return metal.name if metal is not None else f"Layer {stackup_reader.layer_text(layernum)}"

    def _forward_layout_selection_to_stackup(self, layernum):
        """Slot for LayoutPreviewWindow.layerSelected - mirrors a layer
        selected directly in Layout Preview's own legend into the Stackup
        Preview/Editor, the reverse of _forward_stackup_selection_to_layout_preview()
        above. Resolves the GDS layer to a real metal/via <Layer> if it has
        one, else to a Dielectric that uses it as its lateral Boundary, if
        any - more than one Dielectric can share the same Boundary layer
        (e.g. several dielectrics all bounded by the same "die outline"
        layer), so pick the one with the smallest zmin (the lowest one in the
        stack) rather than an arbitrary/file-order match - only applied if the
        Stackup Preview and/or Editor is already open (mirroring the other
        direction, which never auto-opens Layout Preview either); does not
        open either one on its own.
        """
        kind, key = "", ""
        if layernum is not None:
            metal = self.metals_list.getbylayernumber(layernum) if self.metals_list is not None else None
            if metal is not None:
                kind, key = "layer", metal.name
            elif self.dielectrics_list is not None:
                candidates = [d for d in self.dielectrics_list.dielectrics
                              if d.gdsboundary is not None and int(d.gdsboundary) == layernum]
                if candidates:
                    dielectric = min(candidates, key=lambda d: d.zmin)
                    kind, key = "dielectric", dielectric.name

        if getattr(self, "popup", None) is not None:
            self.popup.vector_widget.select_element(kind, key)
        if getattr(self, "stackup_editor_window", None) is not None:
            self.stackup_editor_window.vector_widget.select_element(kind, key)

    def open_stackup_editor(self):
        # defense in depth: the menu action is already disabled/greyed out when
        # this is False, but guard the entry point itself too in case something
        # else ever calls it directly
        if not GDS2PALACE_SUPPORTS_STACKUP_EDITOR:
            QMessageBox.warning(
                self, "Outdated gds2palace",
                "Editing stackup XML files requires a newer gds2palace than is "
                "currently installed.\n\nUpdate with:\n  pip install gds2palace --upgrade")
            return

        # local import: stackupEditor.py imports from this module, so importing
        # it at module load time here would be circular.
        # __package__ is None/"" when this module was itself loaded outside the
        # setupEM package (e.g. setupEM.py run directly), so relative import fails.
        if __package__ in (None, ""):
            from stackupEditor import StackupEditorWindow
        else:
            from .stackupEditor import StackupEditorWindow

        if getattr(self, "stackup_editor_window", None) is not None:
            self.stackup_editor_window.raise_()
            self.stackup_editor_window.activateWindow()
            return

        initial_filename = self.saved_values.get("SubstrateFile") if isinstance(self.saved_values, dict) else None
        self.stackup_editor_window = StackupEditorWindow(self, initial_filename=initial_filename)
        self.stackup_editor_window.vector_widget.elementSelected.connect(self._forward_stackup_selection_to_layout_preview)
        self.stackup_editor_window.destroyed.connect(lambda: setattr(self, "stackup_editor_window", None))
        self.stackup_editor_window.destroyed.connect(lambda: self._forward_stackup_selection_to_layout_preview("", ""))
        self.stackup_editor_window.show()

    def get_layout_preview_markers(self):
        """Hook: return the current list of "marker" objects to highlight in the
        Layout Preview window on top of the GDS layers - EM ports for setupEM,
        thermal sources/constant-temperature boundaries for setupThermal. Each
        item is a dict with at least "source_layernum" (the GDS layer its
        marker geometry lives on), "kind" (a short tag - "port", "source",
        "boundary" - that layout_preview.py uses to pick a label/marker style),
        and "group" (the legend section label to place it under, e.g. "Ports",
        "Sources", "Boundaries" - kept separate per the app's own concept, not
        merged into one section). Remaining keys are kind-specific: ports carry
        the same fields as simulation_ports_to_struct() in setupEM.py
        (portnumber, direction, voltage, ...); thermal objects carry the same
        fields as thermal_objects_to_struct() in setupThermal.py (type, plus
        power or temp).

        Default here is "no markers"; setupEM.py's and setupThermal.py's
        MainWindow both override this with their real data - same injection
        pattern as VectorWidget's dielectric_color_fn/metal_label_fn hooks
        above.
        """
        return []

    def open_layout_preview(self):
        # local import: layout_preview.py imports from this module (MainWindowBase),
        # so importing it at module load time here would be circular.
        if __package__ in (None, ""):
            from layout_preview import LayoutPreviewWindow
        else:
            from .layout_preview import LayoutPreviewWindow

        if getattr(self, "layout_preview_window", None) is not None:
            # re-read everything on every deliberate "go check the layout"
            # action, rather than silently showing whatever it last had -
            # unlike the Stackup Preview popup, this re-reads the whole GDS
            # file from disk, so it only happens here (an explicit menu
            # click), not automatically on every stackup/tab change
            self.layout_preview_window.refresh()
            self.layout_preview_window.raise_()
            self.layout_preview_window.activateWindow()
            return

        self.layout_preview_window = LayoutPreviewWindow(self)
        self.layout_preview_window.destroyed.connect(lambda: setattr(self, "layout_preview_window", None))
        self.layout_preview_window.layerSelected.connect(self._forward_layout_selection_to_stackup)
        # sync immediately to whatever's already selected in an open Stackup
        # Preview/Editor, rather than waiting for the next selection change
        kind, key = getattr(self, "_stackup_selection", ("", ""))
        self._forward_stackup_selection_to_layout_preview(kind, key)
        self.layout_preview_window.show()

    def open_simplify_gds(self):
        # local import: gds_simplify_for_em.run_simplify() imports gds_prepare_for_EM
        # lazily, but import the dialog module itself here
        # (not at module load time) for the same circular-import reason as
        # open_stackup_editor()/open_layout_preview() above
        if __package__ in (None, ""):
            from simplify_gds import SimplifyGdsDialog
        else:
            from .simplify_gds import SimplifyGdsDialog

        if getattr(self, "simplify_gds_window", None) is not None:
            self.simplify_gds_window.raise_()
            self.simplify_gds_window.activateWindow()
            return

        gds_path = self.saved_values.get("GdsFile") if isinstance(self.saved_values, dict) else None
        if not gds_path or not os.path.isfile(gds_path):
            QMessageBox.warning(self, "Error", "Load a GDSII file on the Input Files tab first")
            return
        if self.metals_list is None:
            QMessageBox.warning(self, "Error", "Load an XML stackup file on the Input Files tab first")
            return

        self.simplify_gds_window = SimplifyGdsDialog(self)
        self.simplify_gds_window.destroyed.connect(lambda: setattr(self, "simplify_gds_window", None))
        self.simplify_gds_window.show()
