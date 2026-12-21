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


import sys, json, os, pathlib, ast, webbrowser, argparse, math
import numpy as np
import importlib.metadata
import requests
from scipy.interpolate import interp1d
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QLineEdit,QComboBox,QTableWidget,QHeaderView,
    QPushButton, QFileDialog, QTabWidget, QMessageBox, QGroupBox,
    QCheckBox, QAbstractItemView,QStyleFactory,QTableWidgetItem, QPlainTextEdit, QDialog,
    QDialogButtonBox,
    )
from PySide6.QtGui import QAction, QColor, QTextCharFormat, QFont, QSyntaxHighlighter, QPainter, QPen, QActionGroup, QLinearGradient
from PySide6.QtCore import Qt, QRegularExpression, QProcess, QProcessEnvironment, QRect, QStandardPaths


# Local dev: if the gds2palace_ihp_sg13g2 fork is checked out as a sibling repo next to
# this one (.../setupEM and .../gds2palace_ihp_sg13g2 sharing a parent directory), prefer
# its workflow/gds2palace over any pip-installed gds2palace, so local fork changes are
# picked up without a separate editable install. No-op (falls through to the installed
# module) if that sibling checkout isn't present.
_dev_gds2palace_dir = os.path.abspath(os.path.join(
    os.path.dirname(__file__), '..', '..', '..', 'gds2palace_ihp_sg13g2', 'workflow'))
if os.path.isdir(os.path.join(_dev_gds2palace_dir, 'gds2palace')):
    sys.path.insert(0, _dev_gds2palace_dir)
from gds2palace import *
try:
    from gds2palace import util_thermal_map as thermal_map   # powers through a thermal export's map (Load powers)
except ImportError:     # an older gds2palace
    thermal_map = None
try:
    from gds2palace import util_thermal_devices as thermal_devices   # coarse device models (device_heat_sources)
except ImportError:     # an older gds2palace
    thermal_devices = None
COARSE_DEVICE_MODELS = thermal_map is not None and thermal_devices is not None and \
    hasattr(thermal_devices, "plan_sources")
COARSE_MESH_SIZE = 2.0      # µm: the largest mesh size at a footprint that the device data cover (mesh_factor max_h_um)

# shared building blocks used by both setupEM.py and setupThermal.py
# __package__ is None/"" when this file is run directly (e.g. `python setupThermal.py`)
# rather than imported as part of the setupEM package, so relative import fails.
if __package__ in (None, ""):
    from setup_common import (
        TEMPERATURE_UNITS, TEMPERATURE_UNIT_PREFERENCE, temperature_unit_label, format_temperature, unit_to_kelvin,
        convert_temperature_text,
        MERGE_POLYGON_SIZE_DEFAULT,
        stackup_gds_layer_numbers, EDIT_STYLE_OPTIONAL, EDIT_STYLE_REQUIRED, COMBO_STYLE_REQUIRED, COMBO_STYLE_OPTIONAL,
        FileDropLineEdit, FileInputTab, PythonHighlighter, CodeEditor,
        VectorWidget, PopUpWindow, CreateModelTabBase, MainWindowBase, RefinedCellsizeOverrideDialog,
        MarginSidesDialog, margin_from_saved, margin_to_saved,
        next_available_source_layer, update_missing_layer_column, ensure_table_rows,
        get_preference, get_preference_bool, set_preference, clear_preferences,
        find_paraview_exe, MODEL_KIND_THERMAL,
        protected_script_message,
    )
    from thermal_results import build_thermal_summary, format_source_table, find_thermal_paraview_file, \
        device_results, format_temperature_table, read_thermal_map, write_temperatures_csv, read_minmax_temperature, \
        thermal_map_problem
    from script_model import ScriptModel
    from cli_common import add_version_argument, start_file_errors
    from script_writer import thermal_script_text, THERMAL_HEAT_FLUX_OUTPUT
else:
    from .setup_common import (
        TEMPERATURE_UNITS, TEMPERATURE_UNIT_PREFERENCE, temperature_unit_label, format_temperature, unit_to_kelvin,
        convert_temperature_text,
        MERGE_POLYGON_SIZE_DEFAULT,
        stackup_gds_layer_numbers, EDIT_STYLE_OPTIONAL, EDIT_STYLE_REQUIRED, COMBO_STYLE_REQUIRED, COMBO_STYLE_OPTIONAL,
        FileDropLineEdit, FileInputTab, PythonHighlighter, CodeEditor,
        VectorWidget, PopUpWindow, CreateModelTabBase, MainWindowBase, RefinedCellsizeOverrideDialog,
        MarginSidesDialog, margin_from_saved, margin_to_saved,
        next_available_source_layer, update_missing_layer_column, ensure_table_rows,
        get_preference, get_preference_bool, set_preference, clear_preferences,
        find_paraview_exe, MODEL_KIND_THERMAL,
        protected_script_message,
    )
    from .thermal_results import build_thermal_summary, format_source_table, find_thermal_paraview_file, \
        device_results, format_temperature_table, read_thermal_map, write_temperatures_csv, read_minmax_temperature, \
        thermal_map_problem
    from .script_model import ScriptModel
    from .cli_common import add_version_argument, start_file_errors
    from .script_writer import thermal_script_text, THERMAL_HEAT_FLUX_OUTPUT


'''
Ubuntu 24.04 Notice:

Error message:
qt.qpa.plugin: From 6.5.0, xcb-cursor0 or libxcb-cursor0 is needed to load the Qt xcb platform plugin. qt.qpa.plugin: Could not load the Qt platform plugin "xcb" in "" even though it was found.

Solution:
sudo apt update
sudo apt install libxcb-cursor0 libxcb-xinerama0 libxcb-xkb1 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 libxcb-render0 libxcb-shape0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0 libxcb-xinput0 libxcb-xv0 libxcb-util1 libxkbcommon-x11-0

'''


CONFIG_SUFFIX = "tsimcfg"  # file suffix for native config file used here
APP_NAME = "setupThermal" # name of this application


saved_values = {} # dictionary of user input in this application
thermal_objects = simulation_setup.all_thermal_objects() # store thermal sources and thermal boundaries


def thermal_objects_to_struct (thermal_objects):
    # convert thermal object (source, const temp boundary) to a strcuture that can be serialized to JSON output
    all_thermal_objects_list = []
    for object in thermal_objects.objects:
        to = {}
        to['source_layernum'] = object.source_layernum
        to['target_layername'] = object.target_layername
        to['type'] = object.type
        if isinstance(object, simulation_setup.heatsource):
            to['power'] = object.power
        if isinstance(object, simulation_setup.constanttemp):
            to['temp'] = object.temp
        all_thermal_objects_list.append(to)
    return all_thermal_objects_list



# ---------- OTHER TABS ----------

class PortsTab(QWidget):
    def __init__(self, MainWindow):
        super().__init__()

        self.MainWindow = MainWindow # parent = MainWindow
        self.main_layout = QVBoxLayout()


        self.top_group = QGroupBox("Thermal object settings")
        self.top_layout = QVBoxLayout()

        self.bottom_group = QGroupBox("Thermal object overview")
        self.bottom_layout = QVBoxLayout()


        # objects list is bottom group

        self.thermalobjectslist = QTableWidget()
        self.thermalobjectslist.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.thermalobjectslist.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.thermalobjectslist.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.bottom_layout.addWidget(self.thermalobjectslist)

        # temperatures are shown and typed in the unit of File > Preferences; the thermal objects, the settings file
        # and the script stay in kelvin (save_values() and update_thermalobjects_from_*() convert)
        self.temperature_unit = MainWindow.temperature_unit()
        self.thermalobjectslist.setColumnCount(6)
        self.thermalobjectslist.setHorizontalHeaderLabels(["GDSII layer", "Target layer", "Thermal object type", "Power (W)",
                                                           self._temperature_header(), ""])
        header = self.thermalobjectslist.horizontalHeader()
        for col in range(self.thermalobjectslist.columnCount()-1):
            header.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        header.setStretchLastSection(True)

        self.thermalobjectslist.setRowCount(32)
        self.thermalobjectslist.selectRow(0)

        # powers per device from a circuit simulation, through the map of a thermal export (KLayout EM Export)
        self.powers_layout = QHBoxLayout()
        self.powers_layout.addStretch()
        self.load_powers_button = QPushButton(text="Load powers...")
        self.load_powers_button.setToolTip(
            "Set the powers of the heat sources from a file of your circuit simulation (instance name, power in W), "
            "through the <layout>_thermalmap.json of a thermal export from KLayout")
        self.load_powers_button.clicked.connect(self.load_powers)
        if thermal_map is None:
            self.load_powers_button.setEnabled(False)
            self.load_powers_button.setToolTip("Needs a newer gds2palace (with util_thermal_map)")
        self.powers_layout.addWidget(self.load_powers_button)
        self.bottom_layout.addLayout(self.powers_layout)


        # details is top group
        self.details_layout = QVBoxLayout()

        left_label_width = 230

        self.sourcelayer_layout =  QHBoxLayout()
        label = QLabel("Geometry on layer number")
        self.sourcelayer_layout.addWidget(label)
        label.setFixedWidth(left_label_width)
        # no hardcoded "201" default - selectRow(0) below fires before the
        # itemSelectionChanged connection even exists, so this would otherwise
        # sit unrefreshed (looking like a real suggestion) until the user
        # happens to select a different row and back; update_layers() below
        # recomputes it for real once a GDS file is actually loaded
        self.sourcelayer_edit = QLineEdit("")
        self.sourcelayer_edit.setFixedWidth(80)
        self.sourcelayer_edit.setStyleSheet(EDIT_STYLE_REQUIRED)
        self.sourcelayer_layout.addWidget(self.sourcelayer_edit)
        label = QLabel(" in GDSII file")
        self.sourcelayer_layout.addWidget(label)
        self.sourcelayer_layout.addStretch()
        self.details_layout.addLayout(self.sourcelayer_layout)

        self.targetlayer_layout =  QHBoxLayout()
        self.target_label = QLabel("Target layer for thermal object")
        self.targetlayer_layout.addWidget(self.target_label)
        self.target_label.setFixedWidth(left_label_width)
        self.target_box = QComboBox()
        self.target_box.setFixedWidth(150)
        self.target_box.setStyleSheet(COMBO_STYLE_REQUIRED)
        self.target_box.addItems(["XML stackup missing"])
        self.target_box.setPlaceholderText("choose...")     # a boundary from a thermal export has no target yet
        self.targetlayer_layout.addWidget(self.target_box)

        self.targetlayer_layout.addStretch()
        self.details_layout.addLayout(self.targetlayer_layout)


        self.thermaltype =  QHBoxLayout()
        label = QLabel("Thermal source or const temp?")
        self.thermaltype.addWidget(label)
        label.setFixedWidth(left_label_width)
        self.thermaltype_box = QComboBox()
        self.thermaltype_box.setFixedWidth(150)
        self.thermaltype_box.setStyleSheet(COMBO_STYLE_REQUIRED)
        self.thermaltype_box.addItems(["source", "constanttemp"])
        self.thermaltype.addWidget(self.thermaltype_box)
        label = QLabel(" (Models need both!)")
        self.thermaltype.addWidget(label)
        self.thermaltype.addStretch()
        self.details_layout.addLayout(self.thermaltype)


        self.power_layout =  QHBoxLayout()
        label = QLabel("Thermal power source (W)")
        self.power_layout.addWidget(label)
        label.setFixedWidth(left_label_width)
        self.power_edit = QLineEdit("0.01")
        self.power_edit.setFixedWidth(80)
        self.power_edit.setStyleSheet(EDIT_STYLE_REQUIRED)
        self.power_layout.addWidget(self.power_edit)
        self.power_layout.addStretch()
        self.details_layout.addLayout(self.power_layout)

        self.temp_layout =  QHBoxLayout()
        self.temp_label = QLabel(self._temperature_field_label())
        self.temp_layout.addWidget(self.temp_label)
        self.temp_label.setFixedWidth(left_label_width)
        self.temp_edit = QLineEdit(format_temperature(300, self.temperature_unit))
        self.temp_edit.setFixedWidth(80)
        self.temp_edit.setStyleSheet(EDIT_STYLE_REQUIRED)
        self.temp_layout.addWidget(self.temp_edit)
        self.temp_layout.addStretch()
        self.details_layout.addLayout(self.temp_layout)

        self.buttons_layout = QHBoxLayout()

        button_width = 100

        self.apply_button = QPushButton(text="Apply ↓")
        self.buttons_layout.addWidget(self.apply_button)
        self.buttons_layout.setAlignment(Qt.AlignRight)
        self.apply_button.setFixedWidth(button_width)
        self.apply_button.clicked.connect(self.apply_port_values_to_table)
        # Return in a text field of the form applies it, like the button. Not the combo boxes (Return there also
        # confirms an open list), and not on focus loss (a click on another row would write into the old one).
        self.apply_button.setToolTip("Write these settings into the selected row. Return in a text field does the same.")
        for edit in (self.sourcelayer_edit, self.power_edit, self.temp_edit):
            edit.returnPressed.connect(self.apply_from_return)

        self.remove_button = QPushButton(text="Remove")
        self.buttons_layout.addWidget(self.remove_button)
        self.remove_button.setFixedWidth(button_width)
        self.remove_button.clicked.connect(self.remove_port_values_from_table)

        self.details_layout.addLayout(self.buttons_layout)

        self.top_layout.addLayout(self.details_layout)

        self.bottom_group.setLayout(self.bottom_layout)
        self.top_group.setLayout(self.top_layout)

        self.main_layout.addWidget(self.top_group)
        self.main_layout.addSpacing(20)

        self.main_layout.addWidget(self.bottom_group)
        self.setLayout(self.main_layout)

        # utility
        def set_layout_enabled(layout, enabled):
            for i in range(layout.count()):
                item = layout.itemAt(i)

                if item.widget():
                    item.widget().setEnabled(enabled)
                elif item.layout():
                    set_layout_enabled(item.layout(), enabled)


        # callback when direction changed, so that we can show/hide layer choices
        def on_thermaltype_changed(text):
            is_source = "SOURCE" in text.upper()
            set_layout_enabled(self.power_layout, is_source)
            set_layout_enabled(self.temp_layout, not is_source)


        self.thermaltype_box.currentTextChanged.connect(on_thermaltype_changed)
        self.thermaltype_box.setCurrentIndex(1)
        self.thermaltype_box.setCurrentIndex(0)

        # set this AFTER apply_port_values_to_table(), not earlier!
        self.thermalobjectslist.itemSelectionChanged.connect(self.portslist_selection_changed)


    def apply_from_return(self):
        """Return in a text field of the form: apply, or say why nothing happens."""
        if not self.thermalobjectslist.selectedIndexes():
            self.MainWindow.statusBar().showMessage("Select a row in the table first, then Apply.", 5000)
            return
        self.apply_port_values_to_table()


    # callback when applying changes to the selected port
    def apply_port_values_to_table(self):
        selected_indexes = self.thermalobjectslist.selectedIndexes()
        if selected_indexes:
            selected_row = selected_indexes[0].row()  # row of the first selected cell
            # "GDSII layer", "Target layer", "Thermal object type", "Power (W)", "Const. Temp (K)"

            if "SOURCE" in self.thermaltype_box.currentText().upper():
                thermaltype = "source"
                power = self.power_edit.text()
                temp  = ""
            else:
                thermaltype = "constanttemp"
                power = ""
                temp  = self.temp_edit.text()

            data = [self.sourcelayer_edit.text(),
                    self.target_box.currentText(),
                    thermaltype,
                    power,
                    temp]

            for col, value in enumerate(data):
                self.thermalobjectslist.setItem(selected_row, col, QTableWidgetItem(str(value)))
            ensure_table_rows(self.thermalobjectslist, selected_row + 1)     # empty rows below for the next objects

            self.refresh_missing_layer_annotations()


    # callback when applying changes to the selected port
    def get_port_values_from_table(self):
        selected_indexes = self.thermalobjectslist.selectedIndexes()
        if selected_indexes:
            selected_row = selected_indexes[0].row()  # row of the first selected cell
             # "GDSII layer", "Target layer", "Thermal object type", "Power (W)", "Const. Temp (K)"

            def safe_get_for_lineedit (index, target, default):
                item =  self.thermalobjectslist.item(selected_row, index)
                if item is None:
                    itemvalue = default
                else:
                    itemvalue = item.text()
                target.setText(itemvalue)

            def safe_get_for_combobox (index, target, default):
                item =  self.thermalobjectslist.item(selected_row, index)
                if item is None:
                    index = default
                else:
                    index = target.findText(item.text())
                    if not index >= 0:
                        index = default
                target.setCurrentIndex(index)

            safe_get_for_lineedit(0,self.sourcelayer_edit,"")
            safe_get_for_combobox(1,self.target_box,0)
            target = self.thermalobjectslist.item(selected_row, 1)
            if target is not None and target.text() == "":
                self.target_box.setCurrentIndex(-1)     # not chosen yet: shown as such, not as the first layer
            safe_get_for_combobox(2,self.thermaltype_box,2)
            safe_get_for_lineedit(3,self.power_edit,"50")
            safe_get_for_lineedit(4,self.temp_edit,"1")



    # callback when removing selected port settings
    def remove_port_values_from_table(self):
        selected_indexes = self.thermalobjectslist.selectedIndexes()
        if selected_indexes:
            selected_row = selected_indexes[0].row()  # row of the first selected cell

            data = ["","","","","",""]

            for col, value in enumerate(data):
                # self.portslist.setItem(selected_row, col, QTableWidgetItem(str(value)))
                self.thermalobjectslist.setItem(selected_row, col, None)


    def portslist_selection_changed(self):
        selected_indexes = self.thermalobjectslist.selectedIndexes()
        if selected_indexes:
            selected_row = selected_indexes[0].row()  # row of the first selected cell
            item =  self.thermalobjectslist.item(selected_row, 0) # first item is Z0
            if item is not None:
                # assume that we have an line that is not empty, so get port details from this line
                if item.text() != "":
                    self.get_port_values_from_table()
            else:
                suggestion = self._suggest_source_layer()
                if suggestion is not None:
                    self.sourcelayer_edit.setText(str(suggestion))
                else:
                    # no GDS-backed candidate - don't fabricate a number that
                    # may not exist in the layout, leave it visibly empty
                    self.sourcelayer_edit.clear()
                    self.sourcelayer_edit.setPlaceholderText("no unused GDS layer found")

    def _used_source_layers(self):
        """Layer numbers (column 0) already entered in the table, across all
        rows - used to avoid suggesting a layer another thermal object uses.
        """
        used = set()
        for row in range(self.thermalobjectslist.rowCount()):
            item = self.thermalobjectslist.item(row, 0)
            if item is not None and item.text():
                try:
                    used.add(int(item.text()))
                except ValueError:
                    pass
        return used

    def _port_layer_range(self):
        """Auto-assign source layer range, configurable via File > Preferences
        > Ports (falls back to the historical 201-299 range if unset/invalid).
        """
        app_name = self.MainWindow.APP_NAME
        try:
            layer_min = int(get_preference(app_name, "port_layer_min", "201"))
        except (TypeError, ValueError):
            layer_min = 201
        try:
            layer_max = int(get_preference(app_name, "port_layer_max", "299"))
        except (TypeError, ValueError):
            layer_max = 299
        return layer_min, layer_max

    def _suggest_source_layer(self):
        """Next GDS layer number in the auto-assign range that actually has
        geometry and isn't already a stackup layer or another thermal
        object's source layer, or None if no such layer can be determined
        (e.g. no GDS file loaded yet, or every present layer is already
        spoken for).
        """
        layer_min, layer_max = self._port_layer_range()
        gds_layers = self.MainWindow.get_gds_layers_in_range(layer_min, layer_max)
        xml_layers = stackup_gds_layer_numbers(self.MainWindow.metals_list)
        excluded = xml_layers | self._used_source_layers()
        return next_available_source_layer(gds_layers, excluded, start=layer_min)

    def refresh_missing_layer_annotations(self):
        """Flag any thermal object row whose source layer has no geometry in
        the currently loaded GDS - see update_missing_layer_column() - and name
        the device of each heat source if the layout has a thermal map."""
        layer_min, layer_max = self._port_layer_range()
        used = self._used_source_layers()
        # a thermal export numbers its heat sources past 299 when there are many devices
        gds_layers = self.MainWindow.get_gds_layers_in_range(min([layer_min] + list(used)), max([layer_max] + list(used)))
        update_missing_layer_column(self.thermalobjectslist, source_col=0, comment_col=5, gds_layers_present=gds_layers,
                                    labels=self._layer_labels())

    def _thermal_map_path(self):
        """<layout>_thermalmap.json next to the GDS file (written by the thermal export), or None."""
        gdsfile = self.MainWindow.file_tab.gds_file_edit.text()
        if not gdsfile:
            return None
        return os.path.splitext(gdsfile)[0] + "_thermalmap.json"

    def _layer_labels(self):
        """{layer: text} for the table: from the layout's thermal map, if there is one, the instance name or device of
        each heat source and the region outline; for every boundary without a target layer, that it needs one."""
        labels = {}
        path = self._thermal_map_path()
        if thermal_map is not None and path is not None and os.path.isfile(path):
            try:
                tmap = thermal_map.read_thermal_map(path)
            except ValueError as e:
                tmap = {"sources": []}
                # without a word, the device names would just be missing (e.g. a map of an assembly of dies, which
                # needs a newer gds2palace)
                self.MainWindow.statusBar().showMessage(f"No device names: {thermal_map_problem(path) or e}", 15000)
            labels = {s["layer"]: (s.get("instance") or s.get("device", "")) +
                      (f" ({s['pcell']})" if s.get("pcell") else "") for s in tmap["sources"] if "layer" in s}
            if tmap.get("outline_layer") is not None:
                labels[tmap["outline_layer"]] = "region outline"
        for layer in self._boundaries_without_target():
            labels[layer] = labels.get(layer, "boundary") + ": choose the target layer"
        return labels

    def _boundaries_without_target(self):
        """Layer numbers of the constant-temperature rows without a target layer (a thermal export's placeholder)."""
        layers = []
        for row in range(self.thermalobjectslist.rowCount()):
            layer, target, kind = (self.thermalobjectslist.item(row, col) for col in (0, 1, 2))
            if layer is None or not layer.text() or kind is None or "SOURCE" in kind.text().upper():
                continue
            if target is None or not target.text().strip():
                try:
                    layers.append(int(layer.text()))
                except ValueError:
                    pass
        return layers

    def load_powers(self):
        """Set the heat sources' powers from a powers file of a circuit simulation, matched by instance name through
        the thermal map (gds2palace thermal_map), and report what did not match."""
        map_path = self._thermal_map_path()
        start = os.path.dirname(map_path) if map_path else ""
        if map_path is None or not os.path.isfile(map_path):
            map_path, _ = QFileDialog.getOpenFileName(self, "Thermal map of the layout", start,
                                                      "Thermal map (*_thermalmap.json);;JSON (*.json)")
            if not map_path:
                return
        try:
            tmap = thermal_map.read_thermal_map(map_path)
        except ValueError as e:
            QMessageBox.warning(self, "Load powers", str(e))
            return
        powers_path, _ = QFileDialog.getOpenFileName(self, "Powers from the circuit simulation", start,
                                                     "Powers (*.csv *.txt);;All files (*)")
        if not powers_path:
            return
        try:
            powers, problems = thermal_map.read_powers(powers_path)
        except (OSError, UnicodeDecodeError) as e:
            QMessageBox.warning(self, "Load powers", f"{powers_path} cannot be read: {e}")
            return
        layer_power, report = thermal_map.apply_powers(tmap, powers)
        in_table = set()
        for row in range(self.thermalobjectslist.rowCount()):
            layer, kind = self.thermalobjectslist.item(row, 0), self.thermalobjectslist.item(row, 2)
            if layer is None or kind is None or "SOURCE" not in kind.text().upper():
                continue
            try:
                layernum = int(layer.text())
            except ValueError:
                continue
            if layernum in layer_power:
                self.thermalobjectslist.setItem(row, 3, QTableWidgetItem(str(layer_power[layernum])))
                in_table.add(layernum)
        lines = thermal_map.describe_report(report, len(tmap["sources"]))
        missing = sorted(set(layer_power) - in_table)
        if missing:
            lines.append("Not in the table as heat sources (no power set): layer " + ", ".join(map(str, missing)))
        lines += problems
        self.get_port_values_from_table()
        self.refresh_missing_layer_annotations()
        if len(lines) > 1:
            QMessageBox.warning(self, "Load powers", "\n\n".join(lines))
        else:
            QMessageBox.information(self, "Load powers", lines[0])

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_missing_layer_annotations()


    def save_values(self):

        # clear previous thermal objects
        thermal_objects.objects.clear()
        thermal_objects.layers.clear()
        rows_by_layer = {}  # GDSII layer -> table row (1-based) that uses it
        # loop over rows in ports table
        for row in range(self.thermalobjectslist.rowCount()):
            testvalue = self.thermalobjectslist.item(row, 0)
            if testvalue != None: # not an empty port line
                if testvalue.text() != "":
                    try:
                        # "GDSII layer", "Target layer", "Thermal object type", "Power (W)", "Const. Temp (K)"
                        source_layer_num = int(self.thermalobjectslist.item(row, 0).text())
                        target_name = self.thermalobjectslist.item(row, 1).text()
                        thermaltype = self.thermalobjectslist.item(row, 2).text()
                        power = self.thermalobjectslist.item(row, 3).text()
                        temp  = self.thermalobjectslist.item(row, 4).text()
                        if "SOURCE" in thermaltype.upper():
                            power = float(power)
                        else:
                            temp = unit_to_kelvin(temp, self.temperature_unit)
                    except Exception:
                        QMessageBox.warning(self, "Error", "Invalid input in row " + str(row+1))
                        return False
                    # a heat source or boundary is found by its GDSII layer: a second one on the same layer would
                    # be left out of the model
                    if source_layer_num in rows_by_layer:
                        QMessageBox.warning(self, "Error",
                                            f"Rows {rows_by_layer[source_layer_num]} and {row+1} both use GDSII layer "
                                            f"{source_layer_num}.\n\nEach heat source and each constant temperature "
                                            "boundary needs its own GDSII layer. Draw the second shape on another "
                                            "layer, also where both have the same outline.")
                        return False
                    rows_by_layer[source_layer_num] = row + 1
                    # create port
                    if "SOURCE" in thermaltype.upper():
                        thermal_objects.add_heatsource(simulation_setup.heatsource(
                                                                                power=power,
                                                                                source_layernum=source_layer_num,
                                                                                target_layername=target_name))
                    else:
                        thermal_objects.add_consttemp(simulation_setup.constanttemp(
                                                                                temp=temp,
                                                                                source_layernum=source_layer_num,
                                                                                target_layername=target_name))

        return True

    def load_values(self):
        ...
        # self.log.setText(data.get("log", ""))

    def update_layers(self, metals_list):
        self.target_box.clear()
        if metals_list is None:
            return
        for metal in metals_list.metals:
            self.target_box.addItems([metal.name])
        # try to preset useful values for SG13G2 technology
        index = self.target_box.findText('Activ')  # returns -1 if not found
        if index != -1:
            self.target_box.setCurrentIndex(index)
        self.refresh_missing_layer_annotations()
        # re-evaluate the currently selected row's source-layer suggestion too -
        # a GDS/XML (re)load is exactly when a stale/unset suggestion (e.g. an
        # unapplied new row selected before any file was loaded) needs it most
        self.portslist_selection_changed()


    def _temperature_header(self):
        return f"Const. Temp ({temperature_unit_label(self.temperature_unit)})"

    def _temperature_field_label(self):
        return f"Constant temp. boundary ({temperature_unit_label(self.temperature_unit)})"

    def set_temperature_unit(self, unit):
        """Show the temperatures in unit ("C" or "K"), after a change in File > Preferences: the table and the field
        are converted, the values stay the same."""
        if unit == self.temperature_unit:
            return
        for row in range(self.thermalobjectslist.rowCount()):
            item = self.thermalobjectslist.item(row, 4)
            if item is not None and item.text().strip():
                item.setText(convert_temperature_text(item.text().strip(), self.temperature_unit, unit))
        self.temp_edit.setText(convert_temperature_text(self.temp_edit.text().strip(), self.temperature_unit, unit))
        self.temperature_unit = unit
        self.thermalobjectslist.horizontalHeaderItem(4).setText(self._temperature_header())
        self.temp_label.setText(self._temperature_field_label())

    def update_thermalobjects_from_python (self, heatsource_defs, consttemp_defs ):
        # update thermal definitions from Python model code

        self.thermalobjectslist.clearContents()
        ensure_table_rows(self.thermalobjectslist, len(heatsource_defs) + len(consttemp_defs))
        n=-1
        for n, heatsource_def in enumerate(heatsource_defs):
            # each definition is a dictionary
            # input example: power=0.05,source_layernum=201, target_layername='Activ'
            # table items: "GDSII layer", "Target layer", "Thermal object type", "Power (W)", "Const. Temp (K)"
                self.thermalobjectslist.setItem(n, 0, QTableWidgetItem(str(heatsource_def.get("source_layernum",""))))
                self.thermalobjectslist.setItem(n, 1, QTableWidgetItem(str(heatsource_def.get("target_layername",""))))
                self.thermalobjectslist.setItem(n, 2, QTableWidgetItem("source"))
                self.thermalobjectslist.setItem(n, 3, QTableWidgetItem(str(heatsource_def.get("power","0"))))
                self.thermalobjectslist.setItem(n, 4, QTableWidgetItem(""))
        n=n+1

        for m, heatsource_def in enumerate(consttemp_defs):
            # each definition is a dictionary
            # input example: temp=300,source_layernum=202, target_layername='ABOVE_PASSIVATION'
            # table items: "GDSII layer", "Target layer", "Thermal object type", "Power (W)", "Const. Temp (K)"
                self.thermalobjectslist.setItem(m+n, 0, QTableWidgetItem(str(heatsource_def.get("source_layernum",""))))
                self.thermalobjectslist.setItem(m+n, 1, QTableWidgetItem(str(heatsource_def.get("target_layername",""))))
                self.thermalobjectslist.setItem(m+n, 2, QTableWidgetItem("constanttemp"))
                self.thermalobjectslist.setItem(m+n, 3, QTableWidgetItem(""))
                self.thermalobjectslist.setItem(m+n, 4, QTableWidgetItem(
                    convert_temperature_text(str(heatsource_def.get("temp","0")), "K", self.temperature_unit)))

        self.thermalobjectslist.selectRow(1)
        self.thermalobjectslist.selectRow(0)


    def update_thermalobjects_from_JSON (self, thermal_defs ):
        # update thermal definitions from our native JSON format

        self.thermalobjectslist.clearContents()
        ensure_table_rows(self.thermalobjectslist, len(thermal_defs))
        n=-1
        for n, thermal_def in enumerate(thermal_defs):
            # each definition is a dictionary
            # input example: power=0.05,source_layernum=201, target_layername='Activ'
            # table items: "GDSII layer", "Target layer", "Thermal object type", "Power (W)", "Const. Temp (K)"
                self.thermalobjectslist.setItem(n, 0, QTableWidgetItem(str(thermal_def.get("source_layernum",""))))
                self.thermalobjectslist.setItem(n, 1, QTableWidgetItem(str(thermal_def.get("target_layername",""))))
                thermaltype = thermal_def.get("type","")
                if "SOURCE" in thermaltype.upper():
                    self.thermalobjectslist.setItem(n, 3, QTableWidgetItem(str(thermal_def.get("power","0"))))
                    self.thermalobjectslist.setItem(n, 4, QTableWidgetItem(""))
                else:
                    self.thermalobjectslist.setItem(n, 3, QTableWidgetItem(""))
                    self.thermalobjectslist.setItem(n, 4, QTableWidgetItem(
                        convert_temperature_text(str(thermal_def.get("temp","0")), "K", self.temperature_unit)))
                self.thermalobjectslist.setItem(n, 2, QTableWidgetItem(thermaltype))


        self.thermalobjectslist.selectRow(1)
        self.thermalobjectslist.selectRow(0)



class MeshTab(QWidget):
    def __init__(self, MainWindow):
        super().__init__()

        self.MainWindow = MainWindow # parent = MainWindow

        self.main_layout = QVBoxLayout()
        self.main_layout.setAlignment(Qt.AlignTop)

        label_width = 250
        edit_width = 150


        # ---------- MESH GROUP ----------
        self.mesh_group = QGroupBox("Mesh settings")
        self.mesh_layout = QVBoxLayout()

        self.refinement_layout = QHBoxLayout()
        self.label2 = QLabel("Mesh size at heat sources")
        self.label2.setToolTip("The mesh size in a box around each heat source (the source plus this distance on "
                               "each side); away from the sources the mesh grows slowly to the maximum size. Metal edges are "
                               "only refined when set under Advanced... Choose it from the smallest heat source, e.g. "
                               "an npn's emitter fingers.")
        self.label2.setFixedWidth(label_width)
        self.refinement_layout.addWidget(self.label2)
        self.refinement_edit = QLineEdit("5")
        self.refinement_edit.setFixedWidth(edit_width)
        self.refinement_edit.setStyleSheet(EDIT_STYLE_REQUIRED)
        self.refinement_layout.addWidget(self.refinement_edit)
        self.label3 = QLabel(" µm ")
        self.refinement_layout.addWidget(self.label3)
        self.refined_override_btn = QPushButton("Advanced...")
        self.refined_override_btn.setToolTip("A different mesh size for single heat sources, or edge refinement for "
                                             "metal layers")
        self.refined_override_btn.clicked.connect(self.open_refined_cellsize_override_dialog)
        self.refinement_layout.addWidget(self.refined_override_btn)
        self.refinement_layout.addStretch()
        self.mesh_layout.addLayout(self.refinement_layout)

        # in-memory copy of settings['refined_cellsize_override'] (list of [name, value] pairs, name a heat source
        # source_<GDS layer> or a metal layer), edited via the "Advanced..." dialog
        self._refined_cellsize_override = []

        # settings['device_heat_sources']: only shown when the installed gds2palace knows it. 'coarse' is offered
        # when the layout's thermal map has footprints and gds2palace has device data for its technology.
        self.device_mode_layout = QHBoxLayout()
        self.device_mode_label = QLabel("Device heat sources")
        self.device_mode_label.setFixedWidth(label_width)
        self.device_mode_layout.addWidget(self.device_mode_label)
        self.device_mode_box = QComboBox()
        self.device_mode_box.setFixedWidth(edit_width)
        self.device_mode_box.setStyleSheet(COMBO_STYLE_OPTIONAL)
        self.device_mode_box.addItems(["detailed", "coarse"])
        self.device_mode_box.setToolTip(
            "detailed: each device's own heat shapes. They need a mesh fine enough for them: check with a run at a\n"
            "finer mesh. For single devices and cells.\n"
            "coarse: each transistor of the thermal export as one rectangle, its footprint, and the device\n"
            "temperature from a correction in the results. Mesh size at heat sources up to 2 µm. For whole chips.\n"
            "Resistors stay detailed; heated ones get a finer mesh: an eighth of their width (Advanced...).\n"
            "Needs the thermal map of the KLayout thermal export with footprints, and device data for its technology.")
        self.device_mode_box.activated.connect(self._device_mode_chosen)    # the user's choice, not load_values
        self.device_mode_layout.addWidget(self.device_mode_box)
        self.device_mode_note = QLabel("")
        self.device_mode_note.setStyleSheet("color: gray")
        self.device_mode_layout.addWidget(self.device_mode_note)
        self.device_mode_layout.addStretch()
        self.mesh_layout.addLayout(self.device_mode_layout)
        for widget in (self.device_mode_label, self.device_mode_box, self.device_mode_note):
            widget.setVisible(COARSE_DEVICE_MODELS)

        self.cells_maxsize_layout = QHBoxLayout()
        self.label6 = QLabel("Mesh cell maximum size")
        self.label6.setFixedWidth(label_width)
        self.cells_maxsize_layout.addWidget(self.label6)
        self.cells_maxsize_edit = QLineEdit("100")
        self.cells_maxsize_edit.setFixedWidth(edit_width)
        self.cells_maxsize_edit.setStyleSheet(EDIT_STYLE_OPTIONAL)
        self.cells_maxsize_layout.addWidget(self.cells_maxsize_edit)
        self.label5 = QLabel(" µm ")
        self.cells_maxsize_layout.addWidget(self.label5)
        self.cells_maxsize_layout.addStretch()
        self.mesh_layout.addLayout(self.cells_maxsize_layout)

        self.mesh_group.setLayout(self.mesh_layout)
        self.main_layout.addWidget(self.mesh_group)


        # ---------- ELMER SOLVER GROUP ----------
        self.Elmer_group = QGroupBox("Elmer solver settings")
        self.Elmer_layout = QVBoxLayout()

        self.solver_layout = QHBoxLayout()
        self.solverlabel = QLabel("Solver")
        self.solverlabel.setFixedWidth(label_width)
        self.solver_layout.addWidget(self.solverlabel)

        self.solver_box = QComboBox()
        self.solver_box.setFixedWidth(edit_width)
        self.solver_box.setStyleSheet(COMBO_STYLE_OPTIONAL)
        self.solver_box.addItems(["iterative","direct"])
        self.solver_layout.addWidget(self.solver_box)
        self.solver_box.setCurrentIndex(1)
        self.solver_layout.addStretch()
        self.Elmer_layout.addLayout(self.solver_layout)

        # settings['heat_flux_output']: only shown when the installed gds2palace knows it (0.13.0 and newer)
        self.heat_flux_layout = QHBoxLayout()
        self.heat_flux_label = QLabel("Result output")
        self.heat_flux_label.setFixedWidth(label_width)
        self.heat_flux_layout.addWidget(self.heat_flux_label)
        self.heat_flux_checkbox = QCheckBox("Heat flux and temperature gradient")
        self.heat_flux_checkbox.setToolTip(
            "Also write the heat flux (W/m²) and the temperature gradient (K/m) to the result file.\n"
            "The result file gets about 50 % larger.")
        self.heat_flux_layout.addWidget(self.heat_flux_checkbox)
        self.heat_flux_layout.addStretch()
        self.Elmer_layout.addLayout(self.heat_flux_layout)
        for widget in (self.heat_flux_label, self.heat_flux_checkbox):
            widget.setVisible(THERMAL_HEAT_FLUX_OUTPUT)

        self.Elmer_group.setLayout(self.Elmer_layout)
        self.main_layout.addWidget(self.Elmer_group)


        # ---------- BOUNDARY GROUP ----------
        self.mesh_group = QGroupBox("Boundary settings")
        self.mesh_layout = QVBoxLayout()

        self.margins_layout = QHBoxLayout()
        self.label7 = QLabel("Dielectric stackup: oversize by")
        self.label7.setFixedWidth(label_width)
        self.margins_layout.addWidget(self.label7)
        self.margins_edit = QLineEdit("100")
        self.margins_edit.setFixedWidth(edit_width)
        self.margins_edit.setStyleSheet(EDIT_STYLE_REQUIRED)
        self.margins_layout.addWidget(self.margins_edit)
        self.label8 = QLabel(" µm from metal drawing")
        self.margins_layout.addWidget(self.label8)
        # single sides can be overridden, merged into a 4-value settings['margin'] by save_values()
        self._margin_overrides = {}
        self.margin_override_btn = QPushButton("Advanced...")
        self.margin_override_btn.clicked.connect(self.open_margin_override_dialog)
        self.margins_layout.addWidget(self.margin_override_btn)
        self.margins_layout.addStretch()
        self.mesh_layout.addLayout(self.margins_layout)
        self._update_margin_override_button_label()

        self.mesh_group.setLayout(self.mesh_layout)
        self.main_layout.addWidget(self.mesh_group)


        self.setLayout(self.main_layout)


    def save_values(self):
        try:
            value = float(self.refinement_edit.text())
        except Exception:
            QMessageBox.warning(self, "Error", "Not a valid value for the mesh size at heat sources")
            self.refinement_edit.setText(str(get_preference(self.MainWindow.APP_NAME, "refined_cellsize", "5")))
            return False
        saved_values ["refined_cellsize"] = float(value)
        # only when set, so models without overrides keep their script unchanged
        if self._refined_cellsize_override:
            saved_values["refined_cellsize_override"] = self._refined_cellsize_override
        else:
            saved_values.pop("refined_cellsize_override", None)

        try:
            value = float(self.cells_maxsize_edit.text())
        except Exception:
            QMessageBox.warning(self, "Error", "Not a valid value for max. meshsize")
            self.cells_maxsize_edit.setText(str(get_preference(self.MainWindow.APP_NAME, "meshsize_max", "100")))
            return False
        saved_values ["meshsize_max"] = float(value)


        try:
            value = float(self.margins_edit.text())
            if value < 0:
                raise ValueError
        except Exception:
            QMessageBox.warning(self, "Error", "Not a valid value for dielectric oversize margin")
            self.margins_edit.setText(str(get_preference(self.MainWindow.APP_NAME, "margin", "100")))
            return False
        saved_values ["margin"] = margin_to_saved(value, self._margin_overrides)

        # iterative or direct solver for Elmer
        saved_values["iterative"] = "iterative" in self.solver_box.currentText()
        # only when on, so other models keep their script unchanged
        if THERMAL_HEAT_FLUX_OUTPUT and self.heat_flux_checkbox.isChecked():
            saved_values["heat_flux_output"] = True
        else:
            saved_values.pop("heat_flux_output", None)
        if COARSE_DEVICE_MODELS:
            saved_values["device_heat_sources"] = self.device_mode_box.currentText()

        # all saved
        return True


    def load_values(self):
        app_name = self.MainWindow.APP_NAME
        self.refinement_edit.setText(str(saved_values.get("refined_cellsize", get_preference(app_name, "refined_cellsize", "5"))))
        self._refined_cellsize_override = list(saved_values.get("refined_cellsize_override", []))
        self._update_refined_override_button_label()
        self.cells_maxsize_edit.setText(str(saved_values.get("meshsize_max", get_preference(app_name, "meshsize_max", "100"))))
        margin_text, self._margin_overrides = margin_from_saved(saved_values.get("margin", get_preference(app_name, "margin", "100")))
        self.margins_edit.setText(margin_text)
        self._update_margin_override_button_label()

        if saved_values.get("iterative", False):
            self.solver_box.setCurrentIndex(0)
        else:
            self.solver_box.setCurrentIndex(1)
        self.heat_flux_checkbox.setChecked(bool(saved_values.get("heat_flux_output", False)))
        # older settings files without it are detailed
        mode = saved_values.get("device_heat_sources", "detailed")
        self.device_mode_box.setCurrentIndex(1 if mode == "coarse" else 0)
        self._update_device_mode_choice()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_device_mode_choice()     # the layout file may have changed since

    def _coarse_unavailable(self):
        """Why 'coarse' can't be offered for the current layout, or None."""
        thermal_tab = getattr(self.MainWindow, "thermal_tab", None)
        path = thermal_tab._thermal_map_path() if thermal_tab is not None else None
        if not path or not os.path.isfile(path):
            return "coarse needs the thermal map of the KLayout thermal export"
        try:
            tmap = thermal_map.read_thermal_map(path)
        except ValueError:
            return "the thermal map can't be read"
        if not any(isinstance(source.get("footprint"), dict) for source in tmap["sources"]):
            return "the thermal map has no footprints: export again with a newer KLayout EM Export"
        try:
            data = thermal_devices.read_device_data(tmap.get("technology"))
        except ValueError:
            data = None
        if data is None:
            return f"no device data for technology {tmap.get('technology')}"
        return None

    def _update_device_mode_choice(self):
        """Offer 'coarse' only where it can be used; a model that already has it keeps it (gds2palace names the
        problem when it builds the model)."""
        if not COARSE_DEVICE_MODELS:
            return
        reason = self._coarse_unavailable()
        self.device_mode_box.model().item(1).setEnabled(reason is None or self.device_mode_box.currentIndex() == 1)
        self.device_mode_note.setText(reason or "")

    def _device_mode_chosen(self, index):
        """Switching to coarse proposes 2 µm at the heat sources, the largest mesh size of the device data, and a
        finer mesh at each resistor that stays detailed (_refine_detailed_sources)."""
        if self.device_mode_box.itemText(index) != "coarse":
            return
        try:
            size = float(self.refinement_edit.text())
        except ValueError:
            size = None
        notes = []
        if size is None or size > COARSE_MESH_SIZE:
            size = COARSE_MESH_SIZE
            self.refinement_edit.setText(f"{COARSE_MESH_SIZE:g}")
            notes.append(f"mesh size at heat sources set to {COARSE_MESH_SIZE:g} µm")
        refined = self._refine_detailed_sources(size)
        if refined:
            notes.append(f"finer mesh at {refined} resistor{'s' if refined > 1 else ''} (Advanced...)")
        if notes:
            self.device_mode_note.setText("; ".join(notes))

    def _refine_detailed_sources(self, size):
        """A resistor keeps its own heat shape in a coarse model, so its temperature needs a mesh finer than its
        width. Puts the device data's mesh size (gds2palace detailed_mesh_sizes: its width times a measured fraction)
        for every such heat source of the model with power into the per-source mesh sizes, where it is below size and
        the user has no value for that source yet. An unheated resistor needs no finer mesh: its temperature is the
        chip's around it. Returns how many were added."""
        if not hasattr(thermal_devices, "detailed_mesh_sizes"):
            return 0
        thermal_tab = getattr(self.MainWindow, "thermal_tab", None)
        path = thermal_tab._thermal_map_path() if thermal_tab is not None else None
        gdsfile = self.MainWindow.file_tab.gds_file_edit.text()
        if not path or not os.path.isfile(path) or not os.path.isfile(gdsfile):
            return 0
        model_sources = {o.source_layernum for o in thermal_objects.objects
                         if isinstance(o, simulation_setup.heatsource) and o.power > 0}
        try:
            tmap = thermal_map.read_thermal_map(path)
            data = thermal_devices.read_device_data(tmap.get("technology"))
            layers = [s.get("layer") for s in tmap["sources"] if s.get("layer") in model_sources]
            widths = thermal_devices.heat_shape_widths(gdsfile, layers,
                                                       self.MainWindow.file_tab.cellname_box.currentText() or None)
            sizes = thermal_devices.detailed_mesh_sizes(data, tmap, widths)
        except (OSError, ValueError, KeyError, RuntimeError):
            return 0
        have = {name for name, _ in self._refined_cellsize_override}
        added = [[f"source_{layer}", h] for layer, h in sorted(sizes.items())
                 if layer in model_sources and f"source_{layer}" not in have and h < size]
        if added:
            self._refined_cellsize_override = self._refined_cellsize_override + added
            self._update_refined_override_button_label()
        return len(added)


    def _update_margin_override_button_label(self):
        overrides = self._margin_overrides
        self.margin_override_btn.setText(f"Advanced... ({len(overrides)})" if overrides else "Advanced...")
        lines = [f"{side}: {value:g} µm" for side, value in overrides.items()]
        self.margin_override_btn.setToolTip("Per-side overrides:\n" + "\n".join(lines) if lines
                                            else "Set the dielectric oversize per side")

    def open_margin_override_dialog(self):
        dialog = MarginSidesDialog(self, self.margins_edit.text().strip(), self._margin_overrides)
        if dialog.exec() == QDialog.Accepted:
            self._margin_overrides = dialog.get_overrides()
            self._update_margin_override_button_label()

    def _update_refined_override_button_label(self):
        n = len(self._refined_cellsize_override)
        self.refined_override_btn.setText(f"Advanced... ({n})" if n > 0 else "Advanced...")

    def open_refined_cellsize_override_dialog(self):
        metals_list = self.MainWindow.metals_list
        if metals_list is None:
            QMessageBox.warning(self, "Error", "Load a GDSII file and XML stackup first")
            return

        sources = [f"source_{o.source_layernum}" for o in thermal_objects.objects
                   if isinstance(o, simulation_setup.heatsource)]
        layer_choices = sources + [metal.name for metal in metals_list.getallplanarmetals()]
        dialog = RefinedCellsizeOverrideDialog(
            self, layer_choices, self._refined_cellsize_override,
            info_text="Mesh size for single heat sources (source_<GDS layer>), or edge\n"
                      "refinement for metal layers. All others use the value set above.")
        if dialog.exec() == QDialog.Accepted:
            self._refined_cellsize_override = dialog.get_overrides()
            self._update_refined_override_button_label()


class CreateModelTab(CreateModelTabBase):
    """Elmer thermal specific model-building and run behavior.

    UI construction, log panel, preview/create-mesh, and the QProcess
    plumbing all live in CreateModelTabBase (setup_common.py). Only the
    "is the model complete?" check and how ElmerSolver is actually launched
    are specific to this app.
    """

    def __init__(self, MainWindow):
        super().__init__(MainWindow)

        # Tracks which action self.process is currently running, so on_finished() can tell a
        # simulation run apart from a mesh-creation run (self.process is reused for both).
        self._process_purpose = None

        # "View fields ..." opens the thermal result in whichever viewer
        # Preferences > Create Model > "3D field viewer" selects - built-in
        # (embedded PyVista) or external ParaView, see open_viewer(). Always
        # visible (Elmer thermal steady-state solves always produce a
        # temperature field, unlike Palace's optional per-frequency fdump).
        # Added as its own row of the base class's buttons_grid so it lines up
        # with Preview/Create Mesh/Start Simulation above, in the same Actions
        # group.
        row = self.buttons_grid.rowCount()
        self.viewer_btn = QPushButton()
        self.viewer_btn.clicked.connect(self.open_viewer)
        self.buttons_grid.addWidget(self.viewer_btn, row, 0)
        self._update_viewer_button_label()

        # "Show results" writes the results summary and the temperature per heat source of the model's
        # existing run into the log again: after a run they appear by themselves, but a model that is
        # opened later (or whose log was cleared) has its results on disk only.
        self.results_btn = QPushButton("📋 Show results")
        self.results_btn.setToolTip("Write the results summary and the temperature per heat source of the "
                                    "last run into the log")
        self.results_btn.clicked.connect(self.show_results)
        self.buttons_grid.addWidget(self.results_btn, row, 1)

    def show_results(self):
        """The results of the model's existing run in the log, as after a run. Reads only: the table comes from
        the result files, <model>_temperatures.csv is left as it is."""
        self._append_thermal_results_summary(write_csv=False)

    def _append_thermal_results_summary(self, write_csv=True):
        # Parse thermal_results.dat / thermal_results.vtu and append a results summary
        # to the log. Called from on_finished() after a real simulation run, and by
        # "Show results" (write_csv=False) for a run that is already there.
        run_path = self.run_folder("elmer_model")
        unit = self.MainWindow.temperature_unit()

        # Heat sources first, then constant-temperature boundaries, regardless of the
        # order they were added in the GUI.
        rows = []
        for thermal_object in thermal_objects.objects:
            if isinstance(thermal_object, simulation_setup.heatsource):
                rows.append(["Heat source", str(thermal_object.source_layernum),
                             str(thermal_object.target_layername), f"{thermal_object.power} W"])
        for thermal_object in thermal_objects.objects:
            if isinstance(thermal_object, simulation_setup.constanttemp):
                rows.append(["Const. temp", str(thermal_object.source_layernum),
                             str(thermal_object.target_layername),
                             f"{format_temperature(thermal_object.temp, unit)} {temperature_unit_label(unit)}"])
        source_lines = format_source_table(rows) if rows else None

        summary = build_thermal_summary(run_path, source_lines=source_lines, unit=unit)
        self.log_area.appendPlainText("\n" + summary + "\n")
        if write_csv or read_minmax_temperature(run_path) is not None:      # no run yet: the summary says so
            self._append_device_temperatures(run_path, write_csv)

    def _append_device_temperatures(self, run_path, write_csv=True):
        """The temperature per heat source (with the instance names of a thermal export), in the log and as
        <model>_temperatures.csv next to the model script: the temperatures back to the circuit simulation.
        write_csv=False only shows the table and names the file if it is there."""
        thermal = [{"type": o.type, "source_layernum": o.source_layernum, "power": getattr(o, "power", None),
                    "temp": getattr(o, "temp", None)} for o in thermal_objects.objects]
        map_path = self.MainWindow.thermal_tab._thermal_map_path()
        problem = thermal_map_problem(map_path)
        if problem:
            self.log_area.appendPlainText(f"Thermal map not used, the table has no device names: {problem}\n")
        try:
            rows, t_ref, messages = device_results(run_path, thermal,
                                                   read_thermal_map(map_path) if map_path else None)
        except Exception as e:      # an unreadable result must not hide the summary above
            self.log_area.appendPlainText(f"Temperature per heat source not available: {e}\n")
            return
        if not rows:
            return
        unit = self.MainWindow.temperature_unit()
        lines = ["=== Temperature per heat source ==="] + format_temperature_table(rows, unit)
        if t_ref is not None:
            lines.append(f"T mean: average over the heat source, T max: its hottest point; dT relative to "
                         f"{format_temperature(t_ref, unit)} {temperature_unit_label(unit)}")
        if any(row.get("method") == "coarse" for row in rows):
            lines.append("Device T: the footprint's temperature plus the device correction")
        lines.extend(messages)
        csv_path = os.path.join(self.MainWindow.saved_values["sim_path"], self.run_basename() + "_temperatures.csv")
        if not write_csv:
            if os.path.isfile(csv_path):
                lines.append(f"As a file: {csv_path}")
        else:
            try:
                write_temperatures_csv(csv_path, rows, t_ref, messages)
                lines.append(f"Written to {csv_path}")
            except OSError as e:
                lines.append(f"Could not write {csv_path}: {e}")
        self.log_area.appendPlainText("\n".join(lines) + "\n")

    def on_finished(self, exit_code, exit_status):
        super().on_finished(exit_code, exit_status)
        # Auto-append the results summary after a real simulation run (not after mesh creation)
        if self._process_purpose == "run_simulation":
            self._append_thermal_results_summary()

    def _viewer_preference(self):
        return get_preference(self.MainWindow.APP_NAME, "viewer_3d", "builtin")

    def _update_viewer_button_label(self):
        viewer_label = "ParaView" if self._viewer_preference() == "paraview" else "Built-in"
        self.viewer_btn.setText(f"🖼️ View fields ({viewer_label})...")

    def open_viewer(self):
        """Dispatch "View fields ..." to whichever viewer applies - the single
        entry point the merged button calls (see _update_viewer_button_label()
        for how its text is kept in sync with this same logic)."""
        if self._viewer_preference() == "paraview":
            if find_paraview_exe() is not None:
                self.launch_paraview()
                return
            self.log_area.appendPlainText(
                "⚠️ ParaView is selected as the 3D viewer in Preferences, but wasn't "
                "found on this system (checked PATH and the usual install locations). "
                "Falling back to the built-in viewer. Install ParaView, add it to "
                "PATH, or switch back to \"Built-in\" under Preferences > Create "
                "Model > 3D field viewer to avoid this message.\n"
            )
        self.open_field_viewer()

    def launch_paraview(self):
        run_path = self.run_folder("elmer_model")
        vtu_path = find_thermal_paraview_file(run_path)
        self._open_in_paraview(
            [vtu_path] if vtu_path else [],
            f"⚠️ No thermal results .vtu found yet under {run_path}\n"
        )

    def open_field_viewer(self):
        """Open the in-app PyVista 3D field viewer on Elmer's thermal .vtu result."""
        if __package__ in (None, ""):
            from field_viewer import FieldViewerWindow
        else:
            from .field_viewer import FieldViewerWindow

        if self.MainWindow.field_viewer_window is not None:
            self.MainWindow.field_viewer_window.raise_()
            self.MainWindow.field_viewer_window.activateWindow()
            return

        run_path = self.run_folder("elmer_model")
        vtu_path = find_thermal_paraview_file(run_path)
        if not vtu_path:
            self.log_area.appendPlainText(f"⚠️ No thermal results .vtu found yet under {run_path}\n")
            return

        self.MainWindow.field_viewer_window = FieldViewerWindow(self.MainWindow, [vtu_path], "elmer_thermal")
        self.MainWindow.field_viewer_window.destroyed.connect(
            lambda: setattr(self.MainWindow, "field_viewer_window", None))
        self.MainWindow.field_viewer_window.show()

    def create_model(self):
        # Request all tabs to save values again,
        # which can do some update to saved_values
        if not self.MainWindow.save_all_tabs():
            # a tab has shown what is wrong; a model from half-read input would e.g. lack a heat source or boundary
            return
        if not self.MainWindow.check_config_on_disk("Create Model"):
            return

        # a boundary without a target layer (the placeholder of a thermal export) has no height to mesh at
        missing_target = [o.source_layernum for o in thermal_objects.objects
                          if isinstance(o, simulation_setup.constanttemp) and not (o.target_layername or "").strip()]
        if missing_target:
            QMessageBox.warning(self, "Error", "Model incomplete: the constant temperature boundary on layer " +
                                ", ".join(map(str, missing_target)) + " has no target layer. Choose the stackup "
                                "layer where the temperature is fixed (for example the substrate backside) and Apply.")
            return

        # check if we have at leat one thermal source and one constant temp boundary
        thermal_source_exists = False
        thermal_boundary_exists = False
        for thermal_object in thermal_objects.objects:
            if isinstance(thermal_object, simulation_setup.heatsource):
                thermal_source_exists = True
            elif isinstance(thermal_object, simulation_setup.constanttemp):
                thermal_boundary_exists = True

        thermal_fully_defined = thermal_boundary_exists and thermal_source_exists

        if thermal_fully_defined or saved_values['preview_only']:
            # save settings on this page to internal data structure
            self.save_values()
            if not self.target_folder_exists():
                return
            # clear log
            self.log_area.clear()

            # Python file to write
            pymodel_filename = os.path.abspath(os.path.join(saved_values['sim_path'], saved_values['model_basename']+'.py'))

            # generated code, or the imported script with the changes (preserve mode)
            code = self.model_code(pymodel_filename)
            if code is None:
                return
            if not code:
                self.log_area.appendPlainText("⚠️ No code to run.\n")
                return

            # Never overwrite a protected script with a generated one: an openEMS
            # script, or one opened as a new model where the user chose not to reuse
            # its file name. load_configuration_from_file() names that new model
            # <script>_new, so this guards against picking the same name/directory
            # again on the Create Model(s) tab.
            protected_path = getattr(self.MainWindow, 'protected_source_model_path', None)
            if protected_path and os.path.normcase(pymodel_filename) == os.path.normcase(protected_path):
                QMessageBox.warning(self, "Create Model", protected_script_message(pymodel_filename))
                return

            # General overwrite protection: ask once per session before clobbering a
            # pre-existing file we haven't already confirmed/written ourselves. Always
            # on (not a preference) - once confirmed (or written), later Create Model
            # clicks to the same path in this session don't ask again, so normal
            # iterative tuning (tweak -> Create Model -> tweak -> Create Model ...)
            # isn't interrupted every time.
            normalized_path = os.path.normcase(pymodel_filename)
            confirmed_paths = self.MainWindow.confirmed_overwrite_paths
            if normalized_path not in confirmed_paths and os.path.exists(pymodel_filename):
                overwrite = QMessageBox.question(
                    self, "Create Model",
                    f"This will overwrite the existing file:\n\n{pymodel_filename}\n\nContinue?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No
                ) == QMessageBox.Yes
                if not overwrite:
                    return

            self.write_model_code(pymodel_filename, code)
            confirmed_paths.add(normalized_path)
            # the settings also as <model>.simcfg / .tsimcfg next to it (write_model_config)
            config_path = self.MainWindow.write_model_config(pymodel_filename)
            if config_path:
                self.log_area.appendPlainText(f"Settings saved with it: {config_path}")

            # Run Python interpreter on that file
            python_exe = sys.executable  # Use the same Python interpreter
            self._process_purpose = "create_mesh"
            # self.process is shared with run_model(), which sets a working directory
            # of its own (a model's *_data folder) and never clears it afterwards -
            # it's sticky on the QProcess instance. If that leftover directory no
            # longer exists, Windows' CreateProcess refuses to launch ANY process,
            # even python_exe given by absolute path here, and QProcess reports it
            # as the generic FailedToStart. Set it explicitly so this launch never depends on
            # what a previous, unrelated action last pointed it at.
            # Run it in the script's own folder: GdsFile / SubstrateFile in the script
            # are relative to it. Otherwise Python inherits setupEM's cwd, which is
            # unrelated when setupEM was launched from the KLayout plug-in.
            self.process.setWorkingDirectory(os.path.dirname(os.path.abspath(pymodel_filename)))
            self.process.start(python_exe, self.model_launch_args(pymodel_filename))


        else:
            if not thermal_source_exists:
                QMessageBox.warning(self, "Error", "Model incomplete, no thermal source in model!")
            elif not thermal_boundary_exists:
                QMessageBox.warning(self, "Error", "Model incomplete, no constant temperature boundary in model!")



    def run_model(self):
        # Run model that we created before

        # try to start from output directory
        run_path = self.run_folder("elmer_model")

        # ---------- pre-flight checks: fail fast, before touching QProcess ----------
        # ELMERSOLVER_STARTINFO (written by "Create Mesh", alongside case.sif) is
        # the exact file a bare "ElmerSolver" invocation reads from its working
        # directory - a more precise proxy than just checking run_path exists,
        # which could be a stale/empty leftover directory.
        startinfo_path = os.path.join(run_path, "ELMERSOLVER_STARTINFO")
        if not os.path.isfile(startinfo_path):
            self.log_area.appendPlainText(
                f"⚠️ No simulation settings found in {run_path}.\n"
                "Click 'Create mesh and simulation settings file' first.\n"
            )
            return
        if self._check_command_on_path(
            "ElmerSolver", "Install Elmer FEM and make sure ElmerSolver is on PATH."
        ) is None:
            return

        try:
            # clear log (not between the models of one Start Simulation queue)
            if self.should_clear_log():
                self.log_area.clear()
            self._process_purpose = "run_simulation"

            # Windows and Linux/Mac both just resolve ElmerSolver via PATH
            self.log_area.appendPlainText('Setting work directory ' + run_path)
            self.process.setWorkingDirectory(run_path)
            self.process.setProcessEnvironment(elmer_environment())
            # start simulation
            self.process.start("ElmerSolver")
        except Exception as e:
            # defense in depth: the checks above cover every known missing-
            # prerequisite case, this is a last-resort net against anything
            # unanticipated, so it never surfaces as an uncaught traceback
            self.log_area.appendPlainText(f"⚠️ Unexpected error while starting the simulation: {e}\n")



def elmer_environment():
    """The environment for ElmerSolver: the system's, with hwloc's OpenGL plug-in off unless HWLOC_COMPONENTS is set.
    OpenMPI loads hwloc at startup, and its GL plug-in probes every X display; on a Linux desktop where one display
    does not accept connections (seen on Ubuntu 26.04: gnome-shell's :1), ElmerSolver waits there forever after
    "Authorization required, but no authorization protocol specified". The plug-in only finds GPUs for the hardware
    topology, which Elmer does not use."""
    environment = QProcessEnvironment.systemEnvironment()
    if not environment.contains("HWLOC_COMPONENTS"):
        environment.insert("HWLOC_COMPONENTS", "-gl")
    return environment


class ModelEditorTab(QWidget):
    def __init__(self, MainWindow):
        super().__init__()

        self.MainWindow = MainWindow # parent = MainWindow

        self.main_layout = QVBoxLayout()
        self.main_layout.setAlignment(Qt.AlignTop)

        self.model_edit = CodeEditor()
        self.main_layout.addWidget(self.model_edit)
        self.model_edit.setReadOnly(True)
        self.setLayout(self.main_layout)

    def create_model_text(self, forExport=False):
        """The model script from the tabs' values into the Code tab (script_writer.py writes it).
        This can look different from an imported Python model script."""
        self.MainWindow.save_all_tabs()
        self.model_edit.setPlainText(thermal_script_text(saved_values, thermal_objects, for_export=forExport,
                                                         app_name=APP_NAME))

    def save_values(self):
        # preserve mode shows the imported script with the changes instead
        if not self.MainWindow.show_preserve_preview(self.model_edit):
            self.create_model_text(forExport=True)  # show "external" code including run from Python model
        return True

    def load_values(self):
        if not self.MainWindow.show_preserve_preview(self.model_edit):
            self.create_model_text(forExport=True)  # show "external" code including run from Python model


# ---------- PREFERENCES DIALOG ----------

class PreferencesDialog(QDialog):
    """File > Preferences ...: per-user defaults for fields that used to be plain
    hardcoded literals. Persisted via get_preference()/set_preference()
    (setup_common.py) - a dedicated QSettings store, separate from *.tsimcfg
    project files. Editing a value here only
    changes what a brand-new/blank field starts out showing; it never touches
    the currently open project's saved_values. Smaller than setupEM's version
    of this dialog - no Frequencies tab (thermal has no frequency sweep), and
    its own Viewer tab only has the 3D field viewer preference (no Model Fit
    button or Palace solver status line here, unlike setupEM's fuller version
    of that tab).
    """

    def __init__(self, MainWindow):
        super().__init__(MainWindow)
        self.MainWindow = MainWindow
        self.app_name = MainWindow.APP_NAME
        self.setWindowTitle("Preferences")
        self.setMinimumWidth(420)

        outer_layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        outer_layout.addWidget(self.tabs)

        label_width = 260

        # (widget, key, default, kind) for every preference-backed field in this
        # dialog, so "Reset all to default" (see _reset_to_defaults()) can put
        # every widget back to its built-in default without hand-listing them
        # again separately - add_row() below appends "text" entries itself;
        # each standalone QCheckBox appends its own "bool" entry.
        self._reset_targets = []

        def add_row(form_layout, label_text, key, default):
            row = QHBoxLayout()
            label = QLabel(label_text)
            label.setFixedWidth(label_width)
            row.addWidget(label)
            edit = QLineEdit(str(get_preference(self.app_name, key, default)))
            # every preference is a default, not a required project input, so all fields look alike
            edit.setStyleSheet(EDIT_STYLE_OPTIONAL)
            row.addWidget(edit)
            form_layout.addLayout(row)
            self._reset_targets.append((edit, key, default, "text"))
            return edit

        # ---------- Files tab ----------
        files_widget = QWidget()
        files_form = QVBoxLayout(files_widget)
        files_form.setAlignment(Qt.AlignTop)

        xml_dir_row = QHBoxLayout()
        xml_dir_label = QLabel("XML file browser starts from")
        xml_dir_label.setFixedWidth(label_width)
        xml_dir_row.addWidget(xml_dir_label)
        self.xml_browse_dir_edit = QLineEdit(str(get_preference(self.app_name, "xml_browse_directory", "")))
        self.xml_browse_dir_edit.setStyleSheet(EDIT_STYLE_OPTIONAL)
        self.xml_browse_dir_edit.setPlaceholderText("(bundled with setupEM)")
        self.xml_browse_dir_edit.setToolTip(
            "Folder the XML Stackup File browse dialog starts from. "
            "Leave empty to use the XML files bundled with setupEM."
        )
        xml_dir_row.addWidget(self.xml_browse_dir_edit, 1)
        self.xml_browse_dir_btn = QPushButton("Browse ...")
        self.xml_browse_dir_btn.clicked.connect(self._browse_xml_default_dir)
        xml_dir_row.addWidget(self.xml_browse_dir_btn)
        files_form.addLayout(xml_dir_row)
        self._reset_targets.append((self.xml_browse_dir_edit, "xml_browse_directory", "", "text"))

        self.purpose_edit = add_row(files_form, "Default GDS layer purpose", "purpose", MainWindow.DEFAULT_PURPOSE)
        self.viamerge_edit = add_row(files_form, "Default via array merge distance (µm)", "merge_polygon_size",
                                     MERGE_POLYGON_SIZE_DEFAULT)
        # Import from *.py model writes back into the imported script, as setupEM always did
        self.confirm_reuse_checkbox = QCheckBox("When importing a *.py model: ask before writing over it")
        self.confirm_reuse_checkbox.setChecked(get_preference_bool(self.app_name, "confirm_reuse_import_filename", False))
        files_form.addWidget(self.confirm_reuse_checkbox)
        self._reset_targets.append((self.confirm_reuse_checkbox, "confirm_reuse_import_filename", False, "bool"))
        self.in_place_save_checkbox = QCheckBox("Save a script edited in place without asking before Create Mesh")
        self.in_place_save_checkbox.setChecked(get_preference_bool(self.app_name, "in_place_save_without_asking", True))
        files_form.addWidget(self.in_place_save_checkbox)
        self._reset_targets.append((self.in_place_save_checkbox, "in_place_save_without_asking", True, "bool"))

        files_form.addStretch()
        self.tabs.addTab(files_widget, "Files")

        # ---------- Ports tab ----------
        ports_widget = QWidget()
        ports_form = QVBoxLayout(ports_widget)
        ports_form.setAlignment(Qt.AlignTop)
        self.port_layer_min_edit = add_row(ports_form, "Auto-assign source layer range: min", "port_layer_min", "201")
        self.port_layer_max_edit = add_row(ports_form, "Auto-assign source layer range: max", "port_layer_max", "299")
        ports_form.addStretch()
        self.tabs.addTab(ports_widget, "Ports")

        # ---------- Mesh tab ----------
        mesh_widget = QWidget()
        mesh_form = QVBoxLayout(mesh_widget)
        mesh_form.setAlignment(Qt.AlignTop)
        self.refined_cellsize_edit = add_row(mesh_form, "Mesh size at heat sources (µm)", "refined_cellsize", "5")
        self.meshsize_max_edit = add_row(mesh_form, "Mesh cell maximum size (µm)", "meshsize_max", "100")
        self.margin_edit = add_row(mesh_form, "Dielectric stackup oversize margin (µm)", "margin", "100")
        mesh_form.addStretch()
        self.tabs.addTab(mesh_widget, "Mesh")

        # ---------- Viewer tab ----------
        # Just the one preference for now (unlike setupEM.py's fuller version of
        # this tab, which also has Model Fit / solver status line toggles that
        # don't apply here) - which viewer "View fields ..." opens.
        create_widget = QWidget()
        create_form = QVBoxLayout(create_widget)
        create_form.setAlignment(Qt.AlignTop)
        viewer_row = QHBoxLayout()
        viewer_label = QLabel("3D field viewer")
        viewer_label.setFixedWidth(label_width)
        viewer_row.addWidget(viewer_label)
        self.viewer_3d_combo = QComboBox()
        self.viewer_3d_combo.setStyleSheet(COMBO_STYLE_OPTIONAL)
        self.viewer_3d_combo.addItem("Built-in", "builtin")
        self.viewer_3d_combo.addItem("ParaView", "paraview")
        current_viewer = get_preference(self.app_name, "viewer_3d", "builtin")
        combo_index = self.viewer_3d_combo.findData(current_viewer)
        self.viewer_3d_combo.setCurrentIndex(combo_index if combo_index >= 0 else 0)
        viewer_row.addWidget(self.viewer_3d_combo)
        create_form.addLayout(viewer_row)
        self._reset_targets.append((self.viewer_3d_combo, "viewer_3d", "builtin", "combo"))
        create_form.addStretch()
        self.tabs.addTab(create_widget, "Viewer")

        # ---------- Units tab ----------
        units_widget = QWidget()
        units_form = QVBoxLayout(units_widget)
        units_form.setAlignment(Qt.AlignTop)
        unit_row = QHBoxLayout()
        unit_label = QLabel("Temperature unit")
        unit_label.setFixedWidth(label_width)
        unit_row.addWidget(unit_label)
        self.temperature_unit_combo = QComboBox()
        self.temperature_unit_combo.setStyleSheet(COMBO_STYLE_OPTIONAL)
        for key, text in TEMPERATURE_UNITS:
            self.temperature_unit_combo.addItem(text, key)
        self.temperature_unit_combo.setCurrentIndex(
            max(0, self.temperature_unit_combo.findData(MainWindow.temperature_unit())))
        self.temperature_unit_combo.setToolTip(
            "Unit of the temperatures you see and type: boundaries, results, field viewer, new thermal tables of "
            "the Stackup Editor. Settings files, model scripts and result files stay in kelvin.")
        unit_row.addWidget(self.temperature_unit_combo)
        unit_row.addStretch()
        units_form.addLayout(unit_row)
        self._reset_targets.append((self.temperature_unit_combo, TEMPERATURE_UNIT_PREFERENCE, "C", "combo"))
        units_form.addStretch()
        self.tabs.addTab(units_widget, "Units")

        # ---------- Simplify GDS tab ----------
        simplify_widget = QWidget()
        simplify_form = QVBoxLayout(simplify_widget)
        simplify_form.setAlignment(Qt.AlignTop)
        self.simplify_max_hole_area_edit = add_row(
            simplify_form, "Maximum cutout area to remove (µm²)", "simplify_max_hole_area", "1")
        self.simplify_max_hole_area_edit.setPlaceholderText("blank = remove all cutouts")
        self.simplify_fill_maxsize_edit = add_row(
            simplify_form, "Maximum floating fill size (µm)", "simplify_fill_maxsize", "20")
        self.simplify_fill_maxsize_edit.setPlaceholderText("blank = no size limit")
        self.simplify_excluded_layers_edit = add_row(
            simplify_form, "Layers excluded from simplification", "simplify_excluded_layers", "")
        self.simplify_excluded_layers_edit.setPlaceholderText("e.g. 10,11 - blank = none")
        self.simplify_merge_per_layer_checkbox = QCheckBox("Merge polygons per layer")
        self.simplify_merge_per_layer_checkbox.setChecked(
            get_preference_bool(self.app_name, "simplify_merge_per_layer", True))
        simplify_form.addWidget(self.simplify_merge_per_layer_checkbox)
        self._reset_targets.append((self.simplify_merge_per_layer_checkbox, "simplify_merge_per_layer", True, "bool"))
        simplify_form.addStretch()
        self.tabs.addTab(simplify_widget, "Simplify GDS")

        # widen enough that every tab label fits without scroll arrows - a fixed
        # pixel guess doesn't survive different fonts/DPI scaling, so measure the
        # actual tab bar instead, now that every tab has been added
        self.setMinimumWidth(max(420, self.tabs.tabBar().sizeHint().width() + 40))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        # ResetRole: Qt places this on the opposite side from Ok/Cancel's
        # Accept/Reject roles (the left, on every style this app runs under),
        # matching the "very left side, near Ok/Cancel" placement asked for -
        # no separate layout needed, the button box's own role logic handles it
        self.reset_button = buttons.addButton("Reset all to default", QDialogButtonBox.ResetRole)
        self.reset_button.clicked.connect(self._reset_to_defaults)
        outer_layout.addWidget(buttons)

    def _browse_xml_default_dir(self):
        start = self.xml_browse_dir_edit.text() or os.path.join(os.path.dirname(__file__), "data")
        directory = QFileDialog.getExistingDirectory(self, "Select Default XML Folder", start)
        if directory:
            self.xml_browse_dir_edit.setText(directory)

    def _reset_to_defaults(self):
        confirm = QMessageBox.question(
            self, "Reset Preferences",
            "Reset all Preferences to their built-in defaults?\n\n"
            "This clears every value you've changed here - it cannot be undone.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return
        clear_preferences(self.app_name)
        for widget, _key, default, kind in self._reset_targets:
            if kind == "text":
                widget.setText(str(default))
            elif kind == "bool":
                widget.setChecked(bool(default))
            elif kind == "combo":
                combo_index = widget.findData(default)
                widget.setCurrentIndex(combo_index if combo_index >= 0 else 0)
        # live-apply immediately (matches what accept() does), so the running
        # app reflects the reset right away rather than needing OK afterward
        self.MainWindow.create_model_tab._update_viewer_button_label()

    def accept(self):
        # via-merge distance and the two mesh sizes must parse as numbers; purpose is
        # stored as free text, same tolerant convention the Files tab itself uses
        try:
            float(self.viamerge_edit.text())
            float(self.refined_cellsize_edit.text())
            float(self.meshsize_max_edit.text())
            if float(self.margin_edit.text()) < 0:
                raise ValueError
        except Exception:
            QMessageBox.warning(self, "Error", "Not a valid numeric value")
            return
        try:
            port_layer_min = int(self.port_layer_min_edit.text())
            port_layer_max = int(self.port_layer_max_edit.text())
        except Exception:
            QMessageBox.warning(self, "Error", "Not a valid value in the Ports tab")
            return
        if port_layer_min > port_layer_max:
            QMessageBox.warning(self, "Error", "Ports: min layer must not be greater than max layer")
            return

        set_preference(self.app_name, "purpose", self.purpose_edit.text())
        set_preference(self.app_name, "merge_polygon_size", self.viamerge_edit.text())
        set_preference(self.app_name, "in_place_save_without_asking", self.in_place_save_checkbox.isChecked())
        set_preference(self.app_name, "confirm_reuse_import_filename", self.confirm_reuse_checkbox.isChecked())
        set_preference(self.app_name, "xml_browse_directory", self.xml_browse_dir_edit.text())
        set_preference(self.app_name, "port_layer_min", self.port_layer_min_edit.text())
        set_preference(self.app_name, "port_layer_max", self.port_layer_max_edit.text())
        set_preference(self.app_name, "refined_cellsize", self.refined_cellsize_edit.text())
        set_preference(self.app_name, "meshsize_max", self.meshsize_max_edit.text())
        set_preference(self.app_name, "margin", self.margin_edit.text())
        set_preference(self.app_name, "simplify_max_hole_area", self.simplify_max_hole_area_edit.text())
        set_preference(self.app_name, "simplify_fill_maxsize", self.simplify_fill_maxsize_edit.text())
        set_preference(self.app_name, "simplify_excluded_layers", self.simplify_excluded_layers_edit.text())
        set_preference(self.app_name, "simplify_merge_per_layer", self.simplify_merge_per_layer_checkbox.isChecked())
        set_preference(self.app_name, "viewer_3d", self.viewer_3d_combo.currentData())
        set_preference(self.app_name, TEMPERATURE_UNIT_PREFERENCE, self.temperature_unit_combo.currentData())

        # live update, no restart needed
        self.MainWindow.create_model_tab._update_viewer_button_label()
        self.MainWindow.thermal_tab.set_temperature_unit(self.temperature_unit_combo.currentData())

        super().accept()


# ---------- Thermal conductivity color scale (stackup preview) ----------
#
# Log10 scale clipped to [THERMAL_COND_MIN, THERMAL_COND_MAX] W/(m*K) - covers
# typical metals/vias/silicon (~50-400); materials below THERMAL_COND_MIN
# (air ~0.026, many dielectrics ~0.3-0.5) clip to the same pale color as
# THERMAL_COND_MIN itself, since nothing below ~1 W/(m*K) needed to be told
# apart in practice. Warm-family hue sweep (yellow -> orange -> red) plus a
# saturation ramp, rather than a cold-to-hot two-color gradient - value is
# kept at maximum and saturation moderate throughout so the black text
# labels drawn on top of these shapes (metal/dielectric name, kappa value)
# stay legible everywhere on the scale, not just at the pale end.
#
# A plain linear map of log10(k) to hue/saturation left 50-400 W/(m*K) (most
# real metals/vias/silicon) looking nearly identical: that whole decade-and-a-
# bit only covers about the top third of the full log range, so a linear ramp
# spends most of its visual range on values that don't need distinguishing.
# _WEIGHT bends the normalized position with a power curve (t**_WEIGHT)
# before mapping to hue/saturation, shifting more of the visible change into
# the upper end of the range at the cost of compressing the low end further.

THERMAL_COND_MIN = 1.0
THERMAL_COND_MAX = 400.0
_THERMAL_HUE_LOW = 45 / 360.0    # yellow-orange - mild/insulating
_THERMAL_HUE_HIGH = 0 / 360.0    # red - highly conductive
_WEIGHT = 2.0  # >1 biases the color change toward the high end of the range

DIELECTRIC_ALPHA = 95   # dielectric slabs stay fairly translucent
METAL_ALPHA = 210       # metals/vias render more solid/opaque than dielectrics

def thermal_conductivity_to_color(thermalcond, alpha=DIELECTRIC_ALPHA):
    """QColor for a material's thermalcond (W/(m*K)) on the log10 scale above.
    thermalcond <= 0 (util_stackup_reader.py's default when a material's XML
    has no ThermalConductivity= attribute - never None, but not a real
    measurement either) gets a distinct flat white instead of being silently
    clamped into the scale as if it were an extreme insulator.
    """
    if thermalcond is None or thermalcond <= 0:
        return QColor(255, 255, 255, alpha)
    k = min(max(thermalcond, THERMAL_COND_MIN), THERMAL_COND_MAX)
    t = ((math.log10(k) - math.log10(THERMAL_COND_MIN))
         / (math.log10(THERMAL_COND_MAX) - math.log10(THERMAL_COND_MIN)))
    t_weighted = t ** _WEIGHT
    hue = _THERMAL_HUE_LOW + (_THERMAL_HUE_HIGH - _THERMAL_HUE_LOW) * t_weighted
    saturation = 0.12 + 0.55 * t_weighted
    color = QColor.fromHsvF(hue, saturation, 1.0)
    color.setAlpha(alpha)
    return color


# room temperature reference point for coloring a table-based material (its
# thermalcond is temperature-dependent, not one fixed number) - distinct from
# THERMAL_COND_MAX above despite the same numeral: this is a temperature in
# Kelvin, that one a conductivity ceiling in W/(m*K).
THERMAL_TABLE_REFERENCE_TEMPERATURE_K = 300.0

def _directional_thermal(material):
    """(lateral, vertical) thermal_conductivity_spec of a material whose thermal conductivity differs by
    direction (ThermalConductivity.xy/.z in the stackup), else None."""
    specs = getattr(material, "thermal_xyz", None)
    if specs is None or not material.thermal_is_directional():
        return None
    return specs[0], specs[2]


def _table_value_at_reference(table):
    points = sorted(table.points)
    if len(points) == 1:
        return points[0][1]
    temps = [p[0] for p in points]
    values = [p[1] for p in points]
    interp = interp1d(temps, values, bounds_error=False, fill_value=(values[0], values[-1]))
    return float(interp(THERMAL_TABLE_REFERENCE_TEMPERATURE_K))


def _thermal_conductivity_for_color(material):
    """The effective thermalcond (W/(m*K)) to color `material` by: its own
    scalar value, or - for a temperature-dependent table
    (thermaltablename set) - the table's value at/near room temperature,
    linearly interpolated and clamped to the table's own range (never
    extrapolated beyond the measured points). A material whose conductivity
    differs by direction is colored by its vertical (z) value."""
    if material is None:
        return None
    directional = _directional_thermal(material)
    if directional is not None:
        vertical = directional[1]
        if vertical.is_table():
            return _table_value_at_reference(vertical.table) if vertical.table is not None and vertical.table.points else None
        return vertical.value
    if material.thermaltablename and material.thermaltable is not None and material.thermaltable.points:
        points = sorted(material.thermaltable.points)
        if len(points) == 1:
            return points[0][1]
        temps = [p[0] for p in points]
        values = [p[1] for p in points]
        interp = interp1d(temps, values, bounds_error=False,
                           fill_value=(values[0], values[-1]))
        return float(interp(THERMAL_TABLE_REFERENCE_TEMPERATURE_K))
    return material.thermalcond


def _thermal_conductivity_label(material):
    """Stackup preview label: 'κ=table' for a temperature-dependent table
    (thermaltablename set, for dielectrics, metals and vias alike), else
    the scalar thermalcond."""
    if material is None:
        return ""
    directional = _directional_thermal(material)
    if directional is not None:
        lateral, vertical = (("table" if spec.is_table() else f"{spec.value:.1f}") for spec in directional)
        return f"κ xy={lateral}, z={vertical}"
    if material.thermaltablename:
        return "κ=table"
    return f'κ={material.thermalcond:.1f}'


class ThermalConductivityLegend(QWidget):
    """Compact colorbar + tick labels for the stackup preview's conductivity
    color scale, shown next to it (setupThermal only - see
    MainWindow.stackup_color_legend())."""

    TICK_VALUES = [1, 10, 100, 400]

    # explicit row heights, stacked top to bottom with no overlap - the title
    # previously shared the same vertical band as the tick labels (both
    # centered on the widget), so a tick label near the horizontal middle
    # (e.g. "10" or "100") visually collided with the title text
    _TOP_MARGIN = 4
    _BAR_HEIGHT = 16
    _TICK_MARK_HEIGHT = 4
    _TICK_LABEL_HEIGHT = 14
    _ROW_GAP = 2
    _TITLE_HEIGHT = 14

    def __init__(self):
        super().__init__()
        self.setFixedHeight(
            self._TOP_MARGIN + self._BAR_HEIGHT + self._TICK_MARK_HEIGHT
            + self._TICK_LABEL_HEIGHT + self._ROW_GAP + self._TITLE_HEIGHT + self._TOP_MARGIN)
        self.setMinimumWidth(220)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        bar_top = self._TOP_MARGIN
        bar_bottom = bar_top + self._BAR_HEIGHT
        tick_mark_bottom = bar_bottom + self._TICK_MARK_HEIGHT
        tick_label_top = tick_mark_bottom
        title_top = tick_label_top + self._TICK_LABEL_HEIGHT + self._ROW_GAP

        # horizontal inset wide enough that the end ticks' centered labels
        # ("1", "400") stay fully inside the widget instead of overhanging
        # past its left/right edges
        bar_rect = self.rect().adjusted(18, 0, -18, 0)
        bar_rect.setTop(bar_top)
        bar_rect.setBottom(bar_bottom)
        gradient = QLinearGradient(bar_rect.left(), 0, bar_rect.right(), 0)
        steps = 20
        for i in range(steps + 1):
            t = i / steps
            k = THERMAL_COND_MIN * (THERMAL_COND_MAX / THERMAL_COND_MIN) ** t
            color = thermal_conductivity_to_color(k)
            color.setAlpha(255)  # opaque in the legend - no shape underneath to blend with
            gradient.setColorAt(t, color)
        painter.fillRect(bar_rect, gradient)
        painter.setPen(QPen(Qt.black))
        painter.drawRect(bar_rect)

        log_min, log_max = math.log10(THERMAL_COND_MIN), math.log10(THERMAL_COND_MAX)
        for value in self.TICK_VALUES:
            t = (math.log10(value) - log_min) / (log_max - log_min)
            x = bar_rect.left() + t * bar_rect.width()
            painter.drawLine(int(x), bar_bottom, int(x), tick_mark_bottom)
            label = f"{value:g}"
            painter.drawText(int(x) - 15, tick_label_top, 30, self._TICK_LABEL_HEIGHT,
                              Qt.AlignHCenter | Qt.AlignTop, label)

        painter.drawText(QRect(0, title_top, self.width(), self._TITLE_HEIGHT),
                          Qt.AlignHCenter | Qt.AlignTop, "Thermal conductivity κ, W/(m·K)")


# ---------- MAIN WINDOW ----------


class MainWindow(MainWindowBase):
    APP_NAME = APP_NAME
    LAYOUT_OBJECTS = "heat sources with their powers, boundaries"
    MODEL_KIND = MODEL_KIND_THERMAL
    # IHP npn cells draw the silicon around each emitter on Activ.mask (1/20), not Activ: without it the heat
    # sources sit in oxide
    DEFAULT_PURPOSE = "0, 20"
    CONFIG_SUFFIX = CONFIG_SUFFIX

    def stackup_simulator(self):
        return "FEM_thermal"

    def __init__(self):
        super().__init__()

        # this MainWindow's saved_values dict, shared with the module-level
        # saved_values global (same dict object) so both stay in sync
        self.saved_values = saved_values

        Title = APP_NAME + ' for Elmer Thermal'

        self.setWindowTitle(Title)
        self.setGeometry(100, 100, 750, 700)

        # --- Menu Bar ---
        self.create_menu_bar()

        # --- Central Widget ---
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)

        self.tabs_widget = QTabWidget()
        self.tabs_widget.setTabPosition(QTabWidget.North)
        self.tabs_widget.setMovable(False)

        # Tabs
        self.file_tab = FileInputTab(self)
        self.thermal_tab = PortsTab(self)
        self.mesh_tab = MeshTab(self)
        self.create_model_tab = CreateModelTab(self)
        self.modeleditor_tab = ModelEditorTab(self)

        # Add tabs
        self.tabs_widget.addTab(self.file_tab, "Input Files")
        self.tabs_widget.addTab(self.thermal_tab, "Thermal Sources + Boundaries")
        self.tabs_widget.addTab(self.mesh_tab, "Mesh")
        self.tabs_widget.addTab(self.create_model_tab, "Create Model")
        self.tabs_widget.addTab(self.modeleditor_tab, "Code")

        self.apply_tab_header_colors()
        self._previous_index = 0
        self.tabs_widget.currentChanged.connect(self.on_tab_change)
        main_layout.addWidget(self.tabs_widget)

        # Stackup data from XML, used when showing stackup viewer
        self.materials_list = None
        self.dielectrics_list = None
        self.metals_list = None

        # 3D Field Result Viewer window (PyVista), lazily created - see
        # CreateModelTab.open_field_viewer()
        self.field_viewer_window = None

        # Load all saved data into tabs
        self.load_all_tabs()

        # size and position of the last session
        self._restore_window_layout()

    # ---------- Menu actions ----------

    def create_additional_tools_actions(self, tools_menu):
        # Elmer's thermal smoke test (gds2palace's check_elmer --thermal-only), see solver_check.py
        tools_menu.addSeparator()
        self.check_elmer_action = QAction("Check Elmer Installation...", self)
        self.check_elmer_action.setToolTip("Solve a small thermal model with ElmerGrid and ElmerSolver and compare "
                                           "with stored results. Without Elmer, it says how to install it.")
        self.check_elmer_action.triggered.connect(lambda: self.check_solver_installation("Elmer", thermal_only=True))
        tools_menu.addAction(self.check_elmer_action)

    def show_version(self):
        setupEM_version = self.get_setupEM_version()
        gds2palace_version = self.get_gds2palace_version()
        version_info = f"Installed:\nsetupEM {setupEM_version}\ngds2palace {gds2palace_version}"

        # get latest available version information
        latest_setupThermal = self.get_latest_version("setupThermal")
        latest_gds2palace = self.get_latest_version("gds2palace")
        latest_info = f"Latest version:\nsetupEM {latest_setupThermal}\ngds2palace : {latest_gds2palace}"
        version_info = version_info + '\n\n' + latest_info
        upgrade_info = "\n\nYou can update using\n  pip install gds2palace --upgrade\n  pip install setupThermal --upgrade\nafter exiting this program"

        QMessageBox.information(self,"Version information",version_info + upgrade_info)


    # get_latest_version() lives in MainWindowBase (setup_common.py), which
    # also bounds the PyPI request with a timeout and try/except


    # ---------- Native config (*.tsimcfg) / Python import hooks ----------
    def apply_native_config_data(self, data):
        # update thermal objects, they are separate from the other internal data
        self.thermal_tab.update_thermalobjects_from_JSON (data.get("thermal", []))

    def apply_layout_objects(self, data):
        self.thermal_tab.update_thermalobjects_from_JSON(data.get("thermal", []))

    def apply_python_import_data(self, file_path):
        # read thermal object assignments in workflow syntax for gds2palace Python code;
        # ScriptModel also reads definitions written over several lines and is what
        # preserve mode patches, so both see the same objects
        try:
            model = ScriptModel.from_file(file_path)
        except (SyntaxError, ValueError, OSError, UnicodeDecodeError):
            model = None
        probe = getattr(self, "_import_probe", None)
        if probe is not None:
            # Import ran the script: every object the model has, also ones made in a loop
            heatsource_defs = [dict(args) for kind, args in probe.thermal if kind == "heatsource"]
            consttemp_defs = [dict(args) for kind, args in probe.thermal if kind == "constanttemp"]
        elif model is not None:
            heatsource_defs = [dict(c.args) for c in model.thermal if c.static and c.kind == "heatsource"]
            consttemp_defs = [dict(c.args) for c in model.thermal if c.static and c.kind == "constanttemp"]
            # reported in the import message (see load_configuration_from_file())
            for c in model.thermal:
                if not c.static:
                    name = "a heat source" if c.kind == "heatsource" else "a constant temperature"
                    self._import_notes.append((name, c.reason))
        else:
            heatsource_defs, consttemp_defs  = parse_python_thermal_definitions(file_path)
        self.thermal_tab.update_thermalobjects_from_python (heatsource_defs, consttemp_defs)

    def native_config_extra_struct(self):
        return {"thermal": thermal_objects_to_struct(thermal_objects)}

    # ---------- Preserve mode hooks (see MainWindowBase) ----------
    PRESERVE_TOOLS = ("elmer_thermal",)

    # fields to grey out when the script edited in place computes the setting
    SETTING_WIDGETS = {
        "GdsFile": ("file_tab", ["gds_file_edit"]),
        "SubstrateFile": ("file_tab", ["XML_file_edit"]),
        "cellname": ("file_tab", ["cellname_box"]),
        "purpose": ("file_tab", ["purpose_edit"]),
        "merge_polygon_size": ("file_tab", ["viamerge_edit"]),
        "preprocess_gds": ("file_tab", ["preprocess_gds_checkbox"]),
        "fill_factor_correction": ("file_tab", ["fill_factor_box"]),
        "variable_overrides": ("file_tab", ["variable_overrides_table"]),
        "refined_cellsize": ("mesh_tab", ["refinement_edit"]),
        "refined_cellsize_override": ("mesh_tab", ["refined_override_btn"]),
        "meshsize_max": ("mesh_tab", ["cells_maxsize_edit"]),
        "margin": ("mesh_tab", ["margins_edit", "margin_override_btn"]),
        "iterative": ("mesh_tab", ["solver_box"]),
        "heat_flux_output": ("mesh_tab", ["heat_flux_checkbox"]),
    }

    def preserve_objects(self):
        objects = []
        for obj in thermal_objects.objects:
            if isinstance(obj, simulation_setup.heatsource):
                objects.append({"type": "heatsource", "power": obj.power,
                                "source_layernum": obj.source_layernum, "target_layername": obj.target_layername})
            elif isinstance(obj, simulation_setup.constanttemp):
                objects.append({"type": "constanttemp", "temp": obj.temp,
                                "source_layernum": obj.source_layernum, "target_layername": obj.target_layername})
        return objects

    def preserve_object_kwargs(self, baseline_objects, current_objects):
        return {"baseline_thermal": baseline_objects, "current_thermal": current_objects}

    def preserve_create_call(self):
        return "create_elmer_thermal"

    def update_target_layer_choices(self, metals_list):
        self.thermal_tab.update_layers(metals_list)

    def refresh_source_layer_hints(self):
        self.thermal_tab.refresh_missing_layer_annotations()
        self.thermal_tab.portslist_selection_changed()


    # ---------- Layout Preview hook ----------
    def get_layout_preview_markers(self):
        # flush the thermal tab's current table edits first, so the preview
        # reflects unsaved edits without requiring a tab switch
        self.thermal_tab.save_values()
        markers = thermal_objects_to_struct(thermal_objects)
        for marker in markers:
            if marker["type"] == "source":
                marker["kind"] = "source"
                marker["group"] = "Sources"
            else:
                marker["kind"] = "boundary"
                marker["group"] = "Boundaries"
        return markers


    # ---------- Preferences dialog hook ----------
    def open_preferences_dialog(self):
        dialog = PreferencesDialog(self)
        dialog.exec()
        dialog.deleteLater()  # same as setupEM.MainWindow.open_preferences_dialog (PySide6 6.12 exit crash there)


    # ---------- Stackup preview hooks (thermal conductivity) ----------
    def stackup_dielectric_color(self, material):
        return thermal_conductivity_to_color(_thermal_conductivity_for_color(material))

    def stackup_metal_color(self, material):
        return thermal_conductivity_to_color(_thermal_conductivity_for_color(material), alpha=METAL_ALPHA)

    def stackup_color_legend(self):
        return ThermalConductivityLegend()

    def stackup_dielectric_label(self, dielectric, material):
        return _thermal_conductivity_label(material)

    def stackup_metal_label(self, metal, material, is_sheet):
        if is_sheet:
            return ""
        else:
            return _thermal_conductivity_label(material)

    def stackup_via_label_suffix(self, metal, material):
        return "   " + _thermal_conductivity_label(material)


def parse_python_thermal_definitions (file_path):
    # parse the port assignment from Python code for ElmerThermal
    #
    # thermal_objects = simulation_setup.all_thermal_objects()
    # thermal_objects.add_heatsource(simulation_setup.heatsource(power=0.05,source_layernum=201, target_layername='Activ'))
    # thermal_objects.add_consttemp(simulation_setup.constanttemp(temp=300,source_layernum=202, target_layername='ABOVE_PASSIVATION'))target_name
    #
    # return value are two lists of dictionaries, one dict for each thermal object

    # Function to parse the arguments inside simulation_port(...)
    def parse_args(arg_str):
        args = {}
        # Wrap the arguments into a fake function call so AST can parse it
        expr = ast.parse(f"f({arg_str})", mode='eval')
        for kw in expr.body.keywords:
            args[kw.arg] = ast.literal_eval(kw.value)  # safely evaluate literals
        return args

    # List to store parsed ports
    heatsource_defs = []
    consttemp_defs  = []

    # Read your input file line by line
    with open(file_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if ".heatsource(" in line:
                start = line.index(".heatsource(") + len(".heatsource(")
                inside = line[start:].rstrip(") \n")  # remove trailing ')'
                heatsource_defs.append(parse_args(inside))

            if ".constanttemp(" in line:
                start = line.index(".constanttemp(") + len(".constanttemp(")
                inside = line[start:].rstrip(") \n")  # remove trailing ')'
                consttemp_defs.append(parse_args(inside))

    return heatsource_defs, consttemp_defs




# ---------- RUN APP ----------

def parse_arguments(argv=None):
    """The command line. Read before Qt starts, so that --help, --version and a wrong argument need no display;
    a file that cannot be opened ends here with a message on stderr and exit code 2."""
    parser = argparse.ArgumentParser(prog=APP_NAME, description="Set up Elmer thermal models with gds2palace")
    parser.add_argument("-gdsfile",  type=str, default = '', help="GDSII file to read")
    parser.add_argument("-xmlfile",  type=str, default = '', help="XML stackup file to read")
    parser.add_argument("-simcfg",   type=str, default = '', help="*.tsimcfg file that is loaded prior to reading files")
    add_version_argument(parser)
    args = parser.parse_args(argv)
    errors = start_file_errors(APP_NAME, args.simcfg, args.gdsfile, args.xmlfile)
    if errors:
        parser.error("\n".join(errors))
    return args


def open_main_window(args):
    """The main window with the files of the command line loaded."""
    win = MainWindow()
    win.show()

    if args.simcfg != '':
        # read configuration first, before reading the other files
        win.load_configuration_from_file(args.simcfg)

    if args.xmlfile !=  '':
        win.file_tab.set_XML_file(args.xmlfile)
        win.read_XML()

    if args.gdsfile !=  '':
        win.file_tab.set_gds_file(args.gdsfile)

    return win


def main():
    args = parse_arguments()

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
        app.setStyle(QStyleFactory.create("Windows"))

    win = open_main_window(args)  # noqa: F841 (kept alive until the event loop ends)

    sys.exit(app.exec())

if __name__ == "__main__":
    main()
