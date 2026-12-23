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

"""Parse Elmer thermal solver output (thermal_results.dat / thermal_results.vtu)
into a human-readable summary for the setupThermal "Create Model" log. No Qt
dependency, so this can be exercised standalone against real Elmer output
directories.
"""

import csv
import json
import os
import glob
import struct
import sys
import xml.etree.ElementTree as ET

import numpy as np
import meshio

if __package__ in (None, ""):
    from config_update import join_path
else:
    from .config_update import join_path

try:
    # gds2palace's results command: the temperature per heat source from thermal_sources.dat (correct with MPI) and,
    # for coarse device models, the device temperature
    from gds2palace import util_thermal_devices as _thermal_devices
except ImportError:     # an older gds2palace
    _thermal_devices = None
DEVICE_RESULTS = _thermal_devices is not None and hasattr(_thermal_devices, "device_temperatures")

# Elmer's Post File in util_elmer.py is written with "Coordinate Scaling = Real 1e-6"
# applied on read-in (mesh coordinates in um are scaled down to meters for the solve),
# so node coordinates recovered from the .vtu are in meters and need to be scaled back
# up to um to match the layout's native units.
_METERS_TO_UM = 1e6

_VTU_DTYPE_MAP = {
    "Float32": "<f4", "Float64": "<f8",
    "Int32": "<i4", "Int64": "<i8",
    "UInt32": "<u4", "UInt64": "<u8", "UInt8": "<u1",
}
_VTU_HEADER_FMT = {"UInt32": ("<I", 4), "UInt64": ("<Q", 8)}

# Other arrays of an Elmer thermal result whose names also start with "temperature": the heat flux and the temperature
# gradient (gds2palace settings['heat_flux_output']) and the nodal heat loads (gds2palace 0.13.0 and newer).
_NOT_TEMPERATURE_WORDS = ("flux", "grad", "load")

# Units of the Elmer thermal result arrays (SI: the model is solved in meters)
THERMAL_ARRAY_UNITS = {"temperature flux": "W/m²", "temperature grad": "K/m", "temperature loads": "W"}


def temperature_key(keys):
    """The name of the temperature array among the array names of an Elmer thermal result, or None. Elmer writes it
    as "temperature"; "temperature flux", "temperature grad" and "temperature loads" are other quantities."""
    keys = list(keys)
    exact = next((key for key in keys if key.strip().lower() == "temperature"), None)
    if exact is not None:
        return exact
    return next((key for key in keys if "temp" in key.lower()
                 and not any(word in key.lower() for word in _NOT_TEMPERATURE_WORDS)), None)


def is_temperature_array(name):
    """True for the name of Elmer thermal's temperature array (see temperature_key())."""
    return temperature_key([name]) is not None


def _read_raw_appended_vtu(path, with_cells=False):
    """Read points + point-data arrays from a VTK XML UnstructuredGrid (.vtu) file
    whose <AppendedData encoding="raw"> block holds literal binary (not base64).

    meshio 5.3.5 (the latest as of writing) always base64-decodes an "appended"
    format DataArray regardless of the declared encoding, so it raises on exactly
    this file shape - confirmed against Elmer 26.2's own Post File writer, which
    uses encoding="raw" by default. ParaView reads these files fine (it's built on
    the full VTK library, not meshio's pure-Python reader), which is why "the file
    looks good in ParaView" but this summary previously showed "n/a" here.

    Only handles what create a hotspot summary needs: the Points array and each
    PointData array, each still shaped format="appended" (Elmer doesn't compress
    or base64-encode its own appended blocks, so no compression/base64 support
    needed here). Raises on anything else - the caller falls back to meshio first,
    and to "no location available" if both fail. with_cells: also the cells
    (connectivity, offsets, VTK types) and the CellData arrays (Elmer: GeometryIds).
    """
    with open(path, "rb") as f:
        raw = f.read()

    marker = raw.index(b"<AppendedData")
    tag_end = raw.index(b">", marker) + 1
    underscore = raw.index(b"_", tag_end)
    # Re-close the header (already-closed elements before <AppendedData> stay as-is;
    # only <AppendedData> itself and the root <VTKFile> are still open at this point)
    # so ElementTree can parse just the structure, ignoring the binary blob entirely.
    header = ET.fromstring(raw[:underscore] + b"</AppendedData></VTKFile>")
    blob = raw[underscore + 1:]

    header_fmt, header_size = _VTU_HEADER_FMT[header.attrib.get("header_type", "UInt32")]

    def read_array(elem):
        offset = int(elem.attrib["offset"])
        n_bytes = struct.unpack_from(header_fmt, blob, offset)[0]
        dtype = _VTU_DTYPE_MAP[elem.attrib["type"]]
        count = n_bytes // np.dtype(dtype).itemsize
        arr = np.frombuffer(blob, dtype=dtype, count=count, offset=offset + header_size)
        num_components = int(elem.attrib.get("NumberOfComponents", "1"))
        return arr.reshape(-1, num_components) if num_components > 1 else arr

    points_elem = header.find(".//Points/DataArray")
    points = read_array(points_elem).reshape(-1, 3)

    point_data = {}
    for data_array in header.findall(".//PointData/DataArray"):
        if data_array.attrib.get("format") == "appended":
            point_data[data_array.attrib["Name"]] = read_array(data_array)

    if not with_cells:
        return points, point_data
    cell_arrays = {e.attrib["Name"]: read_array(e) for e in header.findall(".//Cells/DataArray")}
    cell_data = {e.attrib["Name"]: read_array(e) for e in header.findall(".//CellData/DataArray")
                 if e.attrib.get("format") == "appended"}
    cells = (cell_arrays["connectivity"], cell_arrays["offsets"], cell_arrays["types"])
    return points, point_data, cells, cell_data


def _candidate_dirs(run_path):
    # util_elmer.py writes "Filename = ../thermal_results.dat" and
    # "Post File = ../thermal_results.vtu", which reads as "one level above run_path"
    # -- but Elmer actually resolves both relative to the Mesh DB directory ("mesh"
    # under run_path, per "Mesh DB \"mesh\" \".\"" in the .sif), so "../" cancels back
    # out to run_path itself (confirmed via thermal_results.dat.names: "Metadata for
    # SaveScalars file: mesh/../thermal_results.dat"). run_path is therefore the real
    # location; its parent is kept as a defensive fallback for other Elmer builds/versions.
    run_path = os.path.normpath(run_path)
    return [run_path, os.path.dirname(run_path)]


def find_thermal_dat(run_path):
    """Return the path to thermal_results.dat, or None if it doesn't exist yet."""
    for d in _candidate_dirs(run_path):
        path = os.path.join(d, "thermal_results.dat")
        if os.path.isfile(path):
            return path
    return None


def find_thermal_vtu(run_path):
    """Return the path to the thermal results .vtu file, or None if it doesn't exist yet.

    Elmer's Post File writer appends a timestep suffix (e.g. thermal_results_t0001.vtu)
    even for a single steady-state solve, so this globs rather than matching a fixed name;
    if more than one is found (re-run, or a multi-iteration solve), the most recently
    written one wins.
    """
    matches = []
    for d in _candidate_dirs(run_path):
        matches += glob.glob(os.path.join(d, "thermal_results*.vtu"))
    if not matches:
        return None
    return max(matches, key=os.path.getmtime)


def find_thermal_paraview_file(run_path):
    """Return the best file to hand to ParaView for the thermal results: a .pvtu
    (written when the solve was split across multiple partitions - it's the index
    that ties the per-partition pieces back into one dataset) if one exists, else
    the plain .vtu from find_thermal_vtu(). Use this for launching ParaView, not
    find_thermal_vtu() directly - a .pvtu has no data arrays of its own, so it
    would break read_minmax_temperature()'s parsing if used there instead.
    """
    matches = []
    for d in _candidate_dirs(run_path):
        matches += glob.glob(os.path.join(d, "thermal_results*.pvtu"))
    if matches:
        return max(matches, key=os.path.getmtime)
    return find_thermal_vtu(run_path)


def read_minmax_temperature(run_path):
    """Return (t_min, t_max) from thermal_results.dat, or None if missing/unparsable."""
    path = find_thermal_dat(run_path)
    if path is None:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = [line.strip() for line in f if line.strip()]
        if not lines:
            return None
        # SaveScalars writes one row per solver call; steady-state thermal is a single
        # solve, but take the last line defensively in case Elmer ever appends more.
        values = [float(v) for v in lines[-1].split()]
        if len(values) < 2:
            return None
        # Column order is fixed by our own .sif generation: Operator 1 = min, Operator 2 = max.
        return values[0], values[1]
    except (OSError, ValueError):
        return None


def find_max_temperature_location(run_path):
    """Return (x, y, z) in um of the mesh node with the highest temperature, or None
    if the thermal results .vtu doesn't exist yet or can't be read/parsed.
    """
    path = find_thermal_vtu(run_path)
    if path is None:
        return None
    try:
        try:
            mesh = meshio.read(path)
            points, point_data = mesh.points, mesh.point_data
        except Exception:
            # meshio 5.3.5 always base64-decodes an "appended" DataArray regardless of
            # the declared encoding, so it raises on Elmer's own encoding="raw" Post
            # File output (confirmed: ParaView reads these files fine via full VTK -
            # this isn't a corrupt/half-written file). Fall back to a narrow raw-vtu
            # reader for exactly this case before giving up.
            points, point_data = _read_raw_appended_vtu(path)
        temp_key = temperature_key(point_data)
        if temp_key is None:
            return None
        temperature = point_data[temp_key]
        max_index = temperature.argmax()
        x, y, z = points[max_index]
        return x * _METERS_TO_UM, y * _METERS_TO_UM, z * _METERS_TO_UM
    except Exception:
        # Any read/parse failure (unsupported VTU variant, half-written file while a
        # simulation is still running, etc.) should never block the min/max summary.
        return None


_SOURCE_TABLE_HEADERS = ["Type", "GDS Layer", "Target Layer", "Value"]


def format_source_table(rows):
    """Format (type, gds_layer, target_layer, value) string rows into an aligned table,
    same layout style as palace_results.py's AMR results table. The caller decides row
    order (heat sources first, then constant-temperature boundaries, per setupThermal.py).
    """
    headers = _SOURCE_TABLE_HEADERS
    widths = [max(len(headers[i]), *(len(r[i]) for r in rows)) for i in range(len(headers))]

    def fmt_row(cells):
        return " | ".join(
            cell.rjust(widths[i]) if i == len(cells) - 1 else cell.ljust(widths[i])
            for i, cell in enumerate(cells)
        )

    lines = [fmt_row(headers), "-+-".join("-" * w for w in widths)]
    lines += [fmt_row(row) for row in rows]
    return lines


def _temperature_text(value_k, unit, digits):
    """An absolute temperature (kelvin) as text in unit, "C" or "K"."""
    if unit == "C":
        return f"{value_k - 273.15:.{digits}f} \u00b0C"
    return f"{value_k:.{digits}f} K"


def build_thermal_summary(run_path, source_lines=None, unit="K"):
    """Return a formatted multi-line summary of Elmer thermal results found relative
    to run_path (the case.sif working directory), or an explanatory message if
    nothing is there yet.

    source_lines, if given, is a list of pre-formatted strings describing the model's
    heat sources / constant-temperature boundaries (e.g. str(heatsource_instance)) --
    this module only knows about Elmer's output files, not the GUI's in-memory model,
    so the caller supplies these rather than this module importing simulation_setup.
    """
    minmax = read_minmax_temperature(run_path)
    if minmax is None:
        return (f"No thermal results found yet (expected thermal_results.dat under {run_path}) "
                 "-- has the simulation finished?")
    t_min, t_max = minmax

    location = find_max_temperature_location(run_path)
    if location is not None:
        x, y, z = location
        location_line = f"Hotspot location  : x={x:.3f} um  y={y:.3f} um  z={z:.3f} um"
    else:
        location_line = "Hotspot location  : n/a (see thermal_results.vtu)"

    lines = ["=== Thermal results ==="]
    if source_lines:
        lines.extend(source_lines)
        lines.append("-" * 40)
    lines += [
        f"Min temperature   : {_temperature_text(t_min, unit, 2)}",
        f"Max temperature   : {_temperature_text(t_max, unit, 2)}",
        location_line,
    ]
    lines += format_heatflow(read_heatflow(run_path))
    lines.append("=" * 40)
    return "\n".join(lines)


# ---------- heat flow per constant-temperature boundary (gds2palace 0.13.0 and newer) ----------

_HEATFLOW_COLUMN_PREFIX = "over bc heatflow_"


def read_heatflow(run_path):
    """[(boundary name, heat flow out of the model in W)] from thermal_heatflow.dat, one entry per
    constant-temperature boundary (e.g. "constanttemp_202"), or None if the file is missing (still running, or a
    model from gds2palace before 0.13.0). Elmer writes heat leaving the model as a negative number; here it is
    positive."""
    for d in _candidate_dirs(run_path):
        path = os.path.join(d, "thermal_heatflow.dat")
        if os.path.isfile(path):
            break
    else:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            rows = [line.split() for line in f if line.strip()]
        values = [float(v) for v in rows[-1]] if rows else []
        names = []
        with open(path + ".names", "r", encoding="utf-8") as f:
            for line in f:
                if _HEATFLOW_COLUMN_PREFIX in line:
                    names.append(line.split(_HEATFLOW_COLUMN_PREFIX, 1)[1].split()[0])
    except (OSError, ValueError, IndexError):
        return None
    if not values or len(names) != len(values):
        return None
    return [(name, -value) for name, value in zip(names, values)]


def format_heatflow(heatflow):
    """Summary lines for read_heatflow()'s result (none for None). The shares are of the sum of all heat flows,
    which is the input power."""
    if not heatflow:
        return []
    total = sum(heat for _, heat in heatflow)
    lines = ["Heat flow out of the model per constant-temperature boundary:"]
    for name, heat in heatflow:
        label = f"GDS layer {name[len(_CONSTTEMP_PREFIX):]}" if name.startswith(_CONSTTEMP_PREFIX) else name
        share = f"  ({100 * heat / total:.1f} %)" if total else ""
        lines.append(f"  {label:<16}: {heat:.4g} W{share}")
    lines.append(f"  {'Total':<16}: {total:.4g} W (= input power)")
    lines.append("  Negative: heat flows into the model. The total equals the input power on any mesh,")
    lines.append("  so it shows where the heat goes, not how accurate the mesh is.")
    return lines


# ---------- temperature per heat source / device ----------

_VTK_TETRAHEDRA = (10, 24)      # linear and quadratic tetrahedron; the volume comes from the 4 corner nodes
_VTK_WEDGES = (13, 26)          # linear and quadratic prism (gds2palace thermal_mesh='extruded'): 6 corner nodes
# a prism (corners 0-2 at the bottom, 3-5 above them) is the union of these three tetrahedra
_WEDGE_AS_TETRAHEDRA = np.array([[0, 1, 2, 3], [1, 2, 3, 4], [2, 3, 4, 5]])
_SOURCE_PREFIX = "source_"      # gds2palace names the body of a heat source source_<GDS layer>
_CONSTTEMP_PREFIX = "constanttemp_"     # ... and a constant-temperature boundary constanttemp_<GDS layer>


def read_body_names(run_path):
    """{body id: name} from the Elmer mesh's mesh.names (its bodies section), or {} if there is none."""
    path = os.path.join(run_path, "mesh", "mesh.names")
    names, in_bodies = {}, False
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("!"):
                    in_bodies = "bodies" in line
                elif in_bodies and line.startswith("$") and "=" in line:
                    name, value = line[1:].split("=")
                    names[int(value)] = name.strip()
    except (OSError, ValueError):
        return {}
    return names


def read_source_devices(run_path):
    """{heat source body name: (device type, target layer)} from gds2palace's thermal_sources.json in run_path, which
    every thermal run of a newer gds2palace writes; the device type is "" for a heat source that is not a device of the
    thermal map. {} if there is no such file."""
    try:
        with open(os.path.join(run_path, "thermal_sources.json"), encoding="utf-8") as f:
            sources = json.load(f).get("sources", [])
        return {s["body"]: (s.get("pcell") or "", s.get("target_layer") or "") for s in sources
                if isinstance(s, dict) and s.get("body")}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def _as_tetrahedra(corners, body, nodes):
    """corner node indices (n x 4) and body ids of volume cells with `nodes` corners: tetrahedra as they are, prisms
    split into three tetrahedra each"""
    if nodes == 4:
        return corners[:, :4], body
    return (corners[:, :6][:, _WEDGE_AS_TETRAHEDRA].reshape(-1, 4),
            np.repeat(np.asarray(body).ravel(), len(_WEDGE_AS_TETRAHEDRA)))


def _tetrahedra(path):
    """(points, temperature per point, corner node indices per tetrahedron (n x 4), body id per tetrahedron) of
    an Elmer result .vtu. Elmer's file also holds the boundary elements; only the tetrahedra are volume. A mesh of
    prisms (gds2palace's extruded thermal mesh) comes back as tetrahedra, three per prism."""
    try:
        mesh = meshio.read(path)
        points, point_data = mesh.points, mesh.point_data
        corner_count = {"tetra": 4, "tetra10": 4, "wedge": 6, "wedge15": 6}
        blocks = [_as_tetrahedra(block.data, np.asarray(ids).ravel(), corner_count[block.type])
                  for block, ids in zip(mesh.cells, mesh.cell_data.get("GeometryIds", []))
                  if block.type in corner_count]
        corners = np.vstack([b for b, _ in blocks]) if blocks else np.zeros((0, 4), int)
        body = np.concatenate([i for _, i in blocks]) if blocks else np.zeros(0, int)
    except Exception:
        # Elmer's raw appended .vtu, which meshio cannot read (see _read_raw_appended_vtu)
        points, point_data, (connectivity, offsets, types), cell_data = _read_raw_appended_vtu(path, with_cells=True)
        starts = np.concatenate(([0], offsets[:-1]))
        parts = []
        for vtk_types, nodes in ((_VTK_TETRAHEDRA, 4), (_VTK_WEDGES, 6)):
            cells = np.isin(types, vtk_types)
            if cells.any():
                parts.append(_as_tetrahedra(connectivity[starts[cells][:, None] + np.arange(nodes)],
                                            cell_data["GeometryIds"][cells], nodes))
        corners = np.vstack([c for c, _ in parts]) if parts else np.zeros((0, 4), int)
        body = np.concatenate([b for _, b in parts]) if parts else np.zeros(0, int)
    temp_key = temperature_key(point_data)
    if temp_key is None:
        raise KeyError("no temperature array in " + path)
    return np.asarray(points), np.asarray(point_data[temp_key]).ravel(), corners, np.asarray(body)


def source_temperatures(run_path):
    """{GDS layer of a heat source: (mean, max) temperature in K} from the Elmer result in run_path: the mean is
    the volume-weighted average over the heat source body, the max its hottest node. {} if there is no result."""
    path = find_thermal_vtu(run_path)
    names = read_body_names(run_path)
    if path is None or not names:
        return {}
    points, temperature, corners, body = _tetrahedra(path)
    result = {}
    for body_id, name in names.items():
        if not name.startswith(_SOURCE_PREFIX):
            continue
        tets = corners[body == body_id]
        if len(tets) == 0:
            continue
        p = points[tets]
        volume = np.abs(np.einsum("ij,ij->i", p[:, 1] - p[:, 0], np.cross(p[:, 2] - p[:, 0], p[:, 3] - p[:, 0]))) / 6
        t_cell = temperature[tets].mean(axis=1)
        result[int(name[len(_SOURCE_PREFIX):])] = (float((t_cell * volume).sum() / volume.sum()),
                                                   float(temperature[np.unique(tets)].max()))
    return result


def read_thermal_map(path):
    """The thermal export's map (<layout>_thermalmap.json, with the instance names), or None."""
    if _thermal_devices is not None:
        # gds2palace's reader, the one that builds the model: it also refuses a map of a newer format
        try:
            return _thermal_devices.util_thermal_map.read_thermal_map(path)
        except (ValueError, TypeError):
            return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, TypeError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("sources"), list) else None


def thermal_map_problem(path):
    """Why read_thermal_map(path) gives None, as a text for the user, or None if the map can be read. A map that this
    gds2palace refuses for its format (an assembly of dies needs gds2palace 0.16.0) says to update gds2palace."""
    if not path or not os.path.isfile(path) or read_thermal_map(path) is not None:
        return None
    if _thermal_devices is None:
        return f"{os.path.basename(path)} is not a thermal map"
    try:
        _thermal_devices.util_thermal_map.read_thermal_map(path)
    except (ValueError, TypeError) as e:
        text = str(e).replace(path, os.path.basename(path))
        if "reads up to" in text:
            text += ": update gds2palace (pip install -U gds2palace)"
        return text
    return None


def _vtu_device_temperatures(run_path, thermal, thermal_map=None):
    """device_temperatures from the .vtu: for a model built by a gds2palace without thermal_sources.json. Reads one
    file, so with MPI one partition only."""
    temperatures = source_temperatures(run_path)
    if not temperatures:
        return [], None
    fixed = [float(t["temp"]) for t in thermal if t.get("type") == "constanttemp" and t.get("temp") is not None]
    t_ref = min(fixed) if fixed else None
    power = {int(t["source_layernum"]): t.get("power") for t in thermal if t.get("type") == "source"}
    devices = {s.get("layer"): s for s in (thermal_map or {}).get("sources", [])}
    rows = []
    for layer in sorted(temperatures):
        t_mean, t_max = temperatures[layer]
        device = devices.get(layer, {})
        rows.append({"layer": layer, "instance": device.get("instance") or "", "device": device.get("device", ""),
                     "pcell": device.get("pcell", ""), "power_W": power.get(layer), "T_mean_K": t_mean,
                     "T_max_K": t_max, "dT_mean_K": None if t_ref is None else t_mean - t_ref,
                     "dT_max_K": None if t_ref is None else t_max - t_ref,
                     # a detailed heat source: the device's temperature is the heat source's own
                     "method": "detailed", "T_device_mean_K": t_mean, "T_device_max_K": t_max,
                     "dT_device_mean_K": None if t_ref is None else t_mean - t_ref,
                     "dT_device_max_K": None if t_ref is None else t_max - t_ref,
                     "R_corr_mean_K_per_W": None, "R_corr_max_K_per_W": None, "note": ""})
    return rows, t_ref


def has_device_results(run_path):
    """True if the run folder has gds2palace's record of the heat sources and Elmer's temperature per heat source
    (models built by a gds2palace with util_thermal_devices)."""
    return DEVICE_RESULTS and all(os.path.isfile(os.path.join(run_path, name)) for name in
                                  (_thermal_devices.SOURCES_FILE, _thermal_devices.SOURCES_DAT))


def device_results(run_path, thermal, thermal_map=None):
    """(rows, reference temperature, messages) per heat source of the Elmer result in run_path.

    From gds2palace's results function (util_thermal_devices.device_temperatures) when the run folder has its files:
    the temperatures of the whole heat source also with MPI, the device temperature of coarse device models and the
    messages that go with them; the device names then come from the thermal map the model was built with. Otherwise
    from the .vtu, with thermal (the model's heat sources and constant temperatures as dicts with type, source_layernum,
    power or temp, as in a .tsimcfg) and thermal_map (the thermal export's map, for the instance names, or None).

    A row has the keys of TEMPERATURE_COLUMNS: instance, device, pcell, layer, power_W, T_mean_K, T_max_K, dT_mean_K,
    dT_max_K (the heat source's volume-weighted mean and hottest node; dT relative to the reference temperature, the
    lowest constant temperature of the model), method ('detailed' or 'coarse'), T_device_mean_K, T_device_max_K,
    dT_device_mean_K, dT_device_max_K, R_corr_mean_K_per_W, R_corr_max_K_per_W, note (None where there is no
    value). Raises ValueError if gds2palace's files can't be read."""
    if has_device_results(run_path):
        rows, messages, t_ref = _thermal_devices.device_temperatures(run_path)
        return rows, t_ref, messages
    rows, t_ref = _vtu_device_temperatures(run_path, thermal, thermal_map)
    return rows, t_ref, []


def device_temperatures(run_path, thermal, thermal_map=None):
    """(rows, reference temperature) of device_results, without its messages."""
    rows, t_ref, _ = device_results(run_path, thermal, thermal_map)
    return rows, t_ref


TEMPERATURE_COLUMNS = ["instance", "device", "pcell", "layer", "power_W", "T_mean_K", "T_max_K", "dT_mean_K",
                       "dT_max_K", "method", "T_device_mean_K", "T_device_max_K", "dT_device_mean_K",
                       "dT_device_max_K", "R_corr_mean_K_per_W", "R_corr_max_K_per_W", "note"]


def write_temperatures_csv(path, rows, t_ref, messages=()):
    """Write the rows of device_results() as CSV, after comment lines that say what the columns mean and the
    messages."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write("# Temperature per heat source from the Elmer thermal result. T_mean: volume-weighted average over "
                "the heat source, T_max: its hottest mesh node.\n")
        if t_ref is not None:
            f.write(f"# dT: relative to {t_ref:g} K, the lowest constant temperature of the model (for a circuit "
                    "simulator's temperature rise per instance, e.g. trise / dtemp).\n")
        else:
            f.write("# dT: none, the model has no constant temperature.\n")
        f.write("# T_device: the device's temperature. method coarse: its footprint's plus the device correction "
                "R_corr (K/W at the reference conditions of the device data); detailed: the heat source's own.\n")
        for line in messages:
            f.write("# " + line + "\n")
        writer = csv.writer(f)
        writer.writerow(TEMPERATURE_COLUMNS)
        for row in rows:
            writer.writerow(["" if row.get(k) is None else f"{row[k]:.6g}" if isinstance(row[k], float) else row[k]
                             for k in TEMPERATURE_COLUMNS])


def format_temperature_table(rows, unit="K"):
    """The rows of device_results() as aligned text lines for the log. With coarse device models also the device
    temperature and the notes. Temperatures in unit ("C" or "K"); the rises dT always in K."""
    coarse = any(row.get("method") == "coarse" for row in rows)
    headers = ["Instance", "Layer", "Power", "T mean", "T max", "dT mean", "dT max"]
    if coarse:
        headers += ["Method", "Device T mean", "Device T max", "Note"]

    def temperature(value):
        return "n/a" if value is None else _temperature_text(value, unit, 1)

    def kelvin(value):      # a rise
        return "n/a" if value is None else f"{value:.1f} K"

    table = []
    for row in rows:
        cells = [row["instance"] or row["device"] or "-", str(row["layer"]),
                 "n/a" if row["power_W"] is None else f"{row['power_W']:g} W", temperature(row["T_mean_K"]),
                 temperature(row["T_max_K"]), kelvin(row["dT_mean_K"]), kelvin(row["dT_max_K"])]
        if coarse:
            cells += [row.get("method") or "", temperature(row.get("T_device_mean_K")),
                      temperature(row.get("T_device_max_K")), row.get("note") or ""]
        table.append(cells)
    widths = [max(len(headers[i]), *(len(r[i]) for r in table)) for i in range(len(headers))]
    left = {0, len(headers) - 1} if coarse else {0}

    def fmt_row(cells):
        return " | ".join(cell.ljust(widths[i]) if i in left else cell.rjust(widths[i])
                          for i, cell in enumerate(cells)).rstrip()

    return [fmt_row(headers), "-+-".join("-" * w for w in widths)] + [fmt_row(r) for r in table]


def temperatures_from_tsimcfg(tsimcfg_path):
    """(rows, reference temperature, csv path written, messages) for a setupThermal model: its Elmer result in
    <sim_path>/elmer_model/<model>_data, the instance names from the thermal map next to its GDS file; writes
    <sim_path>/<model>_temperatures.csv. Raises ValueError if the file is not a setupThermal model or there is no
    result yet."""
    try:
        with open(tsimcfg_path, encoding="utf-8") as f:
            config = json.load(f)
        values = config["saved_values"]
        sim_path, basename = values["sim_path"], values["model_basename"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ValueError(f"{tsimcfg_path} is not a setupThermal model with a model folder and name: {e}")
    # relative paths are relative to the .tsimcfg's folder, as setupThermal reads them, so that this runs from
    # anywhere; no model folder means the GDS file's folder, as in setupThermal
    folder = os.path.dirname(os.path.abspath(tsimcfg_path))
    gds = values.get("GdsFile") or ""
    if gds:
        gds = os.path.normpath(join_path(folder, gds.replace("\\", "/")))
    sim_path = os.path.normpath(join_path(folder, sim_path.replace("\\", "/"))) if sim_path else \
        (os.path.dirname(gds) if gds else folder)
    run_path = os.path.join(sim_path, "elmer_model", basename + "_data")
    thermal_map = read_thermal_map(os.path.splitext(gds)[0] + "_thermalmap.json") if gds else None
    rows, t_ref, messages = device_results(run_path, config.get("thermal", []), thermal_map)
    if not rows:
        raise ValueError(f"no thermal result with heat sources in {run_path}: has the simulation run?")
    csv_path = os.path.join(sim_path, basename + "_temperatures.csv")
    write_temperatures_csv(csv_path, rows, t_ref, messages)
    return rows, t_ref, csv_path, messages


def main(argv=None):
    """python -m setupEM.thermal_results <model>.tsimcfg: temperature per heat source, also as a CSV file."""
    import argparse
    if __package__ in (None, ""):
        from cli_common import add_version_argument
    else:
        from .cli_common import add_version_argument
    parser = argparse.ArgumentParser(
        prog="python -m setupEM.thermal_results",
        description="Writes the temperature per heat source of the model's Elmer result to <model>_temperatures.csv "
                    "next to the model script, with the instance names of the thermal export. "
                    "Exit code 0 written, 1 not written (the reason on stderr), 2 wrong arguments.")
    parser.add_argument("tsimcfg", help="<model>.tsimcfg of a setupThermal model that has been simulated")
    add_version_argument(parser)
    args = parser.parse_args(argv)
    try:
        rows, t_ref, csv_path, messages = temperatures_from_tsimcfg(args.tsimcfg)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print("\n".join(format_temperature_table(rows)))
    for line in messages:
        print(line)
    print(f"\nwritten: {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
