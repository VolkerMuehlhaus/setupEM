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
field_viewer.py

In-app 3D field result viewer, built on PyVista/pyvistaqt, embedded in one
window - an alternative to launching external ParaView
(setup_common.py's _open_in_paraview(), still available unchanged via the
"View fields in Paraview..."/"View in ParaView" buttons). Reads the same
.pvd/.pvtu/.vtu files those buttons already locate
(palace_results.find_paraview_files() / thermal_results.find_thermal_paraview_file()),
and adds a single axis-aligned clip plane (X/Y/Z + a position slider - not
PyVista's free-orientation drag-widget, a deliberate UX choice) plus a
field/array picker defaulting to a per-solver preset (E-field magnitude for
Palace, temperature for Elmer thermal).

Normally opened from setupEM's/setupThermal's Create Model tab ("View fields
(3D viewer)..." button, see CreateModelTab.open_field_viewer() in
setupEM.py/setupThermal.py) - but also runnable standalone, either directly
(`python field_viewer.py <file_path> [--source palace|elmer_em|elmer_thermal]`)
or via the `fieldViewer` console script installed with this package (see
main() below and pyproject.toml).

Three sources: Palace (setupEM Palace mode), Elmer-as-EM-solver (setupEM
Elmer mode) and Elmer thermal (setupThermal). Palace and Elmer-EM both write
field-dump VTU output in the same um-scale coordinates as the input GDSII
(confirmed against real field dumps from both), but under different point-
data array names (Palace: E_real/E_imag; Elmer EM: "electric field re"/
"electric field im", with spaces - see _E_FIELD_COMPLEX_KEYS). Elmer thermal
is the odd one out: its VTU is written in real SI meters, not um (see
_POSITION_SCALE_TO_UM). Its main array is the scalar temperature; with
gds2palace's heat_flux_output it also has the vectors "temperature flux"
(W/m²) and "temperature grad" (K/m).

Keys (3D view focused): R/F/Home reset camera, I isometric, X/Y/Z axis views
(Shift: negative side), +/- zoom, arrows pan, O parallel projection, M find
max., A arrows, P probe, PgUp/PgDn clip plane, Ctrl+C copy. VTK's own letter
keys (w, s, 3, q, e, ...) are disabled. A right click (no drag) opens the
context menu; a right drag still zooms.

Value markers (same feature as EMStudio's port of this viewer): with Probe
on, a left click without drag picks the rendered surface (any angle; clipped
solid, cut face or 2D plane) and adds a numbered marker with the field value
interpolated from the full mesh. The right-click menu adds "Jump to Maximum
in Cut Plane" (clip on) and "... on Surface of Body N" (Elmer GeometryIds;
whole shown surface without them). Markers are re-read when the field, file
or cycle changes.
"""

import argparse
import glob
import os
import re
import sys
import time
import xml.etree.ElementTree as ET

import numpy as np
import pyvista as pv

from PySide6.QtWidgets import (
    QApplication, QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox,
    QLabel, QPushButton, QRadioButton, QButtonGroup, QCheckBox,
    QSlider, QComboBox, QLineEdit, QStyleFactory, QColorDialog, QMenu, QWidget,
    QSplitter, QTableWidget, QTableWidgetItem, QAbstractItemView, QHeaderView,
)
from PySide6.QtCore import Qt, QThread, QTimer, Signal, QEvent, QPoint
from PySide6.QtGui import QShortcut, QKeySequence, QColor
try:    # VTK 9.6 moved GetDimension to vtkCellTypeUtilities and deprecated the old one (a warning on every load)
    from vtkmodules.vtkCommonDataModel import vtkCellTypeUtilities as vtkCellTypes
except ImportError:
    from vtkmodules.vtkCommonDataModel import vtkCellTypes
from vtkmodules.vtkRenderingCore import (
    vtkActor2D, vtkCellPicker, vtkCoordinate, vtkPolyDataMapper2D,
)
# After PySide6: pyvistaqt binds via qtpy, which picks whichever Qt binding is
# already imported - otherwise PyQt5 if installed (e.g. pulled in by another
# package), and QtInteractor then can't be parented to this PySide6 window
# when field_viewer.py runs standalone.
from pyvistaqt import QtInteractor

# __package__ is None/"" when this file is run directly rather than imported as part
# of the setupEM package, so relative import fails - same dual-mode pattern used
# throughout setupEM.py/setup_common.py/result_viewer.py for sibling imports.
if __package__ in (None, ""):
    from palace_results import find_paraview_files, is_amr_iteration_path
    from thermal_results import find_thermal_paraview_file, temperature_key, is_temperature_array, THERMAL_ARRAY_UNITS, \
        read_body_names, read_source_devices
    from cli_common import add_version_argument
else:
    from .palace_results import find_paraview_files, is_amr_iteration_path
    from .thermal_results import find_thermal_paraview_file, temperature_key, is_temperature_array, THERMAL_ARRAY_UNITS, \
        read_body_names, read_source_devices
    from .cli_common import add_version_argument


# Axis name -> unit normal vector, for both the clip plane and the slider's bounds lookup.
_AXIS_NORMAL = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 1.0, 0.0), "Z": (0.0, 0.0, 1.0)}
_AXIS_BOUNDS_INDEX = {"X": (0, 1), "Y": (2, 3), "Z": (4, 5)}  # into mesh.bounds
_AXIS_POINT_INDEX = {"X": 0, "Y": 1, "Z": 2}  # into a mesh.points row

# "Up" vector for the axis-view buttons (_set_view()) - X/Y views use +Z as up
# (the natural choice when Z is still on-screen), Z views use +Y as up instead
# (since +Z can't be its own up vector when looking straight down/up the Z axis)
# - the same convention CAD tools/ParaView use for their standard axis views.
_VIEW_UP = {"X": (0.0, 0.0, 1.0), "Y": (0.0, 0.0, 1.0), "Z": (0.0, 1.0, 0.0)}

# Slider is an integer widget - this many steps across the mesh's extent on the
# selected axis gives smooth-feeling dragging without needing float-valued Qt
# sliders. High resolution matters beyond just "smooth dragging": _move_slider_
# to_max() sets the slider to the nearest step to a computed position, and that
# quantization is visible - e.g. a small Elmer thermal domain (~2.3 mm) only got
# ~2.3 um per step at 1000 steps, enough to visibly miss the actual hotspot by
# up to half a step. A million steps keeps that error under a nanometer even
# for a millimeter-scale domain; doesn't affect mouse-drag feel either way,
# since Qt interpolates a slider continuously with the pointer regardless of
# its integer step count.
_SLIDER_STEPS = 1_000_000

# Pixel size for the plain pv.Plotter used in --screenshot/headless mode (see
# FieldViewerWindow._build_ui()) - no GUI window to inherit a size from there.
_SCREENSHOT_WINDOW_SIZE = (1280, 960)

# A mouse press that moves less than this (pixels) before release is a click
# (probe marker / context menu), not a drag (orbit / zoom).
_CLICK_SLOP_PX = 6
# Right-click this close to a marker (pixels) offers "Remove Marker N".
_MARKER_HIT_PX = 12
# Unit of the temperature in the color scale, the color range and the markers: (combo text, key).
_TEMP_UNITS = (("°C", "C"), ("K", "K"), ("ΔT to model min.", "dT"))
_TEMP_UNIT_KEYS = tuple(key for _, key in _TEMP_UNITS)


def _preferred_temperature_unit(main_window):
    """The temperature unit of the calling window's preferences ("C" or "K"), °C without one."""
    preference = getattr(main_window, "temperature_unit", None)
    unit = preference() if callable(preference) else None
    return unit if unit in _TEMP_UNIT_KEYS else "C"
# Marker dots: a dark ring around a bright dot, drawn over the model.
_MARKER_DOT_STYLE = ((13, (0.0, 0.0, 0.0)), (9, (1.0, 0.0, 1.0)))

# Color schemes of the 3D view's right-click menu, besides the default of each field (matplotlib name: menu text).
COLOR_SCHEMES = {"plasma": "Plasma (blue to yellow)", "hot": "Hot (black, red, yellow, white)"}

# Sources this viewer knows a tailored default array/colormap for. Anything else
# (not currently reachable from the app, but kept open for standalone use) falls
# back to the generic "first available array" behavior in _pick_default_array().
_PALACE = "palace"
_ELMER_EM = "elmer_em"
_ELMER_THERMAL = "elmer_thermal"

# Multiplier to convert a mesh's native point coordinates to um, for DISPLAY only
# (the clip plane's own math stays in native coordinates - only the position
# label shown to the user is rescaled). The two solvers' field-dump VTUs are NOT
# in the same native unit:
#  - Palace: config.json's Model.L0 (e.g. 1e-06) is the factor Palace itself
#    multiplies its raw mesh coordinates by to get real SI meters for the
#    physics - i.e. the raw exported coordinates are already in um (confirmed:
#    a real Palace field dump's bounds, e.g. x in [-134, 50], are exactly
#    chip-scale um numbers, not 134-meter ones), so no rescale is needed.
#  - Elmer-as-EM-solver: also um already (confirmed against a real field dump:
#    x in [-333, 543], same chip-scale magnitude as Palace's) - unlike Elmer
#    thermal below, despite both being "Elmer" output.
#  - Elmer thermal: writes real SI meters (same convention thermal_results.py's
#    own _METERS_TO_UM constant already documents and corrects for elsewhere
#    in this package), so this needs the 1e6 m->um factor.
_POSITION_SCALE_TO_UM = {_PALACE: 1.0, _ELMER_EM: 1.0, _ELMER_THERMAL: 1e6}

# Point-data array names for the complex E-field, per source - not a shared
# convention between Palace and Elmer-as-EM-solver despite both being a
# frequency-domain phasor E-field: Palace names them "E_real"/"E_imag",
# Elmer's field-dump instead uses "electric field re"/"electric field im"
# (with spaces - confirmed against a real Elmer-EM field dump). Elmer thermal
# has no E-field, so it's absent from this dict.
_E_FIELD_COMPLEX_KEYS = {
    _PALACE: ("E_real", "E_imag"),
    _ELMER_EM: ("electric field re", "electric field im"),
}

# Real-part array name per source, for the CLI's --field e/b/s shorthand (see
# _resolve_field_shorthand()) - same naming mismatch as _E_FIELD_COMPLEX_KEYS
# above, just for the real-only part plus B-field and the Poynting vector.
# "s" has no Elmer-EM entry: that field dump has no Poynting-vector array
# (confirmed against a real Elmer-EM field dump - only E/B field re/im).
# "temp" isn't here at all - Elmer thermal's temperature array is found by
# thermal_results.temperature_key(), as in _pick_default_array().
_FIELD_REAL_KEY = {
    "e": {_PALACE: "E_real", _ELMER_EM: "electric field re"},
    "b": {_PALACE: "B_real", _ELMER_EM: "magnetic flux density re"},
    "s": {_PALACE: "S"},
}

# Arrays where a dB range means 20*log10(ratio) (field/amplitude convention)
# rather than 10*log10(ratio) (power/intensity convention) - see
# _db_range_to_clim(). Built from _FIELD_REAL_KEY's E/B entries plus their
# imaginary-part/magnitude counterparts; anything not in this set (S, U_e,
# U_m, an unrecognized --array value) uses the power convention instead.
_FIELD_AMPLITUDE_ARRAYS = {
    "E_real", "E_imag", "E_magnitude", "B_real", "B_imag",
    "electric field re", "electric field im",
    "magnetic flux density re", "magnetic flux density im",
    "magnetic field strength re", "magnetic field strength im",
}

# Vector-arrow (glyph) overlay auto-sizing: the largest arrow is scaled to span
# a percentage of the mesh's own bounding-box diagonal (the "Arrow size"
# slider, in percent - see _add_vector_glyphs()), regardless of the selected
# array's physical units/magnitude - E-field (V/m) and B-field (T) values
# differ by many orders of magnitude, so a fixed/manual arrow length would be
# either invisible or overwhelming depending on which array is selected; the
# bounding-box-relative scaling keeps arrows a sensible, consistent on-screen
# size no matter which vector field or domain scale is loaded, and the slider
# then lets the user scale that up or down to taste.
_VECTOR_ARROW_TARGET_FRACTION_PERCENT_DEFAULT = 2
# QSlider is integer-only, so a 0.2% step is represented as an integer count
# of fifth-percent units internally (arrow_size_slider's range/value are in
# these units) - see _on_arrow_size_changed()/_add_vector_glyphs() for the
# conversion back to a plain percentage.
_ARROW_SIZE_STEP_PERCENT = 0.2
_ARROW_SIZE_MIN_PERCENT = 0.2
_ARROW_SIZE_MAX_PERCENT = 10
# Shortest arrow (smallest-magnitude point actually glyphed) is still drawn at
# this fraction of the longest arrow's length, rather than shrinking toward
# zero - a raw linear magnitude->length mapping doesn't work here (confirmed
# empirically: real Palace E-field data spans ~8 orders of magnitude, same
# dynamic range that already forces _pick_default_array() to use a log color
# scale - a linear-scaled arrow length made every arrow but the single
# hottest point invisibly short).
_VECTOR_ARROW_MIN_LENGTH_RATIO = 0.15
# Arrow length modes (the dropdown next to "Show arrows", --arrow-length):
# (key, label). Fixed: one length, direction only. Scaled: length and color
# on the legend's scale and range. Log N: length on a log scale over the N
# decades below the largest displayed value; weaker arrows are hidden.
ARROW_LENGTH_MODES = (
    ("fixed", "Fixed"),
    ("scaled", "Scaled"),
    ("log2", "Log 2 decades"),
    ("log3", "Log 3 decades"),
    ("log4", "Log 4 decades"),
)
_ARROW_LOG_DECADES = {"log2": 2, "log3": 3, "log4": 4}
# Decimation tolerance (fraction of bounding box length) passed to
# pv.DataSet.glyph() as a multiple of the current arrow size, not a fixed
# value - without any decimation, a dense field-dump mesh (tens/hundreds of
# thousands of points) would get one arrow per point, unreadable and slow to
# render. Tying it to arrow size (rather than a constant) means "Arrow size"
# also controls arrow count: smaller arrows need less spacing to stay
# readable, so shrinking them packs more in; bigger arrows need more room to
# avoid overlapping, so enlarging them thins them out. At 8% arrow size (the
# default before 0.21.0, now 2%) this reproduces the original fixed 0.02
# tolerance exactly.
_VECTOR_ARROW_DECIMATION_RATIO = 0.25


def arrow_lengths(magnitudes, mode, max_length, clim=None, use_log=False):
    """Which points get an arrow, and how long, for one arrow length mode.
    Qt-free, so it can be tested on its own.
    Args:
        magnitudes (numpy array): field magnitude per point
        mode (string): a key of ARROW_LENGTH_MODES
        max_length (float): length of the longest arrow
        clim ((lo, hi) or None): "scaled" only - the legend's color range; None
            uses the magnitudes' own range
        use_log (bool): "scaled" only - the legend uses a log scale (ignored if lo <= 0)
    Returns:
        (keep, lengths): boolean mask of the points that get an arrow, and the
        lengths of those points in the same order; (None, None) if no arrow
        can be drawn (all-zero field, empty or inverted range)
    """
    magnitudes = np.asarray(magnitudes, dtype=float)
    if magnitudes.size == 0:
        return None, None
    peak = float(magnitudes.max())
    if mode == "fixed":
        keep = magnitudes > 0                       # a zero vector has no direction
        if not keep.any():
            return None, None
        return keep, np.full(int(keep.sum()), float(max_length))
    if mode == "scaled":
        lo, hi = clim if clim is not None else (float(magnitudes.min()), peak)
        if hi <= lo:
            return None, None
        keep = magnitudes >= lo                      # below the legend range: no arrow
        if not keep.any():
            return None, None
        kept = np.clip(magnitudes[keep], lo, hi)
        if use_log and lo > 0:
            normalized = np.log10(kept / lo) / np.log10(hi / lo)
        else:
            normalized = (kept - lo) / (hi - lo)
    elif mode in _ARROW_LOG_DECADES:
        if peak <= 0:
            return None, None
        decades = _ARROW_LOG_DECADES[mode]
        keep = magnitudes >= peak * 10.0 ** (-decades)   # weaker than the span: no arrow
        normalized = 1.0 + np.log10(magnitudes[keep] / peak) / decades
    else:
        raise ValueError(f"unknown arrow length mode {mode!r}")
    return keep, max_length * (_VECTOR_ARROW_MIN_LENGTH_RATIO
                               + (1.0 - _VECTOR_ARROW_MIN_LENGTH_RATIO) * normalized)


def aim_camera(plotter, focus=None, zoom=None):
    """Move the camera sideways so that focus (a point in the mesh's units) is in the middle of the picture, keeping
    its direction, then magnify by zoom. For --screenshot, after the view is set and fitted."""
    camera = plotter.camera
    if focus is not None:
        shift = np.asarray(focus, dtype=float) - np.array(camera.focal_point)
        camera.focal_point = tuple(np.array(camera.focal_point) + shift)
        camera.position = tuple(np.array(camera.position) + shift)
    if zoom:
        camera.zoom(zoom)
    plotter.reset_camera_clipping_range()


def _load_full_mesh(file_path, cycle_index=None):
    """Read file_path (.pvd/.pvtu/.vtu) into one pv.UnstructuredGrid/PolyData,
    plus which cycle (0-based) was used and how many cycles the file has.

    pv.read() on a .pvtu/.vtu returns the dataset directly - always exactly
    one cycle (cycle_index 0, num_cycles 1).

    A .pvd (Palace's field-dump time/cycle collection) is a small XML index
    of one <DataSet>/timestep per solved cycle - a multi-frequency Palace
    "fdump" run (Solver.Driven.Samples with more than one Freq entry) writes
    one cycle per solved frequency (confirmed empirically against a real
    2-frequency run: 2 <DataSet> entries, 2 pv.get_reader().time_values).
    Reading a .pvd needs pv.get_reader()'s explicit time-series API
    (PVDReader.time_values / set_active_time_value()) - NOT plain pv.read(),
    which silently collapses a .pvd to whichever single time step happens to
    be a freshly constructed reader's default (confirmed empirically: the
    FIRST cycle, not the last, and not configurable through pv.read() at
    all). That silent, unconfigurable collapse - not a genuine "1-block
    MultiBlock" as this function used to assume - is what made every other
    cycle unreachable before cycle_index existed.

    cycle_index (0-based) selects which cycle to return; None (the default)
    picks the FIRST one, matching the "Cycle 1" default the Cycle combo/
    --cycle both start from.

    Raises ValueError if cycle_index is out of range for the file's actual
    number of cycles.
    """
    if os.path.splitext(file_path)[1].lower() == ".pvd":
        reader = pv.get_reader(file_path)
        time_values = reader.time_values
        num_cycles = len(time_values)
        if num_cycles == 0:
            raise ValueError(f"No cycles found in {file_path}")
        if cycle_index is None:
            cycle_index = 0
        elif not (0 <= cycle_index < num_cycles):
            raise ValueError(
                f"cycle {cycle_index + 1} out of range for {file_path} "
                f"(has {num_cycles} cycle(s))")
        reader.set_active_time_value(time_values[cycle_index])
        data = reader.read()
        if isinstance(data, pv.MultiBlock):
            for block in reversed(data):
                if block is not None:
                    return block, cycle_index, num_cycles
            raise ValueError(
                f"No readable block found in {file_path} at cycle {cycle_index + 1}")
        return data, cycle_index, num_cycles

    if cycle_index not in (None, 0):
        raise ValueError(
            f"cycle {cycle_index + 1} out of range for {file_path} (has 1 cycle)")
    return pv.read(file_path), 0, 1


# Elmer-as-EM-solver's per-step field-dump file name suffix, e.g. fields_t0002.vtu
# or (multi-partition index) fields_t0002.pvtu - the step number is the 1-based
# row of frequencies.dat that was solved for it.
_ELMER_STEP_RE = re.compile(r"_t(\d+)\.p?vtu$", re.IGNORECASE)

# How far into a .vtu file to look for its <PointData> header in
# _piece_point_arrays() - the XML header precedes any (possibly huge, possibly
# binary/appended) array data, so this covers it without reading the whole file.
_VTU_HEADER_BYTES = 65536

# Point-data arrays of Palace's AMR error-indicator cycle (appended to a field
# dump's .pvd after the solved frequencies; confirmed against a real Palace
# dump: Cycle000002/data.pvtu with only these two point arrays). A cycle whose
# point data is a subset of these is labeled "error indicator", not by its
# timestep - see _describe_pvd_cycles().
_ERROR_INDICATOR_ARRAYS = {"Indicator", "Rank"}


def _read_elmer_frequencies(file_path):
    """{step (1-based int): frequency in Hz} from the frequencies.dat an Elmer-EM
    run solved for - gds2palace writes it into the run directory ("frequency =
    variable time / include frequencies.dat"), one "<step> <Hz>" row per solved
    frequency, while Elmer itself writes the field dumps into the mesh/ folder
    below it, so look next to file_path first, then one level up. Empty dict if
    not found or unparsable - callers then just fall back to unlabeled entries."""
    folder = os.path.dirname(os.path.abspath(file_path))
    for d in (folder, os.path.dirname(folder)):
        path = os.path.join(d, "frequencies.dat")
        if not os.path.isfile(path):
            continue
        frequencies = {}
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 2:
                        frequencies[int(parts[0])] = float(parts[1])
        except (OSError, ValueError):
            return {}
        return frequencies
    return {}


def _format_ghz(frequency_hz):
    return f"{frequency_hz / 1e9:g} GHz"


def _piece_point_arrays(path):
    """Set of point-data array names in the dataset file a .pvd <DataSet> points
    at (empty: none at all), or None if that can't be told cheaply - read from
    the file's XML header only, never its array data. Used to label Palace's
    appended AMR error-indicator cycle as such before the user ever selects it
    - see _describe_pvd_cycles()."""
    try:
        if path.lower().endswith(".pvtu"):
            # A .pvtu is just a small XML index: <PPointData> lists the arrays.
            root = ET.parse(path).getroot()
            ppoint = root.find(".//PPointData")
            return set() if ppoint is None else {a.get("Name", "") for a in ppoint}
        with open(path, "rb") as f:
            head = f.read(_VTU_HEADER_BYTES).decode("latin-1")
    except (OSError, ET.ParseError):
        return None
    match = re.search(r"<PointData\b[^>]*?(/?)>", head)
    if match is None:
        # No <PointData> in a complete small file means none at all; in a
        # truncated read of a bigger one, we just don't know.
        return set() if len(head) < _VTU_HEADER_BYTES else None
    if match.group(1) == "/":
        return set()
    end = head.find("</PointData>", match.end())
    if end < 0:
        return None
    return set(re.findall(r'<DataArray\b[^>]*?\bName="([^"]*)"', head[match.end():end]))


def _describe_pvd_cycles(file_path, source):
    """Human-readable label per cycle of a .pvd collection, in the same order as
    _load_full_mesh()'s cycle_index (the reader's sorted time_values), or None
    if file_path isn't a .pvd or can't be read - the caller then keeps the
    plain "Cycle N" labels.

    What a cycle's <DataSet timestep="..."> means depends on the solver:
     - Palace driven field dumps: the saved frequency in GHz (confirmed against
       a real run - timestep="6" for Solver.Driven Freq [6.0]).
     - Elmer-as-EM-solver: the solver time step, i.e. the 1-based row of
       frequencies.dat ("frequency = variable time") - mapped to its Hz value.
    Palace's AMR error-indicator dump, appended as an extra cycle, has a
    timestep that is NOT a frequency (observed as 99 and 999) - it is detected
    from its file's header, never from its timestep value: labeled "error
    indicator" when its point data is only Indicator/Rank (how Palace writes
    it, see _ERROR_INDICATOR_ARRAYS), or "geometry" when it has no point data
    at all. The 1-based cycle number is kept in every label so it still matches
    field_viewer.py's --cycle N.
    """
    if os.path.splitext(file_path)[1].lower() != ".pvd":
        return None
    try:
        time_values = list(pv.get_reader(file_path).time_values)
        root = ET.parse(file_path).getroot()
    except Exception:
        return None
    base = os.path.dirname(os.path.abspath(file_path))
    point_arrays = {}
    for dataset in root.iter("DataSet"):
        try:
            timestep = float(dataset.get("timestep"))
        except (TypeError, ValueError):
            continue
        point_arrays[timestep] = _piece_point_arrays(os.path.join(base, dataset.get("file", "")))
    elmer_frequencies = _read_elmer_frequencies(file_path) if source == _ELMER_EM else {}

    labels = []
    for i, t in enumerate(time_values):
        number = f"cycle {i + 1}"
        arrays = point_arrays.get(t)
        if arrays is not None and not arrays:
            labels.append(f"geometry ({number})")
        elif arrays and arrays <= _ERROR_INDICATOR_ARRAYS:
            labels.append(f"error indicator ({number})")
        elif source == _PALACE:
            labels.append(f"{t:g} GHz ({number})")
        elif source == _ELMER_EM and float(t).is_integer() and int(t) in elmer_frequencies:
            labels.append(f"{_format_ghz(elmer_frequencies[int(t)])} ({number})")
        else:
            labels.append(f"Cycle {i + 1}")
    return labels


def _attach_complex_e_magnitude(mesh, source):
    """Compute and attach the complex E-field magnitude as point_data['E_magnitude'],
    for a source with a driven-frequency (phasor, not time-domain) E-field - see
    _E_FIELD_COMPLEX_KEYS for the real/imag array names per source. Per-component
    magnitude first (sqrt(real^2+imag^2)), then the vector norm across the 3
    components - this is the RMS/peak magnitude of the complex phasor, not just
    |E_real|. No-op if source isn't in _E_FIELD_COMPLEX_KEYS (e.g. Elmer thermal),
    or the expected arrays aren't actually present in this particular file - caller
    falls back to the generic "first available array" picker in that case.
    """
    keys = _E_FIELD_COMPLEX_KEYS.get(source)
    if keys is None:
        return
    real_key, imag_key = keys
    if real_key not in mesh.point_data or imag_key not in mesh.point_data:
        return
    per_component = np.sqrt(mesh[real_key] ** 2 + mesh[imag_key] ** 2)
    mesh["E_magnitude"] = np.linalg.norm(per_component, axis=1)


def _exact_clip_by_axis(mesh, axis, position, sign, slice_only=False):
    """Exact geometric clip on an axis-aligned plane (pv.DataSet.clip()) - cuts
    every cell straddling the plane and interpolates new points to build a
    perfectly flat cut face. Precise, but expensive on a large mesh: ~22s on a
    real 5.3M-point/530K-cell Palace field dump, long enough to freeze the Qt
    event loop and trigger the OS's "not responding" warning (reported on
    Ubuntu) on every slider move or axis switch with clipping enabled -
    that's why FieldViewerWindow always runs this via _ClipWorker on a
    background thread rather than calling it directly from _redraw().

    A cheaper point-mask + extract_points() alternative (keep/drop whole
    boundary cells instead of cutting them, ~70x faster on the same dataset)
    was tried and rejected - it produced a visibly jagged/faceted cut face on
    this mesh's coarser regions instead of a clean flat one, which matters
    more here than raw speed for an inspection tool actually being looked at.

    slice_only=True (the "2D plane only" checkbox) returns pv.DataSet.slice()
    instead - the bare flat cross-section where the plane intersects the
    mesh, with nothing else. clip() keeps the entire remaining 3D solid on
    one side of the plane, so its own far surfaces - and, for a hollow
    conductor, whatever lies behind the hole where its interior is empty -
    can render as if they were part of the cut face, misleadingly showing
    background geometry that plane didn't actually cut through. A slice has
    no such backdrop: solid where the plane crosses material, a real gap
    where it crosses empty/hollow space, nothing behind it either way. sign
    is meaningless for a slice (there's no "side" to keep), so it's ignored
    in this branch - accepted anyway so callers can pass the same cache
    key/thread signature regardless of which mode is active.
    """
    base_normal = _AXIS_NORMAL[axis]
    origin = tuple(position if i == list(base_normal).index(1.0) else 0.0 for i in range(3))
    if slice_only:
        return mesh.slice(normal=base_normal, origin=origin)
    normal = tuple(n * sign for n in base_normal)
    return mesh.clip(normal=normal, origin=origin)


def _outer_surface(mesh):
    """Outer surface of mesh, keeping its point data - used by the "Jump to
    Maximum on Surface of Body N" marker action. pyvista < 0.47 has no
    algorithm keyword."""
    try:
        return mesh.extract_surface(algorithm="dataset_surface")
    except TypeError:
        return mesh.extract_surface()


def _visible_surface(mesh):
    """What is drawn of a 3D mesh: its outer surface without the faces between
    two bodies. A result written body by body (Elmer's Discontinuous Bodies,
    which keeps the jumps of flux/gradient at material interfaces) has its own
    copy of the nodes per body, so every interface between two bodies is a pair
    of coincident surface faces inside the model. Hidden at full opacity
    otherwise, they fight with the clip's cut face when the plane lies within a
    rounding error of an interface (e.g. just above a thin metal), and show as
    triangular shards there; below full opacity they show through. A face whose
    corner points all coincide with those of another face is such a pair and is
    dropped, both copies. Point and cell data (GeometryIds) are kept, so color,
    probe and markers work on it as before. A 2D slice (PolyData) is returned
    unchanged.

    Only the volume cells are used: Elmer also writes the boundary elements of
    its boundary conditions (triangles, e.g. a constant temperature on the
    backside), and a triangle on the model's outer face would pair with that
    face and cut a hole into it."""
    if not isinstance(mesh, pv.UnstructuredGrid) or mesh.n_cells == 0:
        return mesh
    types = np.unique(mesh.celltypes)
    solid = [t for t in types if vtkCellTypes.GetDimension(int(t)) == 3]
    if solid and len(solid) < len(types):
        mesh = mesh.extract_cells(np.flatnonzero(np.isin(mesh.celltypes, solid)))
    surface = _outer_surface(mesh).triangulate()
    if surface.n_cells == 0:
        return surface
    faces = surface.regular_faces
    # One 64-bit key per position (the copies of a node have identical
    # coordinates), then one per face from its three corner keys, so the
    # duplicate search is a single 1-D sort - a Palace dump has a node copy per
    # element and millions of surface faces, where a row-wise np.unique on the
    # coordinates took ~20 s. A hash collision could only hide a face from the
    # drawing, never change data.
    points = np.asarray(surface.points, dtype=np.float64)
    scale = max(float(np.ptp(points, axis=0).max()), 1e-30) * 1e-9
    grid = np.round((points - points.min(axis=0)) / scale).astype(np.uint64)
    with np.errstate(over="ignore"):
        point_key = (grid[:, 0] * np.uint64(0x9E3779B97F4A7C15)
                     ^ grid[:, 1] * np.uint64(0xC2B2AE3D27D4EB4F)
                     ^ grid[:, 2] * np.uint64(0x165667B19E3779F9))
        corners = np.sort(point_key[faces], axis=1)
        face_key = (corners[:, 0] * np.uint64(0x9E3779B97F4A7C15)
                    ^ corners[:, 1] * np.uint64(0xC2B2AE3D27D4EB4F)
                    ^ corners[:, 2] * np.uint64(0x27D4EB2F165667C5))
    _, first, counts = np.unique(face_key, return_inverse=True, return_counts=True)
    single = counts[first] == 1
    if single.all():
        return surface
    return _outer_surface(surface.extract_cells(np.flatnonzero(single)))


class _ClipWorker(QThread):
    """Runs _exact_clip_by_axis() on a background thread - see that function's
    docstring for why this can't just run inline in _redraw(). Always given a
    private, deep-copied mesh (see FieldViewerWindow._full_mesh_for_clip) that
    only this worker ever touches - never the live self._full_mesh the GUI
    thread renders directly and mutates (add_mesh()'s active-scalars
    assignment, _add_vector_glyphs()'s point-data add/delete) - so there is no
    object either thread can race on, regardless of timing or mesh size.

    Emits exactly one of succeeded/failed, tagged with the (axis, position,
    sign, slice_only, generation) it was computed for, so a result that's no
    longer relevant (the user has since moved to a different axis/position/
    sign/mode, or loaded a different file entirely - see
    FieldViewerWindow._mesh_generation) can be told apart from one that's
    still current - see FieldViewerWindow._on_clip_succeeded(), which
    compares this against the currently-desired key rather than trusting an
    opaque "is this the latest request" counter, so a result stays usable
    even if something unrelated (opacity, color scale, ...) redrew in the
    meantime while this was still computing.
    """
    succeeded = Signal(object, str, float, int, bool, int)  # (clipped_mesh, axis, position, sign, slice_only, generation)
    failed = Signal(str, str, float, int, bool, int)        # (error_message, axis, position, sign, slice_only, generation)

    def __init__(self, mesh, axis, position, sign, slice_only, generation):
        super().__init__()
        self._mesh = mesh
        self._axis = axis
        self._position = position
        self._sign = sign
        self._slice_only = slice_only
        self._generation = generation

    def run(self):
        try:
            result = _exact_clip_by_axis(
                self._mesh, self._axis, self._position, self._sign, self._slice_only)
        except Exception as exc:
            self.failed.emit(
                str(exc), self._axis, self._position, self._sign, self._slice_only, self._generation)
            return
        self.succeeded.emit(
            result, self._axis, self._position, self._sign, self._slice_only, self._generation)


def _array_magnitudes(values):
    """Reduce a point-data array to per-node magnitude: the vector norm across
    components for a multi-component array (matches VTK's own default coloring
    of e.g. a 3-component field), or the values themselves for a scalar one."""
    return np.linalg.norm(values, axis=1) if values.ndim > 1 else values


def _pick_default_array(mesh, source):
    """Return (array_name, colormap, log_scale) for the initial view, per source.
    Falls back to the first available point-data array (any source, including an
    unrecognized one) if the tailored preset array isn't actually present - same
    graceful-degradation spirit as the rest of this viewer's array handling.

    E-field magnitude gets a log color scale: near-field magnitude routinely spans
    many orders of magnitude between a source/sharp-edge hotspot and the rest of
    the domain (confirmed on a real Palace field dump: 0.23 to 1.1e7, i.e. ~8
    decades) - a linear scale renders as almost entirely one color, with only the
    single hottest point visibly distinct. Temperature has no such convention
    (and Elmer thermal data doesn't show this kind of extreme spread), so it
    stays linear.
    """
    available = list(mesh.point_data.keys())
    if source in (_PALACE, _ELMER_EM) and "E_magnitude" in available:
        return "E_magnitude", "turbo", True
    if source == _ELMER_THERMAL:
        temp_key = temperature_key(available)
        if temp_key is not None:
            return temp_key, "coolwarm", False
    return (available[0], "viridis", False) if available else (None, "viridis", False)


def _resolve_field_shorthand(shorthand, mesh, source):
    """Map a CLI --field shorthand ("e"/"b"/"s"/"temp") to an actual
    point-data array name present in mesh, for this source. Returns None if
    the shorthand doesn't apply to this source (e.g. "s" for Elmer-EM, which
    has no Poynting-vector array) or the expected array isn't actually in
    this particular file - the caller turns that into a clear CLI error
    rather than silently keeping whatever array was already selected.
    "temp" has no fixed name (same as _pick_default_array()'s own handling),
    so it's resolved via substring match instead of _FIELD_REAL_KEY.
    """
    if shorthand == "temp":
        key = temperature_key(mesh.point_data.keys())
    else:
        key = _FIELD_REAL_KEY.get(shorthand, {}).get(source)
    return key if key is not None and key in mesh.point_data else None


def _is_field_amplitude_array(array_name):
    """True for an E/B-field array (dB range uses 20*log10 - see
    _db_range_to_clim()), False for anything else (S, U_e, U_m, an
    unrecognized --array value), which uses 10*log10 instead."""
    return array_name in _FIELD_AMPLITUDE_ARRAYS


# Log color scale range below the maximum, offered in the "Range" dropdown -
# see FieldViewerWindow._get_clim(). The last entry is the default.
_LOG_RANGE_DB_CHOICES = (10, 20, 30, 40, 50, 60, 70)
_LOG_RANGE_DB_DEFAULT = 70

# Two meshes with bounding boxes this close (fraction of the diagonal) count
# as the same geometry when switching result files: camera and clip position
# are kept - see FieldViewerWindow._switch_to_file().
_SAME_BOUNDS_TOLERANCE = 1e-3


def _db_floor(array_name, clim_max, db_range):
    """Lower color limit db_range dB below clim_max: 20*log10 convention for
    E/B-field arrays, 10*log10 for everything else - see
    _is_field_amplitude_array()."""
    db_per_decade = 20.0 if _is_field_amplitude_array(array_name) else 10.0
    return clim_max / 10.0 ** (db_range / db_per_decade)


def _db_range_to_clim(mesh, array_name, db_range):
    """(floor, data_max) for a log color scale spanning db_range dB below
    array_name's own maximum in mesh, using the field-amplitude convention
    (20*log10) for E/B-field arrays and the power/intensity convention
    (10*log10) for everything else - see _is_field_amplitude_array(). Returns
    None if the array has no positive values to scale from (nothing sensible
    to show on a log scale)."""
    magnitudes = _array_magnitudes(mesh[array_name])
    positive = magnitudes[magnitudes > 0]
    if positive.size == 0:
        return None
    data_max = positive.max()
    return _db_floor(array_name, data_max, db_range), data_max


def _array_unit(array_name, source):
    """SI unit of a result array, or "" where it is not known. Only Elmer thermal results have known units
    (the model is solved in meters): temperature in K, heat flux in W/m², temperature gradient in K/m."""
    if source != _ELMER_THERMAL or not array_name:
        return ""
    if is_temperature_array(array_name):
        return "K"
    return THERMAL_ARRAY_UNITS.get(array_name.strip().lower(), "")


def _with_unit(array_name, source, temperature_unit="K"):
    """"temperature grad [K/m]", or the plain name where the unit is not known. An Elmer thermal temperature in
    temperature_unit: "temperature [°C]", "temperature [K]" or "temperature ΔT [K]" (dT)."""
    unit = _array_unit(array_name, source)
    if unit and source == _ELMER_THERMAL and is_temperature_array(array_name):
        if temperature_unit == "dT":
            return f"{array_name} ΔT [K]"
        unit = "°C" if temperature_unit == "C" else "K"
    return f"{array_name} [{unit}]" if unit else array_name


# Volume cells of a result mesh: linear and quadratic tetrahedra (the mesh also holds boundary triangles, whose
# GeometryIds are boundary numbers, not body numbers)
_VOLUME_CELL_TYPES = (pv.CellType.TETRA, pv.CellType.QUADRATIC_TETRA)

# "Bottom" / "Top" of a layer put the clip plane this fraction of the layer thickness inside it: exactly at the
# boundary, the plane lies on mesh faces, and it is not clear which side's values are shown (with heat flux output,
# there is one value per body there).
_LAYER_CLIP_INSET = 0.01


def _body_z_ranges(mesh, body_names):
    """[(name, zmin, zmax)] in the mesh's own units, one per body of an Elmer result, from its volume cells (cell
    data GeometryIds) and the body names of mesh.names. Sorted from the top down. [] without either."""
    if mesh is None or not body_names or "GeometryIds" not in mesh.cell_data:
        return []
    volume = np.isin(np.asarray(mesh.celltypes), _VOLUME_CELL_TYPES)
    if not volume.any():
        return []
    # newer pyvista (0.49 here) has cell_offsets and deprecates offset; older ones only have offset
    offsets = np.asarray(mesh.cell_offsets if hasattr(mesh, "cell_offsets") else mesh.offset)
    connectivity = np.asarray(mesh.cell_connectivity)
    z = np.asarray(mesh.points)[connectivity, 2]
    starts = offsets[:-1]
    cell_zmin = np.minimum.reduceat(z, starts)[volume]
    cell_zmax = np.maximum.reduceat(z, starts)[volume]
    body = np.asarray(mesh.cell_data["GeometryIds"]).ravel()[volume]
    ranges = []
    for body_id in np.unique(body):
        name = body_names.get(int(body_id))
        if name is None:
            continue
        in_body = body == body_id
        ranges.append((name, float(cell_zmin[in_body].min()), float(cell_zmax[in_body].max())))
    return sorted(ranges, key=lambda r: (-r[2], -r[1]))


# gds2palace splits a layer into one body per fill factor (merged vias, device blocks): Via1_x1.00, Via1_x0.44, ...
_FILL_FACTOR_SUFFIX = re.compile(r"_x\d+(\.\d+)?$")
# z ranges that differ by less than this share of the model height are the same level
_SAME_LEVEL_TOLERANCE = 1e-6
# heat sources without device data are listed by name up to this count, beyond it only counted
_MAX_SOURCE_NAMES = 3
_SOURCE_PREFIX = "source_"      # gds2palace names the body of a heat source source_<GDS layer>


def _source_label(names, devices):
    """The heat sources part of a layer menu entry: counted per device type, from thermal_sources.json (devices:
    {body name: (device type, target layer)}); heat sources without a device type by name, or counted if many."""
    counts, unnamed = {}, []
    for name in names:
        device = devices.get(name, ("", ""))[0]
        if device:
            counts[device] = counts.get(device, 0) + 1
        else:
            unnamed.append(name)
    parts = [f"{count} × {device}" for device, count in sorted(counts.items(), key=lambda item: -item[1])]
    if counts:
        if unnamed:
            parts.append(f"{len(unnamed)} other")
        return "heat sources: " + ", ".join(parts)
    if len(unnamed) <= _MAX_SOURCE_NAMES:
        return " + ".join(unnamed)
    return f"{len(unnamed)} heat sources"


def _layer_levels(ranges, devices=None):
    """The layer menu's entries: the bodies of ranges ([(name, zmin, zmax)], top down, from _body_z_ranges) that lie
    at the same z range joined into one entry, as the clip plane can't tell them apart: the fill factor parts of a
    layer (Via1_x1.00, Via1_x0.44) under the layer's name, the heat sources counted per device type (devices, from
    read_source_devices), together with the layers at their level ("Activ + heat sources: 32 × npn13G2").
    [(label, zmin, zmax)], top down."""
    devices = devices or {}
    if not ranges:
        return []
    tolerance = _SAME_LEVEL_TOLERANCE * (max(r[2] for r in ranges) - min(r[1] for r in ranges))
    levels = []     # [zmin, zmax, layer names, source names]
    for name, zmin, zmax in ranges:
        level = next((lv for lv in levels if abs(lv[0] - zmin) <= tolerance and abs(lv[1] - zmax) <= tolerance), None)
        if level is None:
            level = [zmin, zmax, [], []]
            levels.append(level)
        if name.startswith(_SOURCE_PREFIX):
            level[3].append(name)
        else:
            layer = _FILL_FACTOR_SUFFIX.sub("", name)
            if layer not in level[2]:
                level[2].append(layer)
    result = []
    for zmin, zmax, layers, sources in levels:
        parts = layers + ([_source_label(sources, devices)] if sources else [])
        label = " + ".join(parts)
        if label.startswith("heat sources"):
            label = "H" + label[1:]
        result.append((label, zmin, zmax))
    return result


class _ArrayCombo(QComboBox):
    """The Field choice: shows each array with its unit ("temperature grad [K/m]"), but currentText() and
    setCurrentText() work with the plain array name, which is what the rest of the viewer uses as the key."""

    def __init__(self, source_getter, parent=None, temperature_unit_getter=None):
        super().__init__(parent)
        self._source_getter = source_getter
        self._temperature_unit_getter = temperature_unit_getter or (lambda: "K")

    def _label(self, name):
        return _with_unit(name, self._source_getter(), self._temperature_unit_getter())

    def addItems(self, names):
        for name in names:
            self.addItem(self._label(name), name)

    def refresh_labels(self):
        """After a change of the temperature unit: the temperature shows the new one. Only the text changes, not
        the field: no signal, so a typed color range stays."""
        blocked = self.blockSignals(True)
        try:
            for index in range(self.count()):
                self.setItemText(index, self._label(self.itemData(index)))
        finally:
            self.blockSignals(blocked)

    def currentText(self):
        name = self.currentData()
        return name if name is not None else super().currentText()

    def setCurrentText(self, name):
        index = self.findData(name)
        if index >= 0:
            self.setCurrentIndex(index)


# ------------------------------------------------------------------
# Field Viewer window
# ------------------------------------------------------------------

class FieldViewerWindow(QDialog):
    """Own top-level window (no Qt parent, WA_DeleteOnClose - same lifecycle as
    ResultViewerWindow), showing one field-result file - picked from file_paths,
    which may hold more than one equally-valid result (e.g. Palace can write both
    a main "driven" field dump and a separate "driven_boundary" one, per
    excitation, per AMR iteration; neither is inherently the "right" one to
    default to, so the user picks - see _build_file_labels() for how each one
    is labeled) - with a single axis-aligned clip plane and a field/array
    picker."""

    def __init__(self, MainWindow, file_paths, source, off_screen=False, temperature_unit=None):
        """temperature_unit: "C", "K" or "dT" for Elmer thermal results; default: the calling window's
        preference, else °C. The result files stay in kelvin."""
        super().__init__()
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.MainWindow = MainWindow
        self.file_paths = list(file_paths)
        # AMR runs write a copy of every field-dump file under each iteration<N>
        # subfolder in addition to the final, most-refined pass, multiplying this
        # list by the iteration count - default to hiding those (they exist for
        # convergence tracking, not usually 3D inspection); the "Include AMR
        # iterations" checkbox in _build_ui() reveals the rest on request. Falls
        # back to the full list if every candidate is (unexpectedly) flagged as
        # an iteration path, rather than ending up with nothing to show.
        self._final_paths = [p for p in self.file_paths if not is_amr_iteration_path(p)] or self.file_paths
        self._visible_paths = self._final_paths
        self.file_path = self._visible_paths[0]
        self.source = source
        self._file_labels = self._build_file_labels(self.file_paths, source)
        # CLI-only (see main()'s --screenshot): render off-screen instead of
        # in a real, visible window - lets field_viewer.py run headless, e.g.
        # in an agent/script context with no display. The GUI (setupEM.py/
        # setupThermal.py's open_field_viewer()) never passes this, so it
        # defaults to the normal on-screen behavior there.
        self._off_screen = off_screen

        self._full_mesh = None
        self._mesh_actor = None
        # (displayed mesh, its visible surface) - see _apply_display_mesh()
        self._render_surface_cache = (None, None)
        self._vector_actor = None
        self._current_axis = "Z"
        self._load_error = None
        # Which cycle of a multi-cycle .pvd (one per solved frequency, for a
        # multi-frequency Palace fdump run) to display - see _load_full_mesh().
        # None means "this file's own first cycle" (Cycle 1). Reset to None in
        # _switch_to_file() so a cycle index from one file never leaks into a
        # different file that may have a different (or no) cycle at that
        # position.
        self._cycle_index = None
        self._num_cycles = 1
        # Indices (0-based) of cycles already discovered to have no
        # point-data at all (see _load_mesh()) - labeled "geometry" in
        # self.cycle_combo instead of "Cycle N" once visited. Reset in
        # _switch_to_file() since a different file's cycles are unrelated.
        self._cycles_without_data = set()
        # Per-cycle combo labels for the current file (frequency or "geometry",
        # see _describe_pvd_cycles()), built once per file on its first load -
        # None means "not built yet" (or not a labelable .pvd). Reset in
        # _switch_to_file() together with the cycle state above.
        self._cycle_labels = None
        # Which side of the clip plane is kept, per axis - +1 (default, matches
        # the original behavior) keeps the negative side; -1 keeps the positive
        # side instead. Updated by _set_view() to match whichever axis-view
        # button was last clicked for that axis, so the exposed cut face always
        # faces the camera: without this, the "-Z" (etc.) view button showed the
        # mesh's untouched exterior surface facing the camera instead of the cut
        # cross-section, since a fixed-direction clip's cut face pointed away
        # from a below-positioned camera (confirmed visually - "-Z" rendered as
        # a flat, featureless surface where "+Z" showed the real cross-section).
        self._clip_sign = {"X": 1, "Y": 1, "Z": 1}
        # Only the first successful render (or the first one after switching to a
        # different result file) auto-fits the camera to the mesh - every other
        # redraw (clip slider/axis, array, opacity, log scale, clim, mesh overlay
        # toggle, ...) keeps whatever pan/zoom/rotation the user currently has.
        # Without this, _redraw()'s remove_actor()-then-add_mesh() sequence
        # leaves the scene briefly actor-less, and PyVista's own "reset camera if
        # this looks like the first mesh" heuristic was firing on every redraw.
        self._camera_needs_reset = True
        # Field type the user picked in the Field combo (and its log scale /
        # colormap), restored on a cycle or file switch whenever the new data
        # has an array of that name - even after a cycle or file in between
        # lacked it and fell back to a default. See _load_mesh().
        self._preferred_array = None
        self._preferred_log = None
        self._preferred_cmap = None
        # Color scheme the user picked in the 3D view's right-click menu (a key of COLOR_SCHEMES), None: the
        # default of the field shown. Kept for all fields until the user picks another.
        self._color_scheme = None

        # Colors for mesh edges / vector arrows / scalar-bar (legend) text,
        # each changeable via a small swatch button next to its checkbox in
        # the Display group (see _build_ui()/_pick_color()) - independent of
        # the per-mesh state above, so they stay put across result-file
        # switches. Defaults: black matches PyVista's own default edge_color
        # (unchanged look for "Overlay mesh"); dimgray matches this viewer's
        # original hardcoded arrow color (see _add_vector_glyphs()); black
        # for legend text since the Display group's white control backgrounds
        # make black the more legible default here.
        self._edge_color = "black"
        self._arrow_color = "dimgray"
        self._legend_text_color = "black"

        # Background clip computation state - see _exact_clip_by_axis()/
        # _ClipWorker's docstrings for why the clip itself always runs off the
        # GUI thread. At most one _ClipWorker runs at a time: a _redraw() call
        # that arrives while one is already running just replaces
        # _pending_clip_request instead of starting a second thread - see
        # _request_clip()/_on_clip_succeeded()/_current_clip_key().
        self._clip_thread = None
        self._pending_clip_request = None
        self._clip_busy_cursor_active = False
        self._active_clip_key = None
        # Private, deep-copied mesh handed to every _ClipWorker - never
        # self._full_mesh itself. Ownership contract: once _start_clip_thread()
        # hands this to a worker and starts it, the GUI thread must never read
        # or write it again until _load_mesh() resets it to None for a new
        # mesh. This is what actually makes the GUI thread's direct touches of
        # self._full_mesh (add_mesh()'s active-scalars assignment,
        # _add_vector_glyphs()'s point-data add/delete) safe regardless of
        # timing: two distinct objects can never race on each other's
        # internals, no matter how the two threads interleave. Created lazily
        # (on first use, not eagerly on load) so a mesh clipping is never
        # enabled for doesn't pay double memory for nothing.
        self._full_mesh_for_clip = None
        # Bumped by every _load_mesh() call (see there) and folded into every
        # clip cache/request key below, so a clip result computed for a
        # previous file/load can never be mistaken for one belonging to the
        # currently displayed mesh - e.g. if the Result File combo is changed
        # while a clip is still in flight for the old file.
        self._mesh_generation = 0
        # Cache of the last background-clip result, keyed by the (axis,
        # position, sign, generation) it was computed for. Most redraw
        # triggers (opacity, log scale, clim, mesh overlay, array selection,
        # vector arrows) don't change the clip geometry at all - only
        # axis/position/sign/generation do - so reusing this avoids kicking
        # off another expensive background clip for a purely cosmetic change.
        # Also closes a real crash: on Linux and Windows, dragging the
        # opacity slider (which used to fire many rapid _redraw() calls) was
        # starting/finishing background clip threads in quick succession,
        # occasionally destroying a _ClipWorker just before Qt considered it
        # fully stopped ("QThread: Destroyed while thread is still running")
        # - this cache means opacity changes no longer touch the clip thread
        # machinery at all once one clip result exists for the current
        # axis/position/generation. See _redraw()/_on_clip_succeeded().
        self._clipped_mesh_cache = None
        self._clipped_mesh_cache_key = None
        # See _schedule_redraw()/_perform_scheduled_redraw(): coalesces any
        # number of redraw-triggering signals firing before the event loop
        # next turns into a single _redraw() call, so rapid-fire UI changes on
        # a large/complex mesh never render more than the final requested
        # state.
        self._redraw_scheduled = False

        # Press positions on the 3D view, to tell a click (probe marker /
        # context menu) from a drag (orbit / zoom) - see eventFilter().
        self._left_press_pos = None
        self._right_press_pos = None
        # Value markers: {"id", "pos" (native coords), "value"}; ids restart
        # after Clear. Values are re-read on a field/file/cycle change - see
        # _refresh_marker_values().
        self._markers = []
        self._next_marker_id = 1
        self._marker_actors = []
        self._temp_unit = (temperature_unit if temperature_unit in _TEMP_UNIT_KEYS
                           else _preferred_temperature_unit(MainWindow))
        self._clim_offset = 0.0     # the temperature offset the Min/Max fields are shown with, see _temperature_offset()
        self._model_min_cache = (None, None)
        self.marker_table = None  # stays None off-screen (no marker panel)

        self._build_ui()
        self._update_range_controls()
        self._load_mesh()
        # Same generic starting view for every source: full mesh, no clip - the
        # "Find max." button (see _move_slider_to_max()) is one click away for
        # jumping straight to the hotspot along whichever axis, so there's no
        # need to preset/guess that at open time, for Elmer thermal or anything
        # else.
        self._on_axis_changed()  # sets slider range for the default axis, then redraws

    def closeEvent(self, event):
        # A running _ClipWorker must not outlive this window - deleting a
        # running QThread is undefined behavior in Qt. Disconnect first so its
        # result (arriving after this window is gone) doesn't try to touch
        # already-torn-down widgets, then wait for it to actually finish -
        # bounded (a clip does eventually complete) but can briefly delay
        # closing if the window is closed mid-computation on a large mesh;
        # still far better than a crash.
        if self._clip_thread is not None:
            self._clip_thread.succeeded.disconnect(self._on_clip_succeeded)
            self._clip_thread.failed.disconnect(self._on_clip_failed)
            self._clip_thread.wait()
        # Disconnecting succeeded/failed above means _on_clip_succeeded()/
        # _on_clip_failed() won't run to do this themselves.
        self._clear_busy_cursor()
        # VTK render windows need explicit teardown, not just Qt's normal widget
        # cleanup - the PyVista-specific analog of ResultViewerWindow stopping its
        # live-preview timer in closeEvent().
        self.plotter.close()
        super().closeEvent(event)

    # ---------- UI construction ----------

    def _build_ui(self):
        self.setWindowTitle("Field Viewer")
        self.resize(1300, 750)
        main_layout = QVBoxLayout(self)

        controls_layout = QHBoxLayout()

        # Only shown when there's more than one candidate result file (e.g. Palace's
        # main "driven" field dump vs. its separate "driven_boundary" one, per
        # excitation, per AMR iteration - both/all equally valid, neither an
        # inherently better default) - see __init__/_build_file_labels().
        if len(self.file_paths) > 1:
            file_group = QGroupBox("Result File")
            file_layout = QVBoxLayout()
            self.file_combo = QComboBox()
            self.file_combo.addItems([self._file_labels[p] for p in self._visible_paths])
            self.file_combo.currentIndexChanged.connect(self._on_file_changed)
            file_layout.addWidget(self.file_combo)

            # Only shown when AMR actually produced iteration<N> copies to hide -
            # see __init__'s self._final_paths/self._visible_paths.
            hidden_count = len(self.file_paths) - len(self._final_paths)
            if hidden_count > 0:
                self.include_iterations_cb = QCheckBox(f"Include AMR iterations ({hidden_count} more)")
                self.include_iterations_cb.setChecked(False)
                self.include_iterations_cb.toggled.connect(self._on_include_iterations_toggled)
                file_layout.addWidget(self.include_iterations_cb)
            else:
                self.include_iterations_cb = None

            file_layout.addStretch()
            file_group.setLayout(file_layout)
            controls_layout.addWidget(file_group, 1)
        else:
            self.file_combo = None
            self.include_iterations_cb = None

        # Only shown when the currently loaded file actually has >1 cycles
        # (e.g. a multi-frequency Palace fdump .pvd, one <DataSet> per solved
        # frequency) - see _load_full_mesh()'s (cycle_index, num_cycles)
        # return values. Built unconditionally, unlike file_group above,
        # since different Result Files can have different cycle counts -
        # visibility is toggled in _load_mesh() on every load.
        self.cycle_group = QGroupBox("Cycle")
        cycle_layout = QVBoxLayout()
        self.cycle_combo = QComboBox()
        self.cycle_combo.currentIndexChanged.connect(self._on_cycle_changed)
        cycle_layout.addWidget(self.cycle_combo)
        cycle_layout.addStretch()
        self.cycle_group.setLayout(cycle_layout)
        self.cycle_group.setVisible(False)
        controls_layout.addWidget(self.cycle_group, 1)

        # Clip Plane: purely "where/whether to cut" - rendering options that
        # apply regardless of clipping (opacity, mesh overlay) live in their
        # own Display group instead, rather than being bundled in here just
        # because they were added around the same time.
        clip_group = QGroupBox("Clip Plane")
        clip_layout = QVBoxLayout()
        axis_layout = QHBoxLayout()
        self.axis_radio_x = QRadioButton("X")
        self.axis_radio_y = QRadioButton("Y")
        self.axis_radio_z = QRadioButton("Z")
        self.axis_radio_z.setChecked(True)
        self.axis_button_group = QButtonGroup(self)
        for rb in (self.axis_radio_x, self.axis_radio_y, self.axis_radio_z):
            self.axis_button_group.addButton(rb)
            axis_layout.addWidget(rb)
            rb.toggled.connect(self._on_axis_radio_toggled)
        axis_layout.addStretch()
        self.find_max_btn = QPushButton("Find max.")
        self.find_max_btn.setToolTip(
            "Move the clip plane, along the currently selected axis, to the "
            "position of the largest value of the currently selected field."
        )
        # Compact height (matches the row's checkbox/radio height) rather than
        # the taller Qt default push button height - see result_viewer.py's
        # add_external_btn for the same convention.
        self.find_max_btn.setFixedHeight(self.axis_radio_z.sizeHint().height())
        self.find_max_btn.setAutoDefault(False)
        self.find_max_btn.setDefault(False)
        self.find_max_btn.clicked.connect(self._move_slider_to_max)
        axis_layout.addWidget(self.find_max_btn)
        clip_layout.addLayout(axis_layout)

        self.clip_enabled_cb = QCheckBox("Clip enabled")
        self.clip_enabled_cb.setChecked(False)  # start showing the full, unclipped mesh
        self.clip_enabled_cb.toggled.connect(self._on_redraw_needed)
        clip_layout.addWidget(self.clip_enabled_cb)

        self.clip_position_label = QLabel("Position: -")
        clip_layout.addWidget(self.clip_position_label)
        self.clip_slider = QSlider(Qt.Horizontal)
        self.clip_slider.setRange(0, _SLIDER_STEPS)
        self.clip_slider.setValue(_SLIDER_STEPS // 2)
        self.clip_slider.valueChanged.connect(self._on_clip_slider_changed)
        self.clip_slider.sliderReleased.connect(self._schedule_redraw)
        clip_layout.addWidget(self.clip_slider)

        # Z axis, Elmer thermal: right-click the slider for a menu of the layers (the bodies of the mesh, named after
        # their stackup layers), see _layer_menu(). Without named bodies, there is no menu.
        self._layer_ranges = []
        self.clip_slider.setContextMenuPolicy(Qt.CustomContextMenu)
        self.clip_slider.customContextMenuRequested.connect(self._show_layer_menu)

        clip_layout.addStretch()
        clip_group.setLayout(clip_layout)
        controls_layout.addWidget(clip_group, 1)

        # Display: general rendering options, independent of clipping - opacity
        # complements clipping rather than duplicating it (clipping cuts away
        # geometry to reveal a cross-section, translucency instead lets you see
        # a hotspot/feature through the surrounding material without losing the
        # outer shape as context, e.g. a thermal hotspot glowing through the
        # substrate above it). Same slider+label pattern as layout_preview.py's
        # opacity control.
        display_group = QGroupBox("Display")
        display_layout = QVBoxLayout()
        self.opacity_label = QLabel("Opacity: 100%")
        display_layout.addWidget(self.opacity_label)
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(100)
        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        self.opacity_slider.sliderReleased.connect(self._schedule_redraw)
        display_layout.addWidget(self.opacity_slider)

        self.arrow_size_label = QLabel(f"Arrow size: {_VECTOR_ARROW_TARGET_FRACTION_PERCENT_DEFAULT}%")
        self.arrow_size_label.setEnabled(False)
        display_layout.addWidget(self.arrow_size_label)
        self.arrow_size_slider = QSlider(Qt.Horizontal)
        self.arrow_size_slider.setRange(round(_ARROW_SIZE_MIN_PERCENT / _ARROW_SIZE_STEP_PERCENT),
                                         round(_ARROW_SIZE_MAX_PERCENT / _ARROW_SIZE_STEP_PERCENT))
        self.arrow_size_slider.setValue(round(_VECTOR_ARROW_TARGET_FRACTION_PERCENT_DEFAULT / _ARROW_SIZE_STEP_PERCENT))
        self.arrow_size_slider.setEnabled(False)
        self.arrow_size_slider.valueChanged.connect(self._on_arrow_size_changed)
        self.arrow_size_slider.sliderReleased.connect(self._schedule_redraw)
        display_layout.addWidget(self.arrow_size_slider)

        # Each row below pairs a checkbox with a small swatch button (in front
        # of it, per the requested layout) that opens a color picker for the
        # thing that checkbox toggles - mesh edges, vector arrows, and the
        # scalar-bar legend text, respectively. All three swatches share
        # _pick_color()/_style_swatch_button(); only the swatch and the state
        # attribute it edits differ per row.
        def _swatch_row(attr_name, initial_color, checkbox, extra_widget=None):
            swatch = QPushButton()
            swatch.setFixedSize(18, 18)
            swatch.setToolTip("Choose color")
            # Without these, Qt treats this as the dialog's default button and
            # fires it on Enter from any focused widget - same issue/fix as
            # clim_reset_btn above.
            swatch.setAutoDefault(False)
            swatch.setDefault(False)
            self._style_swatch_button(swatch, initial_color)
            swatch.clicked.connect(lambda: self._pick_color(attr_name, swatch))
            row = QHBoxLayout()
            row.addWidget(swatch)
            row.addWidget(checkbox)
            if extra_widget is not None:
                row.addWidget(extra_widget)
            row.addStretch()
            display_layout.addLayout(row)

        # Only meaningful (and enabled) when the selected Field array is itself
        # a vector (e.g. E_real/E_imag/B_real/B_imag/S) rather than a scalar
        # (e.g. E_magnitude/U_e/temperature) - see _update_vector_checkbox_state().
        self.show_vectors_cb = QCheckBox("Show arrows")
        self.show_vectors_cb.setEnabled(False)
        self.show_vectors_cb.toggled.connect(self._on_redraw_needed)
        # Arrow length mode (ARROW_LENGTH_MODES): Fixed, Scaled (length and
        # color on the legend's scale and range) or a log scale over 2/3/4
        # decades below the largest value - see arrow_lengths(). Only usable
        # while arrows are drawn.
        self.arrow_length_combo = QComboBox()
        for key, label in ARROW_LENGTH_MODES:
            self.arrow_length_combo.addItem(label, key)
        self.arrow_length_combo.setEnabled(False)
        self.arrow_length_combo.currentIndexChanged.connect(self._on_redraw_needed)
        self.show_vectors_cb.toggled.connect(lambda _checked: self._update_arrow_length_state())
        _swatch_row("_arrow_color", self._arrow_color, self.show_vectors_cb, self.arrow_length_combo)
        self._update_arrow_length_state()

        self.show_edges_cb = QCheckBox("Overlay mesh")
        self.show_edges_cb.setChecked(False)
        self.show_edges_cb.toggled.connect(self._on_redraw_needed)
        _swatch_row("_edge_color", self._edge_color, self.show_edges_cb)

        self.show_legend_cb = QCheckBox("Show legend")
        self.show_legend_cb.setChecked(True)
        self.show_legend_cb.toggled.connect(self._on_redraw_needed)
        _swatch_row("_legend_text_color", self._legend_text_color, self.show_legend_cb)

        display_layout.addStretch()
        display_group.setLayout(display_layout)
        controls_layout.addWidget(display_group, 1)

        field_group = QGroupBox("Field")
        field_layout = QVBoxLayout()
        self.array_combo = _ArrayCombo(lambda: self.source, temperature_unit_getter=lambda: self._temp_unit)
        self.array_combo.currentTextChanged.connect(self._on_array_changed)
        # user selection only (not programmatic changes): remembered as the preferred field type
        self.array_combo.textActivated.connect(self._remember_field_choice)
        field_layout.addWidget(self.array_combo)
        # temperature (Elmer thermal) only: the unit of the color scale, the color range and the markers
        self.temp_unit_row = QWidget()
        temp_unit_layout = QHBoxLayout(self.temp_unit_row)
        temp_unit_layout.setContentsMargins(0, 0, 0, 0)
        temp_unit_layout.addWidget(QLabel("Unit:"))
        self.temp_unit_combo = QComboBox()
        for text, key in _TEMP_UNITS:
            self.temp_unit_combo.addItem(text, key)
        self.temp_unit_combo.setCurrentIndex(_TEMP_UNIT_KEYS.index(self._temp_unit))
        self.temp_unit_combo.setToolTip(
            "Temperature in degrees Celsius, in kelvin, or as the rise above the lowest temperature of the model "
            "(ΔT, in K): for the color scale, the color range and the markers. The result files are in kelvin.")
        self.temp_unit_combo.currentIndexChanged.connect(self._on_temp_unit_changed)
        temp_unit_layout.addWidget(self.temp_unit_combo, 1)
        field_layout.addWidget(self.temp_unit_row)
        self.log_scale_cb = QCheckBox("Log color scale")
        self.log_scale_cb.toggled.connect(self._on_log_scale_toggled)
        self.log_scale_cb.clicked.connect(self._remember_field_choice)
        field_layout.addWidget(self.log_scale_cb)

        # Color range (Min/Max/Reset) directly below the array/log-scale
        # controls it applies to - vector-arrow controls (a separate concern)
        # follow below, rather than interleaving the two.
        # Min/Max stacked one per row (not side by side) - two QLineEdits
        # sharing one row left each too narrow to read its own value
        # comfortably, given the whole Field group's fixed column width.
        # Linear scale: Min field. Log scale: "Range" dropdown instead, the
        # lower limit is that many dB below Max - see _get_clim(). Only one
        # of the two rows is visible, see _update_range_controls().
        self.clim_min_row = QWidget()
        min_layout = QHBoxLayout(self.clim_min_row)
        min_layout.setContentsMargins(0, 0, 0, 0)
        min_layout.addWidget(QLabel("Min:"))
        self.clim_min_edit = QLineEdit()
        self.clim_min_edit.editingFinished.connect(self._on_redraw_needed)
        min_layout.addWidget(self.clim_min_edit)
        field_layout.addWidget(self.clim_min_row)

        self.log_range_row = QWidget()
        log_range_layout = QHBoxLayout(self.log_range_row)
        log_range_layout.setContentsMargins(0, 0, 0, 0)
        log_range_layout.addWidget(QLabel("Range:"))
        self.log_range_combo = QComboBox()
        for db in _LOG_RANGE_DB_CHOICES:
            self.log_range_combo.addItem(f"-{db} dB", db)
        self.log_range_combo.setCurrentIndex(_LOG_RANGE_DB_CHOICES.index(_LOG_RANGE_DB_DEFAULT))
        self.log_range_combo.setToolTip(
            "Log color scale: show values down to this many dB below Max "
            "(20*log10 for E/B fields, 10*log10 for power-like arrays such as S)")
        self.log_range_combo.currentIndexChanged.connect(self._on_redraw_needed)
        log_range_layout.addWidget(self.log_range_combo)
        field_layout.addWidget(self.log_range_row)

        max_layout = QHBoxLayout()
        max_layout.addWidget(QLabel("Max:"))
        self.clim_max_edit = QLineEdit()
        self.clim_max_edit.editingFinished.connect(self._on_redraw_needed)
        max_layout.addWidget(self.clim_max_edit)
        field_layout.addLayout(max_layout)
        self.clim_reset_btn = QPushButton("Reset range to data")
        # Without this, Qt treats this as the dialog's default button (the only
        # QPushButton in the window) and fires it on Enter from *any* focused
        # widget - including clim_min_edit/clim_max_edit, so confirming a typed
        # value with Enter was immediately undoing it via an unwanted reset.
        self.clim_reset_btn.setAutoDefault(False)
        self.clim_reset_btn.setDefault(False)
        self.clim_reset_btn.clicked.connect(self._on_clim_reset_clicked)
        field_layout.addWidget(self.clim_reset_btn)

        field_layout.addStretch()
        field_group.setLayout(field_layout)
        controls_layout.addWidget(field_group, 1)

        # Standard CAD/ParaView-style axis views - jump the camera to look
        # straight down +/-X/Y/Z, rather than needing to drag-rotate to a
        # specific orientation by hand. Rightmost group in this row, so it
        # reads as the top-right pane of the window.
        view_group = QGroupBox("View")
        view_grid = QGridLayout()
        for col, axis in enumerate(("X", "Y", "Z")):
            for row, sign in enumerate((1, -1)):
                label = f"{'+' if sign > 0 else '-'}{axis}"
                btn = QPushButton(label)
                btn.setToolTip(f"Look along the {axis} axis from the {'positive' if sign > 0 else 'negative'} side")
                btn.setFixedHeight(self.axis_radio_z.sizeHint().height())
                btn.setAutoDefault(False)
                btn.setDefault(False)
                btn.clicked.connect(lambda checked=False, a=axis, s=sign: self._set_view(a, s))
                view_grid.addWidget(btn, row, col)
        view_layout = QVBoxLayout()
        view_layout.addLayout(view_grid)
        # Orthographic (parallel) projection toggle - independent of which
        # axis button was last clicked, since an X/Y/Z button always forces
        # this on anyway (see _set_view()); this checkbox exists so the
        # *current* view (including a freely-rotated one) can be switched
        # between perspective and orthographic on demand, and so the "this
        # view is flat, no faked distance" state is visible at a glance
        # rather than being an invisible side effect of the last axis button
        # pressed.
        self.orthographic_cb = QCheckBox("Parallel projection")
        self.orthographic_cb.setToolTip(
            "Parallel projection: no size distortion by distance from the camera. "
            "Always on for the +/-X/Y/Z views above; check this to also use it for a "
            "freely-rotated view.")
        self.orthographic_cb.toggled.connect(self._on_orthographic_toggled)
        view_layout.addWidget(self.orthographic_cb)
        # "2D plane only" - see _exact_clip_by_axis()'s docstring for why this
        # exists: the default clip keeps the remaining 3D solid, whose own far
        # surfaces (and any hollow conductor interior) can render behind the
        # cut face as if they belonged to it - misleading, since that's
        # whatever geometry happens to sit further along the view direction,
        # not anything the plane itself cuts through. Checking this switches
        # to a true flat cross-section (mesh.slice()) instead, with a real gap
        # wherever the plane crosses empty/hollow space rather than a
        # look-through to the background. Only has an effect while Clip
        # enabled is also checked - see _redraw()'s early return otherwise.
        self.slice_only_cb = QCheckBox("2D plane only")
        self.slice_only_cb.setToolTip(
            "Show only the flat cross-section where the clip plane cuts the mesh, "
            "instead of the remaining 3D solid - avoids seeing through a hollow "
            "conductor's interior to whatever geometry is behind it. Requires "
            "Clip enabled.")
        self.slice_only_cb.toggled.connect(self._on_redraw_needed)
        view_layout.addWidget(self.slice_only_cb)
        self.probe_cb = QCheckBox("Probe")
        self.probe_cb.setToolTip(
            "Click the model to place a value marker (dragging still rotates). "
            "Right-click for jump to maximum and marker options. Key: P")
        view_layout.addWidget(self.probe_cb)
        view_layout.addStretch()
        view_group.setLayout(view_layout)
        controls_layout.addWidget(view_group, 1)

        main_layout.addLayout(controls_layout)

        # Full-width banner below the control groups (not squeezed into one of
        # their columns) - load errors/clip failures/etc. aren't tied to any one
        # group, and a fixed-width column mostly sitting empty wasted space.
        self.warning_label = QLabel("")
        self.warning_label.setWordWrap(True)
        self.warning_label.setStyleSheet("color: #b00000;")
        main_layout.addWidget(self.warning_label)

        if self._off_screen:
            # QtInteractor's off_screen mode still needs a real OpenGL context,
            # which Qt only creates via a widget's paint/show machinery - never
            # firing for a widget that's added to a layout but never actually
            # shown (confirmed empirically: the render window gets its
            # requested size but stays solid black, nothing ever drawn into
            # it). A plain pv.Plotter(off_screen=True) has no such dependency
            # on Qt's window system at all - real off-screen VTK rendering,
            # confirmed working - so use that instead for CLI/headless use
            # (--screenshot). It exposes the same add_mesh()/remove_actor()/
            # render()/reset_camera()/camera_position/view_isometric()/
            # screenshot()/close() API the rest of this class already calls
            # generically on self.plotter, so no other method needs to
            # branch on which one it is - it's just never added to
            # main_layout since it isn't a QWidget.
            self.plotter = pv.Plotter(off_screen=True, window_size=_SCREENSHOT_WINDOW_SIZE)
        else:
            self.plotter = QtInteractor(self)
            # Marker list beside the 3D view, hidden until the first marker.
            self.plot_splitter = QSplitter(Qt.Horizontal)
            self.plot_splitter.addWidget(self.plotter)
            self.plot_splitter.addWidget(self._build_marker_panel())
            self.plot_splitter.setStretchFactor(0, 1)
            self.plot_splitter.setStretchFactor(1, 0)
            main_layout.addWidget(self.plot_splitter, 1)
            # Right *drag* zooms (VTK); a right *click* opens the context menu
            # - detected in eventFilter(). Qt's own context-menu event can't
            # tell the two apart (on Windows it fires on every right release,
            # so a zoom drag used to end with the menu popping up).
            self.plotter.setContextMenuPolicy(Qt.PreventContextMenu)
            self.plotter.installEventFilter(self)

        # Ctrl+C copies the 3D view itself (not the control panels) to the
        # clipboard as an image - window-scoped (default QShortcut context) so
        # it fires regardless of which child widget currently has focus, same
        # convention as layout_preview.py/result_viewer.py/stackupEditor.py.
        QShortcut(QKeySequence.Copy, self).activated.connect(self._copy_view)

    def _copy_view(self):
        QApplication.clipboard().setPixmap(self.plotter.grab())

    def _cmap(self):
        """The colormap to draw with: the user's color scheme, else the default of the field shown."""
        return self._color_scheme or self._current_cmap

    def _set_color_scheme(self, scheme):
        """scheme: a key of COLOR_SCHEMES, or None for the default of the field shown."""
        self._color_scheme = scheme
        self._redraw()

    def _add_color_scheme_menu(self, menu):
        """Submenu Color Scheme of the 3D view's right-click menu, the current one ticked."""
        submenu = menu.addMenu("Color Scheme")
        for scheme, label in [(None, "Default")] + list(COLOR_SCHEMES.items()):
            action = submenu.addAction(label)
            action.setCheckable(True)
            action.setChecked(scheme == self._color_scheme)
            action.triggered.connect(lambda _checked=False, s=scheme: self._set_color_scheme(s))
        return submenu

    def _show_plotter_context_menu(self, pos):
        """Right-click menu of the 3D view: marker actions (where they apply)
        plus a discoverable equivalent of the Ctrl+C shortcut."""
        menu = QMenu(self)
        hit = self._pick_at(pos)
        has_field = self._current_array_in(self._full_mesh)
        if hit is not None and has_field:
            menu.addAction("Add Marker Here", lambda p=hit[0]: self._add_marker(p))
        if has_field:
            act = menu.addAction("Jump to Maximum in Cut Plane", self._jump_to_cut_plane_max)
            act.setEnabled(self.clip_enabled_cb.isChecked())
            if not self.clip_enabled_cb.isChecked():
                act.setToolTip("Enable the clip plane first")
        if hit is not None and has_field:
            body = self._body_id(hit[1], hit[2])
            text = (f"Jump to Maximum on Surface of Body {body}" if body is not None
                    else "Jump to Maximum on Visible Surface")
            menu.addAction(text, lambda h=hit: self._jump_to_surface_max(h[1], h[2]))
        near = self._marker_near(pos)
        if near is not None or self._markers:
            menu.addSeparator()
        if near is not None:
            menu.addAction(f"Remove Marker {near['id']}",
                           lambda m=near: self._remove_markers([m["id"]]))
        if self._markers:
            menu.addAction("Clear Markers", self._clear_markers)
        menu.addSeparator()
        if has_field:
            self._add_color_scheme_menu(menu)
        menu.addAction("Copy to Clipboard", self._copy_view)
        menu.setToolTipsVisible(True)
        menu.exec(self.plotter.mapToGlobal(pos))

    # ---------- Value markers (Probe) ----------

    def _build_marker_panel(self):
        """Marker list beside the plot; hidden while there are no markers."""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(4, 0, 0, 0)
        header = QHBoxLayout()
        header.addWidget(QLabel("Markers"))
        header.addStretch()
        layout.addLayout(header)
        self.marker_table = QTableWidget(0, 5)
        self.marker_table.verticalHeader().setVisible(False)
        self.marker_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.marker_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.marker_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        layout.addWidget(self.marker_table, 1)
        buttons = QHBoxLayout()
        remove_btn = QPushButton("Remove")
        remove_btn.setToolTip("Remove the selected markers")
        remove_btn.clicked.connect(self._remove_selected_markers)
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear_markers)
        copy_btn = QPushButton("Copy")
        copy_btn.setToolTip("Copy the marker list (tab-separated, for spreadsheets)")
        copy_btn.clicked.connect(self._copy_markers)
        for b in (remove_btn, clear_btn, copy_btn):
            # not the dialog's default button - see clim_reset_btn for why
            b.setAutoDefault(False)
            b.setDefault(False)
            buttons.addWidget(b)
        layout.addLayout(buttons)
        panel.setVisible(False)
        self.marker_panel = panel
        return panel

    def _current_array_in(self, mesh):
        """True if mesh has the currently selected Field array as point data."""
        name = self.array_combo.currentText()
        return mesh is not None and bool(name) and name in mesh.point_data

    def _widget_to_display(self, widget_pos):
        """VTK display coordinates of a plot-widget position - the same mapping
        pyvistaqt uses for its own mouse events (device pixels, y up)."""
        scale = self.plotter.devicePixelRatioF()
        return (widget_pos.x() * scale, (self.plotter.height() - widget_pos.y() - 1) * scale)

    def _pick_at(self, widget_pos):
        """(world position, cell id, picked dataset) of the shown model under a
        plot-widget position, or None. Works from any angle, on clipped solids,
        cut faces and the 2D plane alike, since it picks what is rendered."""
        if self._off_screen or self._mesh_actor is None:
            return None
        picker = vtkCellPicker()
        picker.SetTolerance(0.0005)
        picker.PickFromListOn()
        picker.AddPickList(self._mesh_actor)
        if not picker.Pick(*self._widget_to_display(widget_pos), 0, self.plotter.renderer):
            return None
        cell = picker.GetCellId()
        dataset = picker.GetDataSet()
        if cell < 0 or dataset is None:
            return None
        return np.array(picker.GetPickPosition(), dtype=float), cell, pv.wrap(dataset)

    def _world_to_widget(self, pos):
        ren = self.plotter.renderer
        ren.SetWorldPoint(float(pos[0]), float(pos[1]), float(pos[2]), 1.0)
        ren.WorldToDisplay()
        x, y, _ = ren.GetDisplayPoint()
        scale = self.plotter.devicePixelRatioF()
        return QPoint(round(x / scale), round(self.plotter.height() - 1 - y / scale))

    def _marker_near(self, widget_pos):
        """Marker drawn within _MARKER_HIT_PX of a plot-widget position, or None."""
        if self._off_screen:
            return None
        best, best_dist = None, _MARKER_HIT_PX
        for m in self._markers:
            dist = (self._world_to_widget(m["pos"]) - widget_pos).manhattanLength()
            if dist <= best_dist:
                best, best_dist = m, dist
        return best

    def _values_at(self, points):
        """Selected field (magnitude) interpolated from the full mesh at native
        points; a point the probe misses (outside, or on a face within rounding)
        takes the nearest node's value. NaN without a field."""
        points = np.asarray(points, dtype=float).reshape(-1, 3)
        mesh = self._full_mesh
        if not self._current_array_in(mesh) or len(points) == 0:
            return np.full(len(points), np.nan)
        name = self.array_combo.currentText()
        sampled = pv.PolyData(points).sample(mesh, tolerance=1e-5 * mesh.length)
        values = np.asarray(_array_magnitudes(sampled.point_data[name]), dtype=float)
        valid = np.asarray(sampled.point_data["vtkValidPointMask"]).astype(bool)
        if not valid.all():
            node_values = _array_magnitudes(mesh.point_data[name])
            for i in np.flatnonzero(~valid):
                values[i] = float(node_values[mesh.find_closest_point(points[i])])
        return values

    def _is_temperature(self):
        """Elmer thermal's temperature array - written in kelvin (SI), the only
        array with a K/°C/ΔT choice. Not "temperature flux" / "temperature grad"
        (gds2palace heat_flux_output) or "temperature loads": see temperature_key()."""
        return self.source == _ELMER_THERMAL and is_temperature_array(self.array_combo.currentText())

    def _on_temp_unit_changed(self, _index=None):
        self._temp_unit = self.temp_unit_combo.currentData() or "C"
        # the Min/Max fields keep the same temperatures, shown in the new unit
        offset = self._temperature_offset()
        for edit in (self.clim_min_edit, self.clim_max_edit):
            try:
                value = float(edit.text())
            except ValueError:
                continue
            edit.setText(f"{value + self._clim_offset - offset:.6g}")
        self._clim_offset = offset
        self.array_combo.refresh_labels()
        self._markers_changed()
        self._schedule_redraw()

    def _temperature_offset(self):
        """What is subtracted from the selected array to show it: 273.15 for a temperature in °C, the lowest
        temperature of the model for ΔT, else 0 (kelvin, and every other array)."""
        if not self._is_temperature():
            return 0.0
        if self._temp_unit == "C":
            return 273.15
        if self._temp_unit == "dT":
            return self._model_min() or 0.0
        return 0.0

    def _color_title(self, array_name):
        """Title of the color scale: the array with its unit, a temperature in the chosen unit, as in the
        Field list."""
        return _with_unit(array_name, self.source, self._temp_unit)

    def _model_min(self):
        """Lowest value of the selected field in the whole model (this file / cycle)."""
        name = self.array_combo.currentText()
        key = (self._mesh_generation, name)
        if self._model_min_cache[0] != key:
            value = None
            if self._current_array_in(self._full_mesh):
                mags = _array_magnitudes(self._full_mesh.point_data[name])
                value = float(np.min(mags)) if mags.size else None
            self._model_min_cache = (key, value)
        return self._model_min_cache[1]

    def _marker_unit(self):
        """Unit of the marker readout: K / °C / K (ΔT) for temperature, W/m² and K/m for Elmer thermal's heat
        flux and temperature gradient; the field dumps carry no unit metadata for anything else, so none is shown."""
        if self._is_temperature():
            return "°C" if self._temp_unit == "C" else "K"
        return _array_unit(self.array_combo.currentText(), self.source)

    def _display_value(self, value):
        """Marker value in the chosen readout (temperature: K, °C or ΔT), or None."""
        if value is None or not np.isfinite(value):
            return None
        if self._is_temperature():
            if self._temp_unit == "C":
                return value - 273.15
            if self._temp_unit == "dT":
                low = self._model_min()
                return value - low if low is not None else None
        return value

    def _format_number(self, value):
        shown = self._display_value(value)
        if shown is None:
            return "-"
        return f"{shown:.2f}" if self._is_temperature() else f"{shown:.4g}"

    def _format_marker_value(self, value):
        text = self._format_number(value)
        if text == "-":
            return text
        unit = self._marker_unit()
        prefix = "ΔT " if self._is_temperature() and self._temp_unit == "dT" else ""
        return f"{prefix}{text}{' ' + unit if unit else ''}"

    def _value_header(self):
        unit = self._marker_unit()
        name = "ΔT" if self._is_temperature() and self._temp_unit == "dT" else "Value"
        return f"{name} [{unit}]" if unit else name

    def _add_marker_at_widget_pos(self, widget_pos):
        hit = self._pick_at(widget_pos)
        if hit is not None:
            self._add_marker(hit[0])

    def _add_marker(self, pos):
        """Add a numbered marker at a native position; returns it."""
        pos = np.asarray(pos, dtype=float)
        marker = {"id": self._next_marker_id, "pos": pos,
                  "value": float(self._values_at([pos])[0])}
        self._next_marker_id += 1
        self._markers.append(marker)
        self._markers_changed()
        return marker

    def _remove_markers(self, ids):
        ids = set(ids)
        self._markers = [m for m in self._markers if m["id"] not in ids]
        self._markers_changed()

    def _remove_selected_markers(self):
        rows = {i.row() for i in self.marker_table.selectedIndexes()}
        self._remove_markers([self._markers[r]["id"] for r in rows if r < len(self._markers)])

    def _clear_markers(self):
        self._markers = []
        self._next_marker_id = 1
        self._markers_changed()

    def _refresh_marker_values(self):
        """Re-read every marker from the current field / file / cycle; markers
        outside the new model are dropped."""
        if not self._markers:
            return
        if self._full_mesh is None:
            self._markers = []
        else:
            b = np.asarray(self._full_mesh.bounds, dtype=float)
            pad = 1e-6 * self._full_mesh.length
            self._markers = [m for m in self._markers
                             if np.all(m["pos"] >= b[0::2] - pad) and np.all(m["pos"] <= b[1::2] + pad)]
            values = self._values_at([m["pos"] for m in self._markers])
            for m, v in zip(self._markers, values):
                m["value"] = float(v)
        self._markers_changed()

    def _marker_label(self, marker):
        return f"{marker['id']}: {self._format_marker_value(marker['value'])}"

    def _markers_changed(self):
        self._update_marker_actors()
        self._update_marker_table()

    def _update_marker_actors(self):
        """One label actor per marker (a shared one would hide overlapping labels),
        then the dots as a 2D overlay at world positions, so a marker stays
        visible inside the model and on its faces."""
        for actor in self._marker_actors:
            self.plotter.remove_actor(actor, render=False)
        self._marker_actors = []
        for m in self._markers:
            # Leading blanks keep the text clear of the dot at the label's corner.
            text = "    " + self._marker_label(m)
            kwargs = dict(font_size=14, bold=True, text_color="black", shape_color="white",
                          shape_opacity=0.8, show_points=False, always_visible=True,
                          pickable=False, reset_camera=False, render=False)
            try:
                actor = self.plotter.add_point_labels(
                    np.array([m["pos"]]), [text],
                    justification_horizontal="left", justification_vertical="bottom", **kwargs)
            except TypeError:  # pyvista < 0.44: no justification keywords
                actor = self.plotter.add_point_labels(np.array([m["pos"]]), [text], **kwargs)
            self._marker_actors.append(actor)
        if self._markers:
            dots = pv.PolyData(np.array([m["pos"] for m in self._markers], dtype=float))
            for size, color in _MARKER_DOT_STYLE:
                world = vtkCoordinate()
                world.SetCoordinateSystemToWorld()
                mapper = vtkPolyDataMapper2D()
                mapper.SetInputData(dots)
                mapper.SetTransformCoordinate(world)
                actor = vtkActor2D()
                actor.SetMapper(mapper)
                actor.GetProperty().SetPointSize(size)
                actor.GetProperty().SetColor(*color)
                self.plotter.add_actor(actor, reset_camera=False, pickable=False, render=False)
                self._marker_actors.append(actor)
        self.plotter.render()

    def _update_marker_table(self):
        if self.marker_table is None:
            return
        table = self.marker_table
        table.setHorizontalHeaderLabels(["#", self._value_header(), "x [µm]", "y [µm]", "z [µm]"])
        table.setRowCount(len(self._markers))
        scale_um = _POSITION_SCALE_TO_UM.get(self.source, 1.0)
        for row, m in enumerate(self._markers):
            um = m["pos"] * scale_um
            cells = [str(m["id"]), self._format_number(m["value"]),
                     f"{um[0]:.3f}", f"{um[1]:.3f}", f"{um[2]:.3f}"]
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                table.setItem(row, col, item)
        # Wide enough for every column, so the list never needs a horizontal scrollbar.
        table.resizeColumnsToContents()
        needed = (table.horizontalHeader().length() + 2 * table.frameWidth()
                  + table.verticalScrollBar().sizeHint().width() + 8)
        self.marker_panel.setMinimumWidth(needed)
        opening = bool(self._markers) and self.marker_panel.isHidden()
        self.marker_panel.setVisible(bool(self._markers))
        if opening:
            total = sum(self.plot_splitter.sizes())
            self.plot_splitter.setSizes([max(1, total - needed), needed])

    def _copy_markers(self):
        lines = [f"#\t{self._value_header()}\tx [um]\ty [um]\tz [um]"]
        scale_um = _POSITION_SCALE_TO_UM.get(self.source, 1.0)
        for m in self._markers:
            um = m["pos"] * scale_um
            shown = self._display_value(m["value"])
            value = f"{shown:.6g}" if shown is not None else ""
            lines.append(f"{m['id']}\t{value}\t{um[0]:.6g}\t{um[1]:.6g}\t{um[2]:.6g}")
        QApplication.clipboard().setText("\n".join(lines))

    def _max_point(self, mesh):
        """(position, value) of the selected field's largest point value on mesh."""
        if not self._current_array_in(mesh) or mesh.n_points == 0:
            return None
        mags = _array_magnitudes(mesh.point_data[self.array_combo.currentText()])
        i = int(np.argmax(mags))
        return np.array(mesh.points[i], dtype=float), float(mags[i])

    def _cut_plane_mesh(self):
        """2D section at the clip plane (the cut face of the clipped solid)."""
        if self._full_mesh is None or not self.clip_enabled_cb.isChecked():
            return None
        key = self._current_clip_key()
        if self.slice_only_cb.isChecked() and key == self._clipped_mesh_cache_key:
            return self._clipped_mesh_cache
        return _exact_clip_by_axis(self._full_mesh, self._current_axis,
                                   self._slider_value_to_position(), 1, slice_only=True)

    def _jump_to_cut_plane_max(self):
        self.setCursor(Qt.WaitCursor)
        try:
            found = self._max_point(self._cut_plane_mesh())
        finally:
            self.unsetCursor()
        if found is None:
            self.warning_label.setText("The clip plane does not cut the model.")
            return None
        return self._add_marker(found[0])

    @staticmethod
    def _geometry_ids(mesh):
        """Elmer's per-cell body id array, or None (Palace has none)."""
        for key in mesh.cell_data.keys():
            if key.lower() == "geometryids":
                return np.asarray(mesh.cell_data[key])
        return None

    def _body_id(self, cell, mesh):
        ids = self._geometry_ids(mesh)
        return int(ids[cell]) if ids is not None and 0 <= cell < len(ids) else None

    def _jump_to_surface_max(self, cell, mesh):
        """Marker on the largest value of the clicked body's outer surface, as
        shown (with the clip plane on, its cut face counts too); the whole
        shown surface when the file has no body ids."""
        ids = self._geometry_ids(mesh)
        part = mesh
        if ids is not None and 0 <= cell < len(ids):
            part = mesh.extract_cells(np.flatnonzero(ids == ids[cell]))
        found = self._max_point(_outer_surface(part))
        if found is None:
            return None
        return self._add_marker(found[0])

    # ---------- Mouse clicks and keys on the 3D view ----------

    def eventFilter(self, obj, event):
        """Tells clicks from drags on the 3D view (left click: probe marker;
        right click: context menu - VTK still gets every event to orbit /
        zoom), and handles the viewer keys (see _handle_key()) instead of
        VTK's own letter keys."""
        if obj is not getattr(self, "plotter", None):
            return super().eventFilter(obj, event)
        etype = event.type()
        if etype in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            mods = event.modifiers() & ~Qt.KeypadModifier
            pos = event.position().toPoint()
            if event.button() == Qt.RightButton:
                self._right_press_pos = pos
            # Shift/Ctrl+left are VTK pan/roll, never a probe click.
            self._left_press_pos = (pos if event.button() == Qt.LeftButton
                                    and mods == Qt.NoModifier else None)
            return False
        if etype == QEvent.MouseButtonRelease:
            pos = event.position().toPoint()
            if event.button() == Qt.LeftButton:
                start, self._left_press_pos = self._left_press_pos, None
                if (start is not None and self.probe_cb.isChecked()
                        and (pos - start).manhattanLength() < _CLICK_SLOP_PX):
                    QTimer.singleShot(0, lambda p=pos: self._add_marker_at_widget_pos(p))
            elif event.button() == Qt.RightButton:
                start, self._right_press_pos = self._right_press_pos, None
                if start is not None and (pos - start).manhattanLength() < _CLICK_SLOP_PX:
                    QTimer.singleShot(0, lambda p=pos: self._show_plotter_context_menu(p))
            return False  # VTK still ends its orbit / zoom
        if etype == QEvent.KeyPress:
            self._handle_key(event)
            return True  # never reach VTK's own key bindings
        if etype == QEvent.KeyRelease:
            return True
        return False

    def _pan_camera(self, fx, fy):
        """Move the view by a fraction of its half height (right / up positive)."""
        cam = self.plotter.camera
        pos = np.array(cam.position, dtype=float)
        focal = np.array(cam.focal_point, dtype=float)
        direction = focal - pos
        dist = float(np.linalg.norm(direction))
        if dist <= 0.0:
            return
        direction /= dist
        up = np.array(cam.up, dtype=float)
        right = np.cross(direction, up)
        if np.linalg.norm(right) == 0.0:
            return
        right /= np.linalg.norm(right)
        up = np.cross(right, direction)
        half = cam.parallel_scale if cam.parallel_projection \
            else dist * np.tan(np.radians(cam.view_angle) / 2.0)
        shift = (right * fx + up * fy) * half
        cam.position = tuple(pos + shift)
        cam.focal_point = tuple(focal + shift)
        self.plotter.render()

    def _step_clip(self, steps):
        """PgUp/PgDn: move the clip plane by 2% of the extent, enabling it."""
        self.clip_slider.setValue(self.clip_slider.value() + steps * (_SLIDER_STEPS // 50))
        if not self.clip_enabled_cb.isChecked():
            self.clip_enabled_cb.setChecked(True)

    def _reset_view_camera(self):
        self.plotter.reset_camera()
        self.plotter.render()

    def _handle_key(self, event):
        """Viewer keys (see module docstring); True if the key did something."""
        key = event.key()
        mods = event.modifiers() & ~Qt.KeypadModifier
        shift = mods == Qt.ShiftModifier
        if mods not in (Qt.NoModifier, Qt.ShiftModifier):
            return False
        axis = {Qt.Key_X: "X", Qt.Key_Y: "Y", Qt.Key_Z: "Z"}.get(key)
        if axis:
            self._set_view(axis, -1 if shift else 1)
            return True
        if shift and key not in (Qt.Key_Plus,):
            return False
        cam = self.plotter.camera
        actions = {
            Qt.Key_R: self._reset_view_camera,
            Qt.Key_F: self._reset_view_camera,
            Qt.Key_Home: self._reset_view_camera,
            Qt.Key_I: lambda: (self.plotter.view_isometric(), self.plotter.render()),
            Qt.Key_Plus: lambda: (cam.Zoom(1.15), self.plotter.render()),
            Qt.Key_Equal: lambda: (cam.Zoom(1.15), self.plotter.render()),
            Qt.Key_Minus: lambda: (cam.Zoom(1.0 / 1.15), self.plotter.render()),
            Qt.Key_Left: lambda: self._pan_camera(-0.2, 0.0),
            Qt.Key_Right: lambda: self._pan_camera(0.2, 0.0),
            Qt.Key_Up: lambda: self._pan_camera(0.0, 0.2),
            Qt.Key_Down: lambda: self._pan_camera(0.0, -0.2),
            Qt.Key_O: self.orthographic_cb.toggle,
            Qt.Key_M: self._move_slider_to_max,
            Qt.Key_P: self.probe_cb.toggle,
            Qt.Key_A: lambda: self.show_vectors_cb.isEnabled() and self.show_vectors_cb.toggle(),
            Qt.Key_PageUp: lambda: self._step_clip(1),
            Qt.Key_PageDown: lambda: self._step_clip(-1),
        }
        action = actions.get(key)
        if action is None:
            return False
        action()
        return True

    # ---------- Result file picker ----------

    @staticmethod
    def _build_file_labels(paths, source=None):
        """{path: display_label} for every candidate result file, unique and as
        short as possible. Palace's own field-dump folder nesting (driven vs.
        driven_boundary, per excitation, and - with AMR - per iteration on top
        of either) can go more than one directory deep, so labeling from just
        the immediate parent folder can collapse unrelated files into
        identical-looking entries (e.g. several iterations' own
        "excitation_1/excitation_1.pvd"). Building each label from the path
        relative to the common ancestor of all candidates instead keeps
        whatever higher-level folder (e.g. "iteration3") is needed to tell
        them apart.

        A trailing "<dir>/<dir-name>.<ext>" is then collapsed to just
        "<dir-name>.<ext>", since Palace's own dump files are consistently
        named after their containing folder - this actually shortens the
        common single-level case ("driven/driven.pvd" -> "driven.pvd") while
        losing no information.

        When the candidates mix Palace's volume ("driven"-style) and
        boundary/surface ("driven_boundary"-style) dumps, each label also gets
        a short emoji prefix (matching this codebase's existing emoji-as-icon
        convention, e.g. the "View fields (...)..." button) - skipped when
        every candidate is the same type, since there's then nothing to flag.

        For Elmer-as-EM-solver (source "elmer_em"), each per-step file
        (fields_t000N.vtu/.pvtu - one file per solved frequency, unlike
        Palace's single multi-cycle .pvd) also gets its frequency appended,
        looked up from the run's frequencies.dat - see _read_elmer_frequencies().
        Left unlabeled if that file or the step's row is missing.
        """
        labels = FieldViewerWindow._build_path_labels(paths)
        if source == _ELMER_EM:
            for path in paths:
                match = _ELMER_STEP_RE.search(os.path.basename(path))
                frequency = _read_elmer_frequencies(path).get(int(match.group(1))) if match else None
                if frequency is not None:
                    labels[path] = f"{labels[path]} - {_format_ghz(frequency)}"
        return labels

    @staticmethod
    def _build_path_labels(paths):
        """Path-only part of _build_file_labels() - see there."""
        if len(paths) == 1:
            return {paths[0]: os.path.basename(paths[0])}

        root = os.path.commonpath(paths)
        labels = {}
        for path in paths:
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if "/" in rel:
                dir_part, filename = rel.rsplit("/", 1)
                stem = os.path.splitext(filename)[0]
                last_dir = dir_part.rsplit("/", 1)[-1]
                if last_dir == stem:
                    parent = dir_part.rsplit("/", 1)[0] if "/" in dir_part else ""
                    rel = f"{parent}/{filename}" if parent else filename
            labels[path] = rel

        is_boundary = {path: "boundary" in path.lower() for path in paths}
        if len(set(is_boundary.values())) > 1:
            for path in paths:
                icon = "\U0001F532" if is_boundary[path] else "\U0001F9CA"
                labels[path] = f"{icon} {labels[path]}"

        return labels

    def _on_file_changed(self, index):
        if index < 0 or index >= len(self._visible_paths):
            return
        self._switch_to_file(self._visible_paths[index])

    def _switch_to_file(self, path):
        """Load `path` as the current result file, if it isn't already - shared by
        _on_file_changed() (combo selection) and _on_include_iterations_toggled()
        (which may need to fall back to a different file once AMR iterations are
        hidden again)."""
        if path == self.file_path:
            return
        old_bounds = np.array(self._full_mesh.bounds) if self._full_mesh is not None else None
        self.file_path = path
        self._load_error = None
        self.warning_label.setText("")
        # Default to the NEW file's own first cycle - a cycle index picked on
        # the old file has no guaranteed correspondence here (different files
        # can have different cycle counts), see __init__'s self._cycle_index.
        self._cycle_index = None
        self._cycles_without_data = set()
        self._cycle_labels = None
        # keep the field type if the new file has the same array, see _load_mesh()
        self._load_mesh(preserve_selection=True, keep_range=False)
        self._refresh_marker_values()
        # Same geometry (e.g. another AMR iteration or frequency file of the
        # same model): keep the camera (view direction, pan, zoom) and the clip
        # position. Different bounds (e.g. Palace's "driven" vs.
        # "driven_boundary" of a different domain): re-fit the camera and
        # re-center the clip slider for the new mesh.
        new_bounds = np.array(self._full_mesh.bounds) if self._full_mesh is not None else None
        same_geometry = (
            old_bounds is not None and new_bounds is not None
            and np.allclose(old_bounds, new_bounds,
                            atol=_SAME_BOUNDS_TOLERANCE * max(self._full_mesh.length, 1e-30))
        )
        if same_geometry:
            self._schedule_redraw()
        else:
            self._camera_needs_reset = True
            self._on_axis_changed()  # resets the clip slider for the new mesh's bounds, redraws

    def _on_cycle_changed(self, index):
        """Switch which solved cycle (e.g. frequency, for a multi-frequency
        Palace fdump run) of the SAME result file is displayed. Deliberately
        does not reset the camera or the clip-plane slider position, unlike
        _switch_to_file(): mesh geometry is identical across cycles of one
        file - only the field values differ - so there is nothing to re-fit
        or re-range."""
        if index < 0 or index == self._cycle_index:
            return
        self._cycle_index = index
        self._load_mesh(preserve_selection=True, keep_range=True)
        self._refresh_marker_values()
        self._schedule_redraw()

    def _on_include_iterations_toggled(self, checked):
        """Swap the Result File combo between the default final-pass-only list and
        the full list including AMR's per-iteration copies - see __init__'s
        self._final_paths/self._visible_paths and is_amr_iteration_path()."""
        self._visible_paths = self.file_paths if checked else self._final_paths
        target_path = self.file_path if self.file_path in self._visible_paths else self._visible_paths[0]
        self.file_combo.blockSignals(True)
        self.file_combo.clear()
        self.file_combo.addItems([self._file_labels[p] for p in self._visible_paths])
        self.file_combo.setCurrentIndex(self._visible_paths.index(target_path))
        self.file_combo.blockSignals(False)
        self._switch_to_file(target_path)

    # ---------- Mesh loading ----------

    def _load_mesh(self, preserve_selection=False, keep_range=True):
        """Load self._full_mesh from self.file_path/self._cycle_index.

        preserve_selection=True (passed by _on_cycle_changed() and
        _switch_to_file()) keeps the current array/color-by selection and log
        scale setting if the newly loaded data has an array of the same name,
        instead of recomputing a default. The initial load leaves this False.

        keep_range=True (cycle switch) keeps a linear scale's manually entered
        Min/Max; keep_range=False (file switch) resets them to the new data.
        A log scale's Max is always reset to the new data's maximum, since its
        dB range is defined relative to the maximum.
        """
        self.setWindowTitle(f"Field Viewer - {self._file_labels[self.file_path]}")
        # Bump the generation before anything else below - see __init__'s
        # self._mesh_generation. A cached/in-flight clip result belongs to the
        # mesh it was computed from: a new/different file needs a fresh clip
        # regardless of whether the axis/position/sign happen to match the old
        # cache key, and the old generation's clip-worker copy is now stale
        # too (an old worker still running against it, if any, keeps its own
        # reference via its constructor argument, so dropping ours here is
        # safe, not a use-after-free).
        self._mesh_generation += 1
        self._clipped_mesh_cache = None
        self._clipped_mesh_cache_key = None
        self._full_mesh_for_clip = None
        self._pending_clip_request = None
        previous_array = self.array_combo.currentText() if preserve_selection else None
        try:
            self._full_mesh, self._cycle_index, self._num_cycles = _load_full_mesh(
                self.file_path, cycle_index=self._cycle_index)
        except Exception as exc:
            self._load_error = str(exc)
            self.warning_label.setText(f"Failed to load {self.file_path}:\n{exc}")
            self._full_mesh = None
            return
        self.warning_label.setText("")

        _attach_complex_e_magnitude(self._full_mesh, self.source)
        self._refresh_layers()

        available = list(self._full_mesh.point_data.keys())
        # A cycle with no point-data at all is a legitimate, non-error case -
        # e.g. Palace appends an AMR error-indicator/rank dump as an extra
        # cycle alongside the real per-frequency solves, carrying only
        # cell-data (Indicator/Rank/attribute), not a point-data field to
        # color by. Label it "geometry" in the combo (once encountered - see
        # __init__'s self._cycles_without_data) instead of a plain "Cycle N",
        # and just render the bare mesh with nothing selected to color by,
        # rather than warning about it as if something went wrong.
        if not available:
            self._cycles_without_data.add(self._cycle_index)

        # Frequency/"geometry" labels read from the .pvd and its pieces' headers
        # (see _describe_pvd_cycles()) - once per file, only when there's a
        # picker to show them in. Discarded if they don't line up with the
        # reader's own cycle count, falling back to plain "Cycle N".
        if self._cycle_labels is None and self._num_cycles > 1:
            labels = _describe_pvd_cycles(self.file_path, self.source)
            self._cycle_labels = labels if labels and len(labels) == self._num_cycles else []

        def cycle_label(i):
            if i in self._cycles_without_data:
                return f"geometry (cycle {i + 1})"
            if self._cycle_labels:
                return self._cycle_labels[i]
            return f"Cycle {i + 1}"

        self.cycle_combo.blockSignals(True)
        self.cycle_combo.clear()
        self.cycle_combo.addItems([cycle_label(i) for i in range(self._num_cycles)])
        self.cycle_combo.setCurrentIndex(self._cycle_index)
        self.cycle_combo.blockSignals(False)
        self.cycle_group.setVisible(self._num_cycles > 1)

        self.array_combo.blockSignals(True)
        self.array_combo.clear()
        self.array_combo.addItems(available)
        self.array_combo.blockSignals(False)

        # The user's own field choice first, then whatever is shown now (e.g. a
        # default the user kept), then the default for this data.
        if preserve_selection and self._preferred_array in available:
            target_array = self._preferred_array
        elif preserve_selection and previous_array in available:
            target_array = previous_array
        else:
            target_array = None
        if target_array is not None:
            # Keep the user's current settings across a switch - not just which
            # array is selected, but also its Min/Max color range on a cycle
            # switch: don't let _on_array_changed's _reset_clim_range() (fired
            # by setCurrentText() below re-selecting the same array name in
            # the freshly repopulated combo) clobber a manually-entered range
            # with this cycle's own data range.
            self.array_combo.blockSignals(True)
            self.array_combo.setCurrentText(target_array)
            self.array_combo.blockSignals(False)
            if target_array == self._preferred_array and target_array != previous_array:
                # back to the user's choice after a fallback: its own scale settings
                self._current_cmap = self._preferred_cmap
                self.log_scale_cb.blockSignals(True)
                self.log_scale_cb.setChecked(self._preferred_log)
                self.log_scale_cb.blockSignals(False)
                self._update_range_controls()
            if not keep_range or target_array != previous_array:
                self._reset_clim_range()
            elif self.log_scale_cb.isChecked():
                self._reset_clim_max()
            self._update_vector_checkbox_state()
            self._update_temp_unit_row()
            return

        default_array, default_cmap, default_log_scale = _pick_default_array(self._full_mesh, self.source)
        self._current_cmap = default_cmap
        self.log_scale_cb.blockSignals(True)
        self.log_scale_cb.setChecked(default_log_scale)
        self.log_scale_cb.blockSignals(False)
        self._update_range_controls()
        if default_array is not None:
            self.array_combo.setCurrentText(default_array)
            # Explicit calls, not just relying on currentTextChanged above: that
            # signal doesn't fire if default_array happens to already be the
            # combo's current text (e.g. only one array available), so this
            # can't be the only place _reset_clim_range()/_update_vector_
            # checkbox_state() get called.
            self._reset_clim_range()
            self._update_vector_checkbox_state()
            self._update_temp_unit_row()

    # ---------- Axis / clip plane ----------

    def _on_axis_radio_toggled(self, checked):
        if not checked:
            return  # QButtonGroup fires toggled(False) for the button losing selection too
        self._on_axis_changed()

    def _current_axis_name(self):
        if self.axis_radio_x.isChecked():
            return "X"
        if self.axis_radio_y.isChecked():
            return "Y"
        return "Z"

    def _on_axis_changed(self):
        self._current_axis = self._current_axis_name()
        # Recenter the slider on the mesh's midpoint for the new axis, then redraw -
        # each axis has its own real-world extent, so the previous axis's slider
        # position has no meaningful equivalent on the new one.
        self.clip_slider.blockSignals(True)
        self.clip_slider.setValue(_SLIDER_STEPS // 2)
        self.clip_slider.blockSignals(False)
        self._update_layer_hint()
        self._schedule_redraw()

    def _update_layer_hint(self):
        """Tell about the layer menu where it exists: on the Z axis of a result with named bodies (Elmer thermal)."""
        has_menu = bool(self._layer_ranges) and self._current_axis == "Z"
        self.clip_slider.setToolTip("Right-click: clip at a layer" if has_menu else "")

    def _refresh_layers(self):
        """Layers of the loaded mesh for the layer menu: the bodies of an Elmer thermal result, named in its
        mesh/mesh.names, joined per z range (_layer_levels)."""
        ranges = []
        if self.source == _ELMER_THERMAL and self._full_mesh is not None:
            try:
                run_path = os.path.dirname(os.path.abspath(self.file_path))
                ranges = _layer_levels(_body_z_ranges(self._full_mesh, read_body_names(run_path)),
                                       read_source_devices(run_path))
            except Exception:
                ranges = []     # the layer menu is a convenience: never block loading the result
        self._layer_ranges = ranges
        self._update_layer_hint()
        self._update_clip_position_label()

    def _layer_at(self, z):
        """(index in _layer_ranges, percent of its thickness from the bottom) of the layer that contains the z
        position (mesh units), or None. Layers inside others (a metal in the oxide) take precedence: the thinnest
        layer at z wins."""
        inside = [(zmax - zmin, index) for index, (_name, zmin, zmax) in enumerate(self._layer_ranges)
                  if zmin <= z <= zmax]
        if not inside:
            return None
        index = min(inside)[1]
        _name, zmin, zmax = self._layer_ranges[index]
        return index, 100.0 * (z - zmin) / (zmax - zmin) if zmax > zmin else 0.0

    def _layer_menu(self):
        """The slider's right-click menu on the Z axis, or None: top and bottom of the layer the plane is in, then
        all layers from the top down with their z range (click: the middle of the layer), the current one ticked."""
        if not self._layer_ranges or self._current_axis != "Z" or self._full_mesh is None:
            return None
        menu = QMenu(self)
        current = self._layer_at(self._slider_value_to_position())
        current_index = current[0] if current is not None else None
        if current_index is not None:
            name = self._layer_ranges[current_index][0]
            for where in ("top", "bottom"):
                action = menu.addAction(f"{where.capitalize()} of {name}")
                action.triggered.connect(lambda _checked=False, i=current_index, w=where: self._move_slider_to_layer(i, w))
            menu.addSeparator()
        scale = _POSITION_SCALE_TO_UM.get(self.source, 1.0)
        for index, (name, zmin, zmax) in enumerate(self._layer_ranges):
            # after a tab: the right-aligned column (normally the shortcut), so the ranges line up
            action = menu.addAction(f"{name}\t{zmin * scale:.3f} – {zmax * scale:.3f} µm")
            action.setCheckable(True)
            action.setChecked(index == current_index)
            action.triggered.connect(lambda _checked=False, i=index: self._move_slider_to_layer(i, "middle"))
        return menu

    def _show_layer_menu(self, pos):
        menu = self._layer_menu()
        if menu is not None:
            menu.exec(self.clip_slider.mapToGlobal(pos))

    def _move_slider_to_layer(self, index, where):
        """Move the Z clip plane to the bottom, middle or top of layer index of _layer_ranges and turn clipping on.
        Bottom and top are _LAYER_CLIP_INSET of the layer thickness inside the layer, so the cut shows that layer."""
        if self._full_mesh is None or not (0 <= index < len(self._layer_ranges)):
            return
        _name, zmin, zmax = self._layer_ranges[index]
        inset = _LAYER_CLIP_INSET * (zmax - zmin)
        z = {"bottom": zmin + inset, "middle": 0.5 * (zmin + zmax), "top": zmax - inset}[where]
        self.clip_slider.setValue(self._position_native_to_slider_value("Z", z))
        self._update_clip_position_label()
        self.clip_enabled_cb.setChecked(True)
        self._schedule_redraw()

    def _slider_value_to_position(self):
        """Map the slider's integer [0, _SLIDER_STEPS] range to a real coordinate
        on the current axis, from the loaded mesh's own bounding box."""
        if self._full_mesh is None:
            return 0.0
        lo_idx, hi_idx = _AXIS_BOUNDS_INDEX[self._current_axis]
        lo, hi = self._full_mesh.bounds[lo_idx], self._full_mesh.bounds[hi_idx]
        fraction = self.clip_slider.value() / _SLIDER_STEPS
        return lo + fraction * (hi - lo)

    def _position_um_to_slider_value(self, axis, position_um):
        """Exact inverse of _slider_value_to_position(), for the given axis -
        convert a desired position in um (matching the GUI's own display
        units, see _POSITION_SCALE_TO_UM) into the clip_slider's integer step
        value. Used by the CLI's --clip-position; clamped to [0, 1] the same
        way _move_slider_to_max() already clamps its own fraction, so an
        out-of-bounds position lands at the nearest edge instead of erroring.
        """
        return self._position_native_to_slider_value(axis, position_um / _POSITION_SCALE_TO_UM.get(self.source, 1.0))

    def _position_native_to_slider_value(self, axis, position_native):
        """Slider step for a position in the mesh's own units (see _position_um_to_slider_value())."""
        if self._full_mesh is None:
            return _SLIDER_STEPS // 2
        lo_idx, hi_idx = _AXIS_BOUNDS_INDEX[axis]
        lo, hi = self._full_mesh.bounds[lo_idx], self._full_mesh.bounds[hi_idx]
        fraction = (position_native - lo) / (hi - lo) if hi > lo else 0.5
        fraction = min(max(fraction, 0.0), 1.0)
        return round(fraction * _SLIDER_STEPS)

    def _on_redraw_needed(self, _value=None):
        self._schedule_redraw()

    def _pick_color(self, attr_name, button):
        """Open a color picker for the state attribute attr_name (one of
        _edge_color/_arrow_color/_legend_text_color), and apply it on accept.
        Shared by the three small swatch buttons in the Display group - see
        _build_ui()."""
        current = QColor(getattr(self, attr_name))
        color = QColorDialog.getColor(current, self, "Choose color")
        if color.isValid():
            setattr(self, attr_name, color.name())
            self._style_swatch_button(button, color.name())
            self._schedule_redraw()

    @staticmethod
    def _style_swatch_button(button, color_hex):
        button.setStyleSheet(f"background-color: {color_hex}; border: 1px solid #666;")

    def _on_clip_slider_changed(self, _value=None):
        # Live label feedback on every tick, but only actually rebuild/render
        # the mesh once the drag ends (sliderReleased, connected in
        # _build_ui()) or for a non-drag change (keyboard, programmatic
        # setValue()) - isSliderDown() is False for both of those, since
        # neither involves a mouse press. See _schedule_redraw()'s docstring
        # for why redrawing on every tick was unsafe/wasteful in the first
        # place.
        self._update_clip_position_label()
        if not self.clip_slider.isSliderDown():
            self._schedule_redraw()

    def _on_opacity_changed(self, value):
        self.opacity_label.setText(f"Opacity: {value}%")
        if not self.opacity_slider.isSliderDown():
            self._schedule_redraw()

    def _on_arrow_size_changed(self, value):
        percent = value * _ARROW_SIZE_STEP_PERCENT
        self.arrow_size_label.setText(f"Arrow size: {percent:g}%")
        if not self.arrow_size_slider.isSliderDown():
            self._schedule_redraw()

    # ---------- Axis views ----------

    def _set_view(self, axis, sign):
        """Point the camera straight down (sign=-1) or up (sign=+1) the given
        axis at the mesh's center - e.g. "+X" looks from the positive-X side
        toward the origin. Deliberately re-fits the camera (unlike every other
        control in this window, which preserves pan/zoom/rotation - see
        _camera_needs_reset) since jumping to a named axis view is itself a
        deliberate "look at it this way instead" action, not an incidental
        side effect of changing an unrelated setting.

        Also remembers this as the clip plane's preferred "kept side" for this
        axis (see _clip_sign) and re-clips accordingly if clipping is active on
        the same axis, so the exposed cut face faces the camera you just
        switched to, rather than the clip's cut face pointing away from a
        newly-viewed side and showing the mesh's untouched exterior instead.
        """
        if self._full_mesh is None:
            return
        self._clip_sign[axis] = sign
        center = np.array(self._full_mesh.center)
        direction = np.array(_AXIS_NORMAL[axis]) * sign
        # Arbitrary distance along the view direction - reset_camera() right
        # after corrects it to whatever actually fits the mesh, while keeping
        # this direction/up vector (confirmed: reset_camera() preserves the
        # camera's current viewing direction, it only refits the distance).
        distance = max(self._full_mesh.length, 1.0) * 3.0
        camera_position = tuple(center + direction * distance)
        self.plotter.camera_position = [camera_position, tuple(center), _VIEW_UP[axis]]
        # Axis-aligned views always use orthographic (parallel) projection, not
        # perspective: looking straight down an axis with a perspective camera
        # still foreshortens by depth along that same axis (geometry nearer the
        # camera renders larger than geometry farther away, even though both
        # are "in" the flat side view being requested) - exactly the "faked
        # distance" a true CAD/engineering side/front/top view doesn't have.
        # Unconditional (not gated on --orthographic): this is what makes an
        # axis-snap view actually flat, independent of the global flag, which
        # only controls projection for ISO/freely-rotated views instead.
        self.plotter.enable_parallel_projection()
        # Keep the checkbox in sync so it reflects reality rather than just
        # whatever it was last manually set to - blockSignals() so this
        # doesn't re-enter _on_orthographic_toggled() and render twice.
        self.orthographic_cb.blockSignals(True)
        self.orthographic_cb.setChecked(True)
        self.orthographic_cb.blockSignals(False)
        self.plotter.reset_camera()
        self._schedule_redraw()  # re-clips using the (possibly just-changed) sign for this axis, then renders

    def _on_orthographic_toggled(self, checked):
        """Manual override for the *current* view (including a freely-rotated
        one) - the +/-X/Y/Z buttons always force this on regardless (see
        _set_view()), so unchecking here only matters after clicking one of
        those buttons and then wanting perspective back, or when rotating
        freely and wanting orthographic without snapping to an axis."""
        if checked:
            self.plotter.enable_parallel_projection()
        else:
            self.plotter.disable_parallel_projection()
        self.plotter.render()

    def _move_slider_to_max(self):
        """Move the clip slider, along the currently selected axis, to the
        position of the largest value of the currently selected field array,
        and enable clipping if it isn't already - so the resulting
        cross-section is immediately visible. Always searches the full
        (unclipped) mesh, not just whatever's currently displayed, so this
        finds the true global max regardless of the current clip state - e.g.
        clicking "Find max." again after clipping doesn't just find the max of
        what's left on the visible side. Used both for "Find max." (any axis,
        any array, on demand) and, from __init__, to preset the Elmer thermal
        view at the hotspot on open (Z axis, at that point). A no-op (leaves
        the view as-is) if the array/data needed isn't there for some reason,
        rather than leaving the view in a half-set state.
        """
        array_name = self.array_combo.currentText()
        if self._full_mesh is None or not array_name or array_name not in self._full_mesh.point_data:
            return
        magnitudes = _array_magnitudes(self._full_mesh[array_name])
        if magnitudes.size == 0:
            return

        point_index = _AXIS_POINT_INDEX[self._current_axis]
        max_position = self._full_mesh.points[int(np.argmax(magnitudes)), point_index]
        lo_idx, hi_idx = _AXIS_BOUNDS_INDEX[self._current_axis]
        lo, hi = self._full_mesh.bounds[lo_idx], self._full_mesh.bounds[hi_idx]
        fraction = (max_position - lo) / (hi - lo) if hi > lo else 0.5
        fraction = min(max(fraction, 0.0), 1.0)

        self.clip_slider.blockSignals(True)
        self.clip_slider.setValue(round(fraction * _SLIDER_STEPS))
        self.clip_slider.blockSignals(False)
        self.clip_enabled_cb.blockSignals(True)
        self.clip_enabled_cb.setChecked(True)
        self.clip_enabled_cb.blockSignals(False)
        self._schedule_redraw()

    # ---------- Field/array picker ----------

    def _remember_field_choice(self, _value=None):
        """Remember the field type (array, log scale, colormap) the user picked,
        see __init__'s self._preferred_array."""
        self._preferred_array = self.array_combo.currentText() or None
        self._preferred_log = self.log_scale_cb.isChecked()
        self._preferred_cmap = self._current_cmap

    def _on_array_changed(self, _text=None):
        self._refresh_marker_values()
        self._reset_clim_range()
        self._update_vector_checkbox_state()
        self._update_temp_unit_row()
        self._schedule_redraw()

    def _update_temp_unit_row(self):
        """The temperature unit choice only while a temperature is shown."""
        self.temp_unit_row.setVisible(self._is_temperature())

    def _update_vector_checkbox_state(self):
        """Enable "Show arrows" only when the currently selected Field array is
        a vector (point-data array with more than one component per point) -
        arrows orient/scale from that same array, so there's nothing to draw
        for a scalar one (E_magnitude, U_e, temperature, ...). Left checked
        (just disabled) when switching to a scalar array, so switching back to
        a vector array later doesn't lose the user's choice."""
        array_name = self.array_combo.currentText()
        is_vector = (
            self._full_mesh is not None and bool(array_name)
            and array_name in self._full_mesh.point_data
            and self._full_mesh.point_data[array_name].ndim > 1
        )
        self.show_vectors_cb.setEnabled(is_vector)
        self.show_vectors_cb.setToolTip(
            "Overlay direction arrows for this vector field" if is_vector
            else "Only available when the selected Field is a vector array "
                 "(e.g. E_real, B_real, S)"
        )
        self.arrow_size_label.setEnabled(is_vector)
        self.arrow_size_slider.setEnabled(is_vector)
        self._update_arrow_length_state()

    def _update_arrow_length_state(self):
        """Enable the arrow length dropdown only while arrows can actually be
        drawn (vector array selected and Show arrows checked). Its selection is
        kept while disabled, like Show arrows' own state."""
        active = self.show_vectors_cb.isEnabled() and self.show_vectors_cb.isChecked()
        self.arrow_length_combo.setEnabled(active)
        self.arrow_length_combo.setToolTip(
            "Arrow length. Fixed: all the same length, direction only. "
            "Scaled: length and color follow the field value on the legend's color "
            "scale and range; arrows below the range are hidden. "
            "Log 2/3/4 decades: length on a log scale over that many decades below "
            "the largest value; weaker arrows are hidden"
            if active else "Only available while Show arrows is checked")

    def _reset_clim_range(self):
        """(Re-)populate the Min/Max fields from the currently selected array's
        actual data range - always from the full, unclipped mesh (not whatever's
        currently displayed under an active clip), so the range stays a stable
        reference independent of where the clip plane happens to sit, and doesn't
        silently narrow just because the clip cropped out the array's extremes.
        Called on load and whenever the array selection changes (a different
        array has a different natural range); NOT called on every redraw, so
        manually-entered min/max values are left alone across clip/axis changes.
        """
        array_name = self.array_combo.currentText()
        if self._full_mesh is None or not array_name or array_name not in self._full_mesh.point_data:
            self.clim_min_edit.setText("")
            self.clim_max_edit.setText("")
            return
        magnitudes = _array_magnitudes(self._full_mesh[array_name])
        if magnitudes.size == 0:
            self.clim_min_edit.setText("")
            self.clim_max_edit.setText("")
            return
        self._clim_offset = self._temperature_offset()
        self.clim_min_edit.setText(f"{magnitudes.min() - self._clim_offset:.6g}")
        self.clim_max_edit.setText(f"{magnitudes.max() - self._clim_offset:.6g}")

    def _reset_clim_max(self):
        """Set only Max to the selected array's data maximum - a log scale's
        lower limit follows from Max and the dB range, see _get_clim()."""
        array_name = self.array_combo.currentText()
        if self._full_mesh is None or not array_name or array_name not in self._full_mesh.point_data:
            return
        magnitudes = _array_magnitudes(self._full_mesh[array_name])
        if magnitudes.size:
            if self._clim_offset != self._temperature_offset():
                self._reset_clim_range()                    # Min in the same unit too
                return
            self.clim_max_edit.setText(f"{magnitudes.max() - self._clim_offset:.6g}")

    def _on_clim_reset_clicked(self):
        self._reset_clim_range()
        self._schedule_redraw()

    def _update_range_controls(self):
        """Log scale: show the dB "Range" dropdown instead of the Min field."""
        log = self.log_scale_cb.isChecked()
        self.clim_min_row.setVisible(not log)
        self.log_range_row.setVisible(log)

    def _on_log_scale_toggled(self, _checked=None):
        self._update_range_controls()
        self._schedule_redraw()

    def _set_log_range_db(self, db_range):
        """Select db_range in the dB dropdown, adding it if it isn't one of the
        standard choices (e.g. from the CLI's --log-range-db)."""
        index = self.log_range_combo.findData(db_range)
        if index < 0:
            self.log_range_combo.addItem(f"-{db_range:g} dB", db_range)
            index = self.log_range_combo.count() - 1
        self.log_range_combo.setCurrentIndex(index)

    def _get_clim(self):
        """(min, max) parsed from the Min/Max fields, or None to let PyVista
        auto-scale from the currently displayed mesh (matches the behavior before
        this control existed). Invalid/empty text, or min >= max, both fall back
        to None rather than raising or blocking the redraw - VTK's own clim
        requires min < max, and a typo here shouldn't break the view.

        Log scale: min is the dB "Range" below Max instead of the Min field."""
        try:
            clim_max = float(self.clim_max_edit.text())
            if self.log_scale_cb.isChecked():
                if clim_max <= 0:
                    return None
                clim_min = _db_floor(self.array_combo.currentText(), clim_max,
                                     self.log_range_combo.currentData())
            else:
                clim_min = float(self.clim_min_edit.text())
        except ValueError:
            return None
        if clim_min >= clim_max:
            return None
        return (clim_min, clim_max)

    # ---------- Vector arrows ----------

    def _add_vector_glyphs(self, mesh, array_name):
        """Build and add an arrow-glyph actor oriented from mesh's array_name
        vector array. The longest arrow spans the "Arrow size" slider's
        percentage of the mesh's own bounding-box diagonal, regardless of the
        field's physical units/magnitude or the domain's physical size (Palace
        um-scale vs. Elmer mm-scale), so the slider means the same thing (a
        fraction of what's on screen) for every field and domain - see
        arrow_size_slider's creation in _build_ui().

        Which points get an arrow and how long it is follows the arrow length
        dropdown, see arrow_lengths(): Fixed, Scaled (on the legend's scale and
        range, with the same fallback to the displayed data's own range when no
        valid clim is set, see _apply_display_mesh()), or a log scale over 2/3/4
        decades below the largest displayed value. A log or legend scale, not a
        linear one from zero: real Palace E-field data spans ~8 decades, and a
        linear length leaves every arrow but the hottest one invisibly short.
        Points that get no arrow are dropped before decimation, so they don't
        use up arrow slots. Scaled arrows are colored with the legend's
        colormap and range; all others use the arrow color swatch.

        Arrow count follows arrow size too, via the decimation tolerance
        passed to glyph() - see _VECTOR_ARROW_DECIMATION_RATIO's comment.
        Smaller arrows pack in more densely, larger ones thin out to avoid
        overlapping, rather than count staying fixed while only size changes.

        Returns None (no actor added) if no arrow can be drawn or glyphing
        fails, rather than raising - same graceful-degradation spirit as the
        rest of this viewer's redraw path.
        """
        vectors = np.asarray(mesh.point_data[array_name])
        magnitudes = np.linalg.norm(vectors, axis=1)
        diagonal = mesh.length or 1.0
        target_fraction = (self.arrow_size_slider.value() * _ARROW_SIZE_STEP_PERCENT) / 100.0
        decimation = target_fraction * _VECTOR_ARROW_DECIMATION_RATIO
        mode = self.arrow_length_combo.currentData() or "fixed"

        clim, use_log = None, False
        if mode == "scaled":
            clim = self._get_clim()
            lo = clim[0] if clim is not None else float(magnitudes.min()) if magnitudes.size else 0.0
            use_log = bool(self.log_scale_cb.isChecked() and lo > 0)
        keep, lengths = arrow_lengths(magnitudes, mode, diagonal * target_fraction, clim, use_log)
        if keep is None:
            if mode == "scaled" and magnitudes.size and magnitudes.max() > 0:
                self.warning_label.setText("Scaled arrows: no values inside the color range")
            return None

        # Separate point cloud rather than helper arrays on the display mesh:
        # holds only the arrows that will be drawn, and nothing leaks into the
        # mesh's array list (the Field dropdown).
        points = pv.PolyData(np.asarray(mesh.points)[keep])
        points.point_data["vec"] = vectors[keep]
        points.point_data["length"] = lengths
        points.point_data["value"] = magnitudes[keep]
        try:
            glyphs = points.glyph(orient="vec", scale="length", factor=1.0,
                                   tolerance=decimation)
        except Exception as exc:
            self.warning_label.setText(f"Vector arrows failed: {exc}")
            return None
        if mode == "scaled":
            lo, hi = clim if clim is not None else (float(magnitudes.min()), float(magnitudes.max()))
            return self.plotter.add_mesh(
                glyphs, scalars="value", cmap=self._cmap(), clim=(lo, hi),
                log_scale=use_log, show_scalar_bar=False, reset_camera=False)
        return self.plotter.add_mesh(glyphs, color=self._arrow_color, reset_camera=False)

    # ---------- Redraw ----------

    def _update_clip_position_label(self):
        position = self._slider_value_to_position()
        position_um = position * _POSITION_SCALE_TO_UM.get(self.source, 1.0)
        text = f"Position: {position_um:.3f} um ({self._current_axis})"
        layer = self._layer_at(position) if self._current_axis == "Z" and self._layer_ranges else None
        if layer is not None:
            text += f" · in {self._layer_ranges[layer[0]][0]} ({layer[1]:.0f} %)"
        self.clip_position_label.setText(text)

    def _schedule_redraw(self, *_args):
        """Coalesce any number of redraw-triggering signals that fire before
        the event loop next turns into a single _redraw() call, reading
        whatever the final widget state is by then - not the state at the
        moment each signal fired. This is the same "only the latest request
        survives" pattern _request_clip() already applies to background clip
        requests specifically, generalized to the cheap synchronous path too
        (clip disabled, or an already-cached clip result), which had no such
        coalescing: without this, enough triggers stacking up in Qt's event
        queue faster than _apply_display_mesh() can complete on a large/
        complex mesh (e.g. a dense vector-arrow glyph rebuild) would each
        fully re-render in turn, wasting work before landing on the same
        final state one call would have reached directly. *_args absorbs
        whichever shape the connected signal carries (some pass a value,
        sliderReleased passes none) without needing a per-connection wrapper.
        """
        if not self._redraw_scheduled:
            self._redraw_scheduled = True
            QTimer.singleShot(0, self._perform_scheduled_redraw)

    def _perform_scheduled_redraw(self):
        self._redraw_scheduled = False
        self._redraw()

    def _redraw(self):
        if self._full_mesh is None:
            return

        self._update_clip_position_label()

        if not self.clip_enabled_cb.isChecked():
            # A clip that's still computing in the background (if any) is now
            # moot - nothing to hand its result to once it arrives.
            self._pending_clip_request = None
            self._apply_display_mesh(self._full_mesh)
            return

        # Sign follows the last axis-view button clicked for this axis (see
        # _set_view()/_clip_sign) - same cut location either way, but flips
        # which side is kept so the cut face faces whichever side the camera
        # was last pointed at.
        position = self._slider_value_to_position()
        sign = self._clip_sign.get(self._current_axis, 1)
        slice_only = self.slice_only_cb.isChecked()
        cache_key = (self._current_axis, position, sign, slice_only, self._mesh_generation)
        if cache_key == self._clipped_mesh_cache_key:
            # The clip geometry itself hasn't changed since the last computed
            # result - this redraw is for something else entirely (opacity,
            # log scale, clim, mesh overlay, array selection, vector arrows),
            # so reuse it directly instead of starting another expensive
            # background clip for no geometric reason. See
            # _clipped_mesh_cache's docstring in __init__.
            self._pending_clip_request = None
            self._apply_display_mesh(self._clipped_mesh_cache)
            return

        self._request_clip(*cache_key)

    def _request_clip(self, axis, position, sign, slice_only, generation):
        """Kick off a background clip for this axis/position/sign/mode, unless
        one is already running - in that case just remember these as the
        latest desired parameters (_pending_clip_request) instead of starting
        a second _ClipWorker. _on_clip_succeeded()/_on_clip_failed() start the
        pending one, if any, right after the current one finishes - so at most
        one clip computation is ever in flight, and rapid slider drags/axis
        switches collapse into "compute the latest state" rather than queuing
        up every intermediate one.
        """
        if self._clip_thread is not None and self._clip_thread.isRunning():
            if (axis, position, sign, slice_only, generation) == self._active_clip_key:
                # Already computing exactly this geometry - its result will
                # satisfy this request too once it lands, since
                # _on_clip_succeeded() checks against the then-current
                # desired key rather than "was this the most recent request",
                # so there's nothing to gain from queuing a duplicate.
                self._pending_clip_request = None
                return
            self._pending_clip_request = (axis, position, sign, slice_only, generation)
            return
        self._start_clip_thread(axis, position, sign, slice_only, generation)

    def _start_clip_thread(self, axis, position, sign, slice_only, generation):
        self._pending_clip_request = None
        self._active_clip_key = (axis, position, sign, slice_only, generation)
        # Scoped to this window (not QApplication.setOverrideCursor()) - only
        # this field-viewer window is actually busy; the main setupEM/
        # setupThermal window (and any other open field viewer) stays fully
        # usable and shouldn't look busy too. Set once per coalesced chain of
        # clips (guarded so a mid-chain restart in _maybe_start_pending_clip()
        # doesn't set it again), cleared once the chain truly settles - see
        # _clear_busy_cursor(). Covers the one-time mesh copy just below too,
        # which is a real (if much smaller than the clip itself) synchronous
        # cost on a large mesh.
        if not self._clip_busy_cursor_active:
            self.setCursor(Qt.WaitCursor)
            self._clip_busy_cursor_active = True
        # Lazily create this generation's private clip-worker copy - see its
        # ownership contract in __init__. Reused for every subsequent clip
        # against this same mesh (safe: mesh.clip() doesn't mutate its input,
        # and only one _ClipWorker ever runs at a time against it), and reset
        # to None by _load_mesh() for the next generation.
        if self._full_mesh_for_clip is None:
            self._full_mesh_for_clip = self._full_mesh.copy()
        assert self._full_mesh_for_clip is not self._full_mesh
        thread = _ClipWorker(self._full_mesh_for_clip, axis, position, sign, slice_only, generation)
        thread.succeeded.connect(self._on_clip_succeeded)
        thread.failed.connect(self._on_clip_failed)
        self._clip_thread = thread
        thread.start()

    def _retire_clip_thread(self):
        """Drop our reference to the just-finished _ClipWorker safely. Qt's
        succeeded/failed signals are emitted from inside run(), as its very
        last statement, via a queued cross-thread connection - so by the time
        this runs on the GUI thread, the background thread has very likely
        already stopped, but Qt's own "is this thread still running" state can
        lag the emit by a hair. Deleting a QThread while Qt still considers it
        running is undefined behavior ("QThread: Destroyed while thread is
        still running") - confirmed causing real crashes on both Linux and
        Windows, triggered by dragging the opacity slider (many rapid
        redraws, each starting/finishing a clip thread in quick succession,
        made the race easy to hit). wait() here is effectively instant in the
        normal case (the thread is already done or a moment from done) and
        guarantees Qt agrees it's stopped before we drop the last reference.
        """
        self._clip_thread.wait()
        self._clip_thread = None

    def _on_clip_succeeded(self, clipped_mesh, axis, position, sign, slice_only, generation):
        self._retire_clip_thread()
        result_key = (axis, position, sign, slice_only, generation)
        # Compare against what's CURRENTLY desired (not "was this the most
        # recent request") - if nothing but the geometry key matters, a
        # result stays usable even if unrelated redraws (opacity, color
        # scale, ...) happened while this was still computing. The generation
        # element also rejects a result computed for a file that's since been
        # switched away from, even if axis/position/sign/slice_only happen to
        # coincide.
        if result_key == self._current_clip_key():
            self.warning_label.setText("")
            self._clipped_mesh_cache = clipped_mesh
            self._clipped_mesh_cache_key = result_key
            self._apply_display_mesh(clipped_mesh)
        self._maybe_start_pending_clip()

    def _on_clip_failed(self, message, axis, position, sign, slice_only, generation):
        self._retire_clip_thread()
        result_key = (axis, position, sign, slice_only, generation)
        if result_key == self._current_clip_key():
            self.warning_label.setText(f"Clip failed: {message}")
            self._apply_display_mesh(self._full_mesh)
        self._maybe_start_pending_clip()

    def _maybe_start_pending_clip(self):
        if self._pending_clip_request is not None:
            self._start_clip_thread(*self._pending_clip_request)
        else:
            self._clear_busy_cursor()

    def _current_clip_key(self):
        """(axis, position, sign, slice_only, generation) the clip plane is
        currently set to, or None if clipping is off - the ground truth a
        background clip result is checked against before being applied (see
        _on_clip_succeeded()), recomputed fresh rather than cached, since the
        whole point is to catch cases where the desired state has moved on
        since the result was requested - including a file switch, via
        self._mesh_generation."""
        if not self.clip_enabled_cb.isChecked():
            return None
        return (
            self._current_axis,
            self._slider_value_to_position(),
            self._clip_sign.get(self._current_axis, 1),
            self.slice_only_cb.isChecked(),
            self._mesh_generation,
        )

    def _clear_busy_cursor(self):
        if self._clip_busy_cursor_active:
            self.unsetCursor()
            self._clip_busy_cursor_active = False

    def _apply_display_mesh(self, display_mesh):
        """Color/render display_mesh (the full mesh, or a background thread's
        clip result) - the part of a redraw that's cheap enough to always run
        directly on the GUI thread (see _redraw()/_ClipWorker for the parts
        that aren't)."""
        array_name = self.array_combo.currentText() or None

        if self._mesh_actor is not None:
            self.plotter.remove_actor(self._mesh_actor, render=False)
            self._mesh_actor = None

        # Drawn: the visible surface only (see _visible_surface()), computed
        # once per displayed mesh; the legend range and arrows still use the
        # whole display_mesh below.
        if self._render_surface_cache[0] is not display_mesh:
            self._render_surface_cache = (display_mesh, _visible_surface(display_mesh))
        render_mesh = self._render_surface_cache[1]

        if array_name and array_name in display_mesh.point_data:
            magnitudes = _array_magnitudes(display_mesh[array_name])
            offset = self._temperature_offset()
            if offset:
                # a temperature in °C or as ΔT: drawn from a converted copy, the loaded mesh stays in kelvin
                magnitudes = magnitudes - offset
                render_mesh = render_mesh.copy(deep=False)
                render_mesh.point_data[array_name] = np.asarray(render_mesh.point_data[array_name]) - offset
            clim = self._get_clim()
            # log_scale needs strictly-positive data (log of <=0 is undefined) - a
            # multi-component array (e.g. E_real) gets VTK-default-magnitude
            # colored, which is >=0, but guard the effective lower bound anyway
            # (the manual clim min if set, else the displayed data's own min)
            # rather than trust the checkbox blindly, avoiding a VTK error/blank
            # render from a manually-entered clim that includes zero/negative.
            lower_bound = clim[0] if clim is not None else (magnitudes.min() if magnitudes.size else 0)
            use_log = bool(self.log_scale_cb.isChecked() and lower_bound > 0)
            opacity = self.opacity_slider.value() / 100.0
            show_edges = self.show_edges_cb.isChecked()
            self._mesh_actor = self.plotter.add_mesh(
                render_mesh, scalars=array_name, cmap=self._cmap(),
                show_edges=show_edges, edge_color=self._edge_color,
                log_scale=use_log, clim=clim, opacity=opacity,
                show_scalar_bar=self.show_legend_cb.isChecked(),
                scalar_bar_args={"title": self._color_title(array_name), "color": self._legend_text_color},
                reset_camera=False,
            )
        else:
            opacity = self.opacity_slider.value() / 100.0
            show_edges = self.show_edges_cb.isChecked()
            self._mesh_actor = self.plotter.add_mesh(
                render_mesh, color="lightgrey", opacity=opacity, show_edges=show_edges,
                edge_color=self._edge_color, reset_camera=False)

        if self._vector_actor is not None:
            self.plotter.remove_actor(self._vector_actor, render=False)
            self._vector_actor = None
        if (self.show_vectors_cb.isChecked() and self.show_vectors_cb.isEnabled()
                and array_name and array_name in display_mesh.point_data
                and display_mesh.point_data[array_name].ndim > 1):
            self._vector_actor = self._add_vector_glyphs(display_mesh, array_name)

        # add_mesh(..., reset_camera=False) above means PyVista never auto-fits the
        # camera on its own (it otherwise would, since remove_actor() just left the
        # scene momentarily empty) - so do it ourselves, but only once per mesh
        # (first load, or after switching to a different result file), not on every
        # redraw, so the user's pan/zoom/rotation survives toggling clip/opacity/
        # mesh-overlay/array/etc.
        if self._camera_needs_reset:
            self.plotter.reset_camera()
            self._camera_needs_reset = False

        self.plotter.render()


# ------------------------------------------------------------------
# Standalone launch (python field_viewer.py <file_path> [--source ...], or
# the fieldViewer console script - see pyproject.toml)
# ------------------------------------------------------------------

class _StandaloneMainWindow:
    """Minimal stand-in for the real setupEM/setupThermal MainWindow, used only
    when this module is run on its own. FieldViewerWindow only needs a MainWindow
    argument for parity with ResultViewerWindow's constructor shape; it only asks
    a real one for its temperature_unit() preference. Without it: °C, or --temp-unit."""
    APP_NAME = "Field Viewer"


def main():
    # arguments first: --help, --version and a wrong argument need no display
    parser = argparse.ArgumentParser(prog="fieldViewer", description="Standalone 3D field result viewer")
    parser.add_argument("file_path", nargs="?",
                         help="path to a .pvd/.pvtu/.vtu field-result file. If omitted, "
                              "use --run-path with --source to resolve one automatically.")
    parser.add_argument("--run-path",
                         help="a *_data run directory to search for field-result files "
                              "in, instead of passing file_path directly")
    parser.add_argument("--source", choices=[_PALACE, _ELMER_EM, _ELMER_THERMAL], default=_PALACE,
                         help="which default array/colormap preset to use (default: palace)")
    parser.add_argument("--temp-unit", choices=list(_TEMP_UNIT_KEYS), default="C",
                         help="unit of an Elmer thermal temperature in the color scale and the markers: C (degrees "
                              "Celsius, default), K (kelvin) or dT (rise above the lowest temperature of the "
                              "model, in K). The result files are in kelvin.")
    parser.add_argument("--cycle", type=int,
                         help="1-based index of which solved cycle to display, for a "
                              "multi-frequency Palace fdump .pvd with more than one "
                              "<DataSet>/cycle (one per solved frequency) - default: the "
                              "first cycle. Not a frequency/GHz value, just a position - "
                              "the GUI's Cycle picker shows it next to each frequency, "
                              "e.g. \"6 GHz (cycle 1)\".")

    # --- Scripted/agentic use: everything below sets up the view without a
    # human touching the GUI, by driving the same widgets a click would - see
    # _redraw()'s docstring for why that's safe/correct to do programmatically.
    parser.add_argument("--field", choices=["e", "b", "s", "temp"],
                         help="shorthand array selection: e=E-field real, b=B-field real, "
                              "s=Poynting vector (Palace only), temp=temperature (Elmer "
                              "thermal only). Ignored if --array is also given.")
    parser.add_argument("--array", help="exact point-data array name to color by "
                                         "(e.g. E_imag, U_e, B_imag) - overrides --field")
    parser.add_argument("--color-scheme", choices=list(COLOR_SCHEMES),
                        help="color scheme instead of the field's default")
    parser.add_argument("--log-scale", action="store_true",
                         help=f"use a log color scale, down to {_LOG_RANGE_DB_DEFAULT} dB below the "
                              "maximum unless --log-range-db is given")
    parser.add_argument("--log-range-db", type=float,
                         help="set the color range's minimum this many dB below the "
                              "data's own maximum (implies --log-scale) instead of using "
                              "the data's own minimum - 20*log10 for E/B-field arrays, "
                              "10*log10 for everything else (S, energy density, ...)")
    parser.add_argument("--clip-axis", choices=["X", "Y", "Z"],
                         help="enable the clip plane on this axis")
    parser.add_argument("--clip-position", type=float,
                         help="clip plane position in um along --clip-axis (requires it)")
    parser.add_argument("--clip-max", action="store_true",
                         help="move the clip plane to the hotspot (largest value of the "
                              "selected field) along --clip-axis, like Find max. (requires it)")
    parser.add_argument("--arrows", action="store_true",
                         help="overlay vector-field direction arrows (only takes effect "
                              "when the selected array is a vector)")
    parser.add_argument("--arrow-length", choices=[key for key, _ in ARROW_LENGTH_MODES],
                         help="with --arrows: arrow length mode (default fixed). fixed: all "
                              "the same length; scaled: length and color follow the field "
                              "value on the legend's color scale and range; log2/log3/log4: "
                              "length on a log scale over 2/3/4 decades below the largest "
                              "value, weaker arrows hidden")
    parser.add_argument("--arrows-scaled", action="store_true",
                         help="same as --arrow-length scaled (kept for older scripts)")
    parser.add_argument("--arrow-size", type=float,
                         help=f"arrow size as a percent of the mesh's bounding-box diagonal "
                              f"({_ARROW_SIZE_MIN_PERCENT}-{_ARROW_SIZE_MAX_PERCENT}, default "
                              f"{_VECTOR_ARROW_TARGET_FRACTION_PERCENT_DEFAULT})")
    parser.add_argument("--opacity", type=float, help="mesh opacity percent, 0-100 (default 100)")
    parser.add_argument("--overlay-mesh", action="store_true",
                         help="draw mesh cell edges on top of the colored surface")
    parser.add_argument("--view-axis", choices=["X+", "X-", "Y+", "Y-", "Z+", "Z-", "ISO"],
                         help="camera direction: look down +/-X/Y/Z, or ISO for a default "
                              "isometric view. Not the same as --clip-axis.")
    parser.add_argument("--orthographic", action="store_true",
                         help="use orthographic (parallel) projection instead of perspective, "
                              "so geometry isn't scaled by distance from the camera. The "
                              "X+/X-/Y+/Y-/Z+/Z- --view-axis choices already use this "
                              "automatically (that's what makes them true flat side/front/top "
                              "views); this flag forces it for ISO or any freely-rotated view too.")
    parser.add_argument("--screenshot",
                         help="render off-screen and save a PNG here instead of opening an "
                              "interactive window, then exit - works with no display")
    parser.add_argument("--focus", type=float, nargs=3, metavar=("X", "Y", "Z"),
                         help="with --screenshot: the point in the middle of the picture, in um "
                              "(default: the middle of the model)")
    parser.add_argument("--zoom", type=float,
                         help="with --screenshot: magnify by this factor (2 = twice as large) after "
                              "fitting the model, e.g. with --focus on a detail")
    add_version_argument(parser)
    args = parser.parse_args()

    if (args.clip_position is not None or args.clip_max) and not args.clip_axis:
        parser.error("--clip-position/--clip-max require --clip-axis")
    if args.clip_position is not None and args.clip_max:
        parser.error("--clip-position and --clip-max are mutually exclusive")
    if args.opacity is not None and not (0 <= args.opacity <= 100):
        parser.error("--opacity must be between 0 and 100")
    if args.arrow_length and args.arrows_scaled and args.arrow_length != "scaled":
        parser.error("--arrows-scaled is --arrow-length scaled; it can't be combined with "
                     f"--arrow-length {args.arrow_length}")
    if args.arrow_size is not None and not (_ARROW_SIZE_MIN_PERCENT <= args.arrow_size <= _ARROW_SIZE_MAX_PERCENT):
        parser.error(f"--arrow-size must be between {_ARROW_SIZE_MIN_PERCENT} and {_ARROW_SIZE_MAX_PERCENT}")
    if args.log_range_db is not None and args.log_range_db <= 0:
        parser.error("--log-range-db must be positive")
    if args.cycle is not None and args.cycle < 1:
        parser.error("--cycle must be a 1-based cycle number (>= 1)")
    if (args.focus or args.zoom is not None) and not args.screenshot:
        parser.error("--focus and --zoom are for --screenshot (in the window, zoom with the mouse)")
    if args.zoom is not None and args.zoom <= 0:
        parser.error("--zoom must be positive")

    file_paths = [args.file_path] if args.file_path else []
    if not file_paths and args.run_path:
        if args.source == _PALACE:
            model_basename = os.path.basename(os.path.normpath(args.run_path)).removesuffix("_data")
            candidates = find_paraview_files(args.run_path, model_basename)
        elif args.source == _ELMER_THERMAL:
            candidates = [find_thermal_paraview_file(args.run_path)]
        else:
            # Elmer-as-EM-solver: no dedicated resolver module (setupEM.py's
            # _resolve_elmer_field_files() glob-searches "fields*.pvd/pvtu/vtu"
            # directly instead) - mirror that here for standalone use.
            search_dirs = [os.path.join(args.run_path, "mesh"), args.run_path]
            candidates = []
            for pattern in ("fields*.pvd", "fields*.pvtu", "fields*.vtu"):
                for d in search_dirs:
                    candidates = sorted(glob.glob(os.path.join(d, pattern)))
                    if candidates:
                        break
                if candidates:
                    break
        file_paths = [c for c in candidates if c]

    if not file_paths:
        parser.error("no file_path given, and none could be resolved from --run-path")

    if args.screenshot:
        # rendered off-screen (see FieldViewerWindow's off_screen): no display needed, so don't let Qt look for one
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    app = QApplication(sys.argv)

    # Pin a light color scheme so the explicit light backgrounds set on
    # QLineEdit/QComboBox fields elsewhere aren't fighting an inherited dark
    # auto-palette on accounts where Windows' per-user dark-mode setting is
    # on (PySide6 6.5+ only; older versions just skip this and rely on the
    # explicit "color:" rules already set on those field stylesheets).
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    except AttributeError:
        pass

    if sys.platform.startswith("win"):
        # matches setupEM.py's/setupThermal.py's/result_viewer.py's main() - without
        # this, Qt's default style on Windows looks visibly different from the full app
        app.setStyle(QStyleFactory.create("Windows"))

    window = FieldViewerWindow(_StandaloneMainWindow(), file_paths, args.source,
                                off_screen=bool(args.screenshot), temperature_unit=args.temp_unit)

    def close_and_exit(code):
        # The window is deleted here, before the application: left to Qt's own cleanup at exit, a finished
        # --screenshot run crashed there with no display (Linux, PySide6 6.12: PNG written, then exit code 139).
        nonlocal window
        window.close()
        window.deleteLater()
        window = None
        app.processEvents()
        sys.exit(code)

    def die(message):
        print(f"Error: {message}", file=sys.stderr)
        close_and_exit(1)

    if window._full_mesh is None:
        die(window._load_error or "failed to load the field-result file")

    if args.cycle is not None:
        if args.cycle > window._num_cycles:
            die(f"--cycle {args.cycle} out of range - this file has "
                f"{window._num_cycles} cycle(s)")
        window.cycle_combo.setCurrentIndex(args.cycle - 1)

    if args.array:
        if args.array not in window._full_mesh.point_data:
            available = ", ".join(window._full_mesh.point_data.keys())
            die(f"--array {args.array!r} not found in this file. Available arrays: {available}")
        window.array_combo.setCurrentText(args.array)
    elif args.field:
        resolved = _resolve_field_shorthand(args.field, window._full_mesh, args.source)
        if resolved is None:
            die(f"--field {args.field!r} is not available for --source {args.source} in this "
                f"file (e.g. 's' has no Elmer-EM equivalent, 'temp' needs a temperature-named "
                f"array actually present)")
        window.array_combo.setCurrentText(resolved)

    if args.log_scale or args.log_range_db is not None:
        window.log_scale_cb.setChecked(True)
    if args.log_range_db is not None:
        array_name = window.array_combo.currentText()
        if _db_range_to_clim(window._full_mesh, array_name, args.log_range_db) is None:
            die(f"--log-range-db: array {array_name!r} has no positive values to scale from")
        window._set_log_range_db(args.log_range_db)
        window._reset_clim_max()
        window._redraw()

    if args.color_scheme is not None:
        window._set_color_scheme(args.color_scheme)
    if args.opacity is not None:
        window.opacity_slider.setValue(round(args.opacity))
    if args.overlay_mesh:
        window.show_edges_cb.setChecked(True)
    if args.arrows:
        window.show_vectors_cb.setChecked(True)
        if not window.show_vectors_cb.isEnabled():
            print("Warning: --arrows requested but the selected array is not a vector "
                  "field; no arrows will be drawn.", file=sys.stderr)
    arrow_length = args.arrow_length or ("scaled" if args.arrows_scaled else None)
    if arrow_length:
        window.arrow_length_combo.setCurrentIndex(window.arrow_length_combo.findData(arrow_length))
        if not window.arrow_length_combo.isEnabled():
            print("Warning: --arrow-length/--arrows-scaled requires --arrows on a vector field; "
                  "it has no effect.", file=sys.stderr)
    if args.arrow_size is not None:
        window.arrow_size_slider.setValue(round(args.arrow_size / _ARROW_SIZE_STEP_PERCENT))

    if args.view_axis:
        if args.view_axis == "ISO":
            # Explicit reset to perspective: ISO is a freely-rotatable 3D view,
            # not a flat axis view, so it shouldn't inherit orthographic
            # projection from a prior axis-view call on this same window
            # (--orthographic below re-enables it if actually requested).
            # Routed through the checkbox (not the plotter directly) so the
            # GUI's "Parallel projection" state stays truthful when not headless.
            window.orthographic_cb.setChecked(False)
            window.plotter.view_isometric()
        else:
            window._set_view(args.view_axis[0], 1 if args.view_axis[1] == "+" else -1)

    if args.orthographic:
        # Applied after --view-axis so it always wins, including forcing
        # orthographic on ISO/a freely-rotated view (axis views are already
        # orthographic unconditionally - see _set_view()). Routed through the
        # checkbox for the same reason as the ISO branch above.
        window.orthographic_cb.setChecked(True)

    if args.clip_axis:
        axis_radio = {"X": window.axis_radio_x, "Y": window.axis_radio_y,
                      "Z": window.axis_radio_z}[args.clip_axis]
        axis_radio.setChecked(True)
        if args.clip_max:
            window._move_slider_to_max()
        elif args.clip_position is not None:
            window.clip_slider.setValue(
                window._position_um_to_slider_value(args.clip_axis, args.clip_position))
            window.clip_enabled_cb.setChecked(True)

    if args.screenshot:
        # _ClipWorker's succeeded/failed signals only get delivered while the
        # event loop is pumped (see field_viewer.py's async-clip design) - and
        # merely checking _clip_thread.isRunning() isn't enough proof the
        # result was actually applied: on a small/fast mesh the background
        # thread can finish (isRunning() -> False) before this loop ever
        # calls processEvents() even once, leaving its queued succeeded
        # signal undelivered and _apply_display_mesh() never called for it
        # (confirmed - a first pass at this loop shipped a screenshot of the
        # unclipped mesh because of exactly this race). Call processEvents()
        # unconditionally every iteration, and only stop once the cache
        # actually reflects the currently-desired clip state (or clipping
        # isn't enabled at all).
        deadline = time.monotonic() + 300
        while True:
            app.processEvents()
            still_running = window._clip_thread is not None and window._clip_thread.isRunning()
            current_key = window._current_clip_key()
            settled = current_key is None or window._clipped_mesh_cache_key == current_key
            if not still_running and settled:
                break
            time.sleep(0.02)
            if time.monotonic() > deadline:
                print("Warning: timed out waiting for the clip plane to finish computing - "
                      "the screenshot may not reflect the requested clip position.",
                      file=sys.stderr)
                break
        if args.focus or args.zoom:
            scale = _POSITION_SCALE_TO_UM.get(window.source, 1.0)
            aim_camera(window.plotter, None if not args.focus else np.array(args.focus) / scale, args.zoom)
        window.plotter.screenshot(args.screenshot)
        print(f"Saved screenshot to {args.screenshot}")
        close_and_exit(0)

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
