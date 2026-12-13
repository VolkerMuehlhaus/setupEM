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
layout_preview.py

Layout Preview window (Tools > Layout Preview...): draws the 2D GDSII shapes
gds2palace's own reader would process for the current Input Files tab
settings (GDS file, cell name, datatype/purpose filter), in z (stackup)
order, colored per the stackup XML's material colors. "Marker" shapes - from
MainWindow.get_layout_preview_markers(): EM ports for setupEM, thermal
sources/constant-temperature boundaries for setupThermal - are drawn on top,
highlighted, labeled, and grouped separately (own legend section per kind).
"""

import os, io, contextlib
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QWidget, QPushButton, QLabel,
    QScrollArea, QCheckBox, QMessageBox, QGraphicsView, QGraphicsScene,
    QGraphicsItem, QGraphicsPolygonItem, QGraphicsSimpleTextItem,
    QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsLineItem, QGraphicsPixmapItem, QSlider,
    QSplitter, QApplication,
    )
from PySide6.QtGui import (
    QColor, QBrush, QPen, QPolygonF, QPainter, QFont, QPainterPath, QTransform,
    QShortcut, QKeySequence,
    )
from PySide6.QtCore import Qt, QPointF, QLineF, QRectF, Signal

from gds2palace import gds_reader, stackup_reader

if __package__ in (None, ""):
    import gds_hierarchy_scan
else:
    from . import gds_hierarchy_scan

DEFAULT_LAYER_COLOR = "#a0a0a0"   # stackup_material.color has no default (None) if XML omits Color=
PEC_LAYER_COLOR = "#b4dcff"       # matches setup_common.PEC_MATERIAL_COLOR's soft blue
PORT_OUTLINE_COLOR = "#ff33ff"
PORT_FILL_COLOR = QColor(255, 51, 255, 100)
SOURCE_OUTLINE_COLOR = "#ff8800"      # orange: thermal heat source
SOURCE_FILL_COLOR = QColor(255, 136, 0, 100)
BOUNDARY_OUTLINE_COLOR = "#33ccff"    # cyan: thermal constant-temperature boundary
BOUNDARY_FILL_COLOR = QColor(51, 204, 255, 100)
# a z-directed via port's (or a thermal source/boundary's) GDS marker polygon
# is often a zero-width sliver in one axis (a line, not a rectangle) - draw its
# outline with this fixed device-pixel width (a cosmetic pen, so it does not
# grow/shrink with canvas zoom) so it stays visible instead of vanishing,
# without faking the underlying geometry
MARKER_OUTLINE_WIDTH = 3
# initial layer-opacity slider position
DEFAULT_LAYER_OPACITY_PERCENT = 70

# the simulation box around the layout (setupEM only): one frame, not to scale, at a fixed fraction of
# the layout size on each side with dielectric oversize or air; a port wall is a heavy line on the
# layout edge. The labels carry the real numbers, a click on one opens the Simulation Box Sides dialog.
BOX_FRAME_COLOR = "#f2c14e"
PORT_WALL_COLOR = "#ffffff"
BOX_FRAME_OFFSET = 0.12
UNIFORM_END_COLOR = "#8be28b"     # where the cross-section at a port wall stops being uniform

# above this many polygons on the selected layers/purpose, refresh() warns
# before actually reading the GDS - gds_reader.read_gds() flattens the whole
# cell hierarchy (expanding every array/reference into real geometry) and
# then this window builds one QGraphicsPolygonItem per polygon, either of
# which can take a very long time (or exhaust memory) for a layout with
# dense fill/via arrays, long before the window becomes responsive again
POLYGON_COUNT_WARNING_THRESHOLD = 50000


def _estimate_polygon_count(gds_path, cellname, layernumbers, purposelist):
    """Thin wrapper around gds_hierarchy_scan.estimate_polygon_count() - see
    that function's docstring for the "walk the hierarchy, don't flatten it"
    approach. Kept as a module-level name here since refresh() below already
    calls it that way.
    """
    return gds_hierarchy_scan.estimate_polygon_count(gds_path, cellname, layernumbers, purposelist)

# cross-window highlight (see set_highlighted_layer()): a layer selected in the
# Stackup Preview/Editor gets this outline + hatch fill, above every regular
# layer but *below* every port/source/boundary marker (those must stay
# visible on top no matter what) - its actual z-value is computed per refresh()
# in self._highlight_zvalue, since it depends on how many layers are drawn.
# White (not red) since it's the one color none of the layer/marker palettes
# above use, so it reads clearly against any of them and the dark background.
HIGHLIGHT_COLOR = "white"
HIGHLIGHT_WIDTH = 3
HIGHLIGHT_ZVALUE = 100000

# legend section order for "marker" groups (see get_layout_preview_markers());
# a group only appears if the current app/data actually has items for it
MARKER_GROUP_ORDER = ["Ports", "Sources", "Boundaries"]
# per-marker-kind (fill, outline) colors, keyed by the "kind" tag each marker
# dict carries (see MainWindowBase.get_layout_preview_markers() docstring)
MARKER_STYLES = {
    "port": (PORT_FILL_COLOR, PORT_OUTLINE_COLOR),
    "source": (SOURCE_FILL_COLOR, SOURCE_OUTLINE_COLOR),
    "boundary": (BOUNDARY_FILL_COLOR, BOUNDARY_OUTLINE_COLOR),
}


def _format_value(value, unit):
    return f"{float(value):g} {unit}"


_POWER_PREFIXES = ((1e3, "k"), (1.0, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p"))


def format_power(value):
    """A power in W with the SI prefix that fits and three significant digits: 0.00595186 -> "5.95 mW",
    8.25e-05 -> "82.5 µW", 0 -> "0 W". The short form for the preview's labels and legend."""
    value = float(value)
    if value == 0 or value != value:
        return f"{value:g} W"
    for index, (scale, prefix) in enumerate(_POWER_PREFIXES):
        # 999.6 mW would round to "1e+03 mW": such a value takes the next larger prefix
        if abs(value) >= scale * 0.9995 or index == len(_POWER_PREFIXES) - 1:
            return f"{float(f'{value / scale:.3g}'):g} {prefix}W"

# in-plane port directions -> (dx, dy) unit vector in *scene* coordinates (y
# already flipped vs. GDS, matching _polygon_points()'s float(-y) convention -
# GDS +Y is "up", which is -y in scene/screen space). Z/-Z (via ports) have no
# entry here - a through-plane direction has no meaningful in-plane arrow.
_DIRECTION_VECTORS = {
    "X": (1, 0), "-X": (-1, 0),
    "Y": (0, -1), "-Y": (0, 1),
}


def _direction_vector(direction):
    return _DIRECTION_VECTORS.get(str(direction).strip().upper())


def _signed_direction(direction):
    """Compact direction with an explicit sign, e.g. "Z" -> "+Z" (a stored
    direction always has a sign for the negative case already, but not for
    the implied-positive case) - kept short for the legend list.
    """
    direction = str(direction).strip().upper()
    if direction.startswith("-") or direction.startswith("+"):
        return direction
    return "+" + direction if direction else direction


def _arrow_path(dx, dy, length=27, head_size=9):
    """An open arrow shape (shaft + V head) centered on (0, 0) and pointing
    towards (dx, dy), in local item coordinates - paired with
    ItemIgnoresTransformations, this keeps the arrow a fixed pixel size
    regardless of canvas zoom, same as the port label.
    """
    half = length / 2
    tail_x, tail_y = -dx * half, -dy * half
    tip_x, tip_y = dx * half, dy * half
    back_x, back_y = tip_x - dx * head_size, tip_y - dy * head_size
    perp_x, perp_y = -dy * head_size * 0.5, dx * head_size * 0.5

    path = QPainterPath()
    path.moveTo(tail_x, tail_y)
    path.lineTo(tip_x, tip_y)
    path.lineTo(back_x + perp_x, back_y + perp_y)
    path.moveTo(tip_x, tip_y)
    path.lineTo(back_x - perp_x, back_y - perp_y)
    return path


VIA_POSITIVE_COLOR = PORT_OUTLINE_COLOR  # pink/magenta: +Z, current out of the page
VIA_NEGATIVE_COLOR = "#3399ff"           # blue: -Z, current into the page


def _via_port_is_tube(size_x, size_y):
    """True if gds2palace makes a tube port (four side walls) from a via port shape of this size:
    gds2palace 0.12.0 and newer, for a shape whose short side is more than 10 % of its long side.
    Always False with an older gds2palace, which makes one sheet from any shape."""
    try:
        from gds2palace import simulation_setup
        return bool(simulation_setup.via_port_is_tube(size_x, size_y))
    except (ImportError, AttributeError):
        return False


def _via_marker_items(negative):
    """Graphics item for a Z/-Z via port's marker: a filled circle at the port
    location - pink for current out of the page (+Z), blue for into the page
    (-Z). Positioned/parented by the caller, same as the in-plane marker.
    """
    color = QColor(VIA_NEGATIVE_COLOR if negative else VIA_POSITIVE_COLOR)
    circle = QGraphicsEllipseItem(-9, -9, 18, 18)
    circle.setBrush(QBrush(color))
    circle.setPen(Qt.NoPen)
    return [circle]


def _plain_marker_items(color):
    """Graphics item for a thermal source/boundary's marker: a plain filled
    circle at the location, no direction/polarity indicator - thermal objects
    have no orientation to show, unlike EM ports.
    """
    circle = QGraphicsEllipseItem(-9, -9, 18, 18)
    circle.setBrush(QBrush(QColor(color)))
    circle.setPen(Qt.NoPen)
    return [circle]


def _material_qcolor(material, materialname=None):
    if material is None and materialname is not None and \
            materialname.strip().upper() == stackup_reader.PEC_MATERIAL_NAME.upper():
        return QColor(PEC_LAYER_COLOR)
    color = getattr(material, "color", None) if material is not None else None
    if not color:
        return QColor(DEFAULT_LAYER_COLOR)
    return QColor(color if color.startswith("#") else "#" + color)


class _VisibilityGroup:
    """A plain (non-scene) grouping of graphics items that a single legend
    checkbox shows/hides together. Deliberately not a QGraphicsItemGroup: its
    marker/label items use ItemIgnoresTransformations (see refresh() below),
    and Qt documents that flag as unreliable on an item whose parent doesn't
    also carry it - so members stay direct top-level scene items instead, and
    this class just applies setVisible()/setZValue() to each individually.
    """

    def __init__(self):
        self.items = []

    def add(self, item):
        self.items.append(item)

    def setVisible(self, visible):
        for item in self.items:
            item.setVisible(visible)

    def setZValue(self, z):
        for item in self.items:
            item.setZValue(z)


class _ClickableLegendRow(QWidget):
    """A legend row for a drawn layer (not a marker group) that can be clicked
    to select/deselect that layer - anywhere except the visibility checkbox,
    which keeps its own click for show/hide. The swatch/label children are
    WA_TransparentForMouseEvents so a click on them still reaches this widget.
    """

    clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


MEASURE_COLOR = "#ffff00"
# a left-button press/release closer together than this (viewport pixels) is a
# click, not the start of a pan drag - see LayoutCanvas.mouseReleaseEvent()
CLICK_MAX_MOVE_PX = 4


class _ClickableBoxLabel(QGraphicsSimpleTextItem):
    """the label of a box side: a click opens the Simulation Box Sides dialog"""

    def __init__(self, text, on_click):
        super().__init__(text)
        self._on_click = on_click
        self.setCursor(Qt.PointingHandCursor)
        self.setAcceptedMouseButtons(Qt.LeftButton)

    def mousePressEvent(self, event):
        event.accept()      # keeps the view from starting a pan drag

    def mouseReleaseEvent(self, event):
        event.accept()
        if self._on_click is not None:
            self._on_click()


class LayoutCanvas(QGraphicsView):
    """Pan/zoom GDS canvas - plain PySide6 QGraphicsView, no new dependency.
    Polygon/label points are stored with y already negated (see
    LayoutPreviewWindow.refresh), so GDS "up" (+y) renders near the top of
    the view without a separate view-level flip transform.

    Emits cursorMoved(x, y) in GDS coordinates (um, +y up) while the mouse is
    over the view, and cursorLeft() when it leaves. In measure mode (see
    set_measure_mode()) a click without dragging sets the start point, the
    next click the end point; a drag still pans as usual. measureChanged(text)
    carries the current result text ("" when nothing is measured).
    """

    cursorMoved = Signal(float, float)
    cursorLeft = Signal()
    measureChanged = Signal(str)

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#303030"))
        self.setMouseTracking(True)
        self._measure_mode = False
        self._measure_start = None   # scene coordinates (y negated, see above)
        self._measure_end = None
        self._measure_fixed = False  # True once the end point has been clicked
        self._measure_items = []
        self._press_pos = None
        self._apply_idle_cursor()

    def wheelEvent(self, event):
        factor = 1.25 if event.angleDelta().y() > 0 else 0.8
        self.scale(factor, factor)

    # ---------- Position readout ----------

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if event.buttons() == Qt.NoButton:
            self._apply_idle_cursor()  # Qt re-sets the open hand on entering the view
        pos = self.mapToScene(event.position().toPoint())
        self.cursorMoved.emit(pos.x(), -pos.y())
        if self._measure_mode and self._measure_start is not None and not self._measure_fixed:
            self._measure_end = pos
            self._update_measure_items()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.cursorLeft.emit()

    # ---------- Distance measurement ----------

    def set_measure_mode(self, enabled):
        self._measure_mode = bool(enabled)
        self.clear_measurement()
        self._apply_idle_cursor()

    def _apply_idle_cursor(self):
        """Pointer (crosshair in measure mode) whenever no button is pressed, so
        it is clear which position the readout refers to - ScrollHandDrag
        would otherwise show an open hand; the closed hand while panning stays."""
        self.viewport().setCursor(Qt.CrossCursor if self._measure_mode else Qt.ArrowCursor)

    def mousePressEvent(self, event):
        self._press_pos = event.position().toPoint() if event.button() == Qt.LeftButton else None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        self._apply_idle_cursor()
        if not self._measure_mode:
            return
        if event.button() != Qt.LeftButton or self._press_pos is None:
            return
        release_pos = event.position().toPoint()
        moved = (release_pos - self._press_pos).manhattanLength()
        self._press_pos = None
        if moved > CLICK_MAX_MOVE_PX:
            return  # that was a pan drag, not a click
        pos = self.mapToScene(release_pos)
        if self._measure_start is None or self._measure_fixed:
            self.clear_measurement()
            # Measurement items outside the layout would otherwise grow the
            # auto-computed scene rect and shift the view under the cursor
            # while measuring - pin it until the measurement is cleared.
            self.setSceneRect(self.scene().itemsBoundingRect())
            self._measure_start = pos
            self._measure_end = pos
            self._measure_fixed = False
        else:
            self._measure_end = pos
            self._measure_fixed = True
        self._update_measure_items()

    def forget_measurement_items(self):
        """Drop the scene-item references without touching the scene - for
        use right before scene.clear(), which destroys them (the measurement
        points themselves are dropped too: a refreshed layout may differ)."""
        self._measure_items = []
        self._measure_start = self._measure_end = None
        self._measure_fixed = False
        self.setSceneRect(QRectF())
        self.measureChanged.emit("")

    def clear_measurement(self):
        scene = self.scene()
        for item in self._measure_items:
            scene.removeItem(item)
        self._measure_items = []
        self._measure_start = self._measure_end = None
        self._measure_fixed = False
        self.setSceneRect(QRectF())
        self.measureChanged.emit("")

    def _update_measure_items(self):
        scene = self.scene()
        for item in self._measure_items:
            scene.removeItem(item)
        self._measure_items = []
        if self._measure_start is None:
            return
        start, end = self._measure_start, self._measure_end
        dx = end.x() - start.x() + 0.0
        dy = start.y() - end.y()  # GDS orientation (+y up)
        text = f"d = {(dx * dx + dy * dy) ** 0.5:.4g} um   dx = {dx:.4g}   dy = {dy:.4g}"

        pen = QPen(QColor(MEASURE_COLOR))
        pen.setCosmetic(True)
        pen.setWidth(2)
        line = QGraphicsLineItem(QLineF(start, end))
        line.setPen(pen)
        line.setZValue(1e9)
        scene.addItem(line)
        self._measure_items.append(line)
        for point in (start, end):
            marker = QGraphicsEllipseItem(-4, -4, 8, 8)
            marker.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            marker.setPen(pen)
            marker.setBrush(QBrush(QColor(MEASURE_COLOR)))
            marker.setPos(point)
            marker.setZValue(1e9)
            scene.addItem(marker)
            self._measure_items.append(marker)
        label = QGraphicsSimpleTextItem(text)
        label.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        label.setBrush(QBrush(QColor(MEASURE_COLOR)))
        font = QFont()
        font.setBold(True)
        label.setFont(font)
        label.setPos((start.x() + end.x()) / 2, (start.y() + end.y()) / 2)
        label.setZValue(1e9)
        scene.addItem(label)
        self._measure_items.append(label)
        self.measureChanged.emit(text)


BOUNDARY_SYMBOL_TIPS = {"PEC": "PEC: a perfect conductor (ground)", "ABC": "Absorbing: waves leave the box",
                        "PMC": "PMC: a magnetic wall (open, no current crosses it)"}


def _boundary_kind(display_name):
    """'PEC', 'PMC' or 'ABC' from a boundary's display name"""
    name = (display_name or "").upper()
    if "PEC" in name or "ELECTRIC" in name:
        return "PEC"
    if "PMC" in name or "MAGNETIC" in name:
        return "PMC"
    return "ABC"


def _boundary_symbol(kind, color, size, outward_up=True):
    """A small symbol for a box side's boundary, size x size pixels, pointing out of the box (up, or down with
    outward_up=False): PEC a ground symbol, ABC waves running outward, PMC an open end (a stem ending in a circle)."""
    from PySide6.QtGui import QPixmap
    scale = 2                                        # drawn at twice the size: sharp on high-DPI screens
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    if not outward_up:                               # mirror: out of the box is down
        painter.translate(0, size)
        painter.scale(1, -1)
    pen = QPen(color, max(1.4, size / 9))
    pen.setCapStyle(Qt.RoundCap)
    painter.setPen(pen)
    s = float(size)
    if kind == "PEC":
        # the stem comes from the box (bottom), the bars point outward (top), getting shorter
        painter.drawLine(QPointF(s / 2, s * 0.95), QPointF(s / 2, s * 0.55))
        for k, (y, half) in enumerate(((0.55, 0.42), (0.36, 0.28), (0.17, 0.14))):
            painter.drawLine(QPointF(s / 2 - half * s, y * s), QPointF(s / 2 + half * s, y * s))
    elif kind == "PMC":
        painter.drawLine(QPointF(s / 2, s * 0.95), QPointF(s / 2, s * 0.55))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(s / 2, s * 0.35), s * 0.2, s * 0.2)
    else:
        # three arcs opening outward, the outer ones fainter: waves leaving the box
        painter.setBrush(Qt.NoBrush)
        for k, (radius, alpha) in enumerate(((0.22, 255), (0.42, 190), (0.62, 120))):
            faded = QColor(color)
            faded.setAlpha(alpha)
            pen.setColor(faded)
            painter.setPen(pen)
            r = radius * s
            painter.drawArc(QRectF(s / 2 - r, s * 0.95 - r, 2 * r, 2 * r), 40 * 16, 100 * 16)
    painter.end()
    return pixmap


class LayoutPreviewWindow(QDialog):
    """Own top-level window (WA_DeleteOnClose, non-modal) - same lifecycle as
    StackupEditorWindow/ResultViewerWindow, so the user can keep it open while
    tweaking the Input Files/Ports tabs and click Refresh.
    """

    # emitted when a Layers-section item is selected/deselected directly in
    # this window's own legend (see _on_legend_layer_clicked()) - the GDS
    # layer number, or None when cleared. MainWindow resolves this to a real
    # metal/via <Layer> or a Dielectric's Boundary layer and mirrors it into
    # the Stackup Preview/Editor - the reverse of the existing Stackup->Layout
    # direction (set_highlighted_layer(), called by MainWindow). Selecting a
    # marker (port/thermal source/boundary) never emits this - there's no
    # stackup element for those to sync to.
    layerSelected = Signal(object)

    def __init__(self, MainWindow, gds_override_path=None, title_suffix=""):
        super().__init__()
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Layout Preview" + (f" - {title_suffix}" if title_suffix else ""))
        self.resize(1100, 750)
        self.MainWindow = MainWindow
        # when set, read this GDS file instead of MainWindow.file_tab's live
        # value/saved_values["GdsFile"] - used by Tools > Simplify GDS... to
        # show the simplified output next to the original, both still colored
        # by the (unchanged) stackup XML the MainWindow already has loaded
        self._gds_override_path = gds_override_path

        self.canvas = LayoutCanvas()

        self.legend_layout = QVBoxLayout()
        self.legend_layout.setAlignment(Qt.AlignTop)
        # compact spacing so more layers/markers fit before the legend needs its
        # own vertical scrollbar - the default style spacing (6px) is generous for
        # a list that can run to dozens of rows (every drawn layer, plus a row per
        # port/thermal source/boundary); a fully tight 1px read as too cramped, so
        # this splits the difference
        self.legend_layout.setSpacing(3)
        legend_widget = QWidget()
        legend_widget.setLayout(self.legend_layout)
        legend_scroll = QScrollArea()
        legend_scroll.setWidgetResizable(True)
        legend_scroll.setWidget(legend_widget)

        legend_all_btn = QPushButton("All")
        legend_all_btn.clicked.connect(lambda: self._set_all_checked(True))
        legend_none_btn = QPushButton("None")
        legend_none_btn.clicked.connect(lambda: self._set_all_checked(False))
        legend_buttons_layout = QHBoxLayout()
        legend_buttons_layout.addWidget(legend_all_btn)
        legend_buttons_layout.addWidget(legend_none_btn)

        # layer opacity (not applied to port highlights, which stay fully
        # opaque so they keep standing out) - lets overlapping layers below
        # show through instead of being fully covered by the one on top
        self._layer_items = []
        # highlight: which item (if any) to outline in white, keyed by layer
        # name for a drawn layer or by the marker's own tooltip text for a port/
        # thermal source/boundary (unique enough in practice, and there's no
        # other persistent per-marker identity to key on) - set either via
        # set_highlighted_layer() (MainWindow, when a layer is selected in the
        # Stackup Preview/Editor) or by clicking the item's own legend row
        # (_on_legend_layer_clicked() below). One shared highlight slot for
        # everything in this window - selecting a marker clears a selected
        # layer and vice versa. Persists across refresh().
        self._layer_items_by_name = {}
        # z-value the highlight should render at for a given key - below every
        # marker for a layer (so the hatch never covers a port/source/boundary
        # sitting on top of it), above a marker's own label for a marker (so
        # the hatch is actually visible instead of hidden under it)
        self._highlight_zvalue_by_name = {}
        self._highlighted_layer_name = None
        self._highlight_items = []
        self._highlight_zvalue = 0  # recomputed each refresh() from the layer count
        # legend rows for every selectable item - drawn layers and markers alike
        # (name/tooltip -> _ClickableLegendRow), so a click can select/deselect
        # it directly from Layout Preview's own legend, independent of the
        # Stackup Preview/Editor cross-window highlight below
        self._legend_layer_rows = {}
        # Layers-section name -> GDS layer number, for resolving a click there
        # into the layerSelected signal above (markers are never in this dict)
        self._layer_layernum_by_name = {}
        self._info_base_text = ""  # set by refresh(); _update_info_label() appends selection info
        self.opacity_label = QLabel()
        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(0, 100)
        self.opacity_slider.setValue(DEFAULT_LAYER_OPACITY_PERCENT)
        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        self._on_opacity_changed(self.opacity_slider.value())

        legend_panel = QWidget()
        legend_panel.setMinimumWidth(120)
        legend_panel_layout = QVBoxLayout(legend_panel)
        legend_panel_layout.setContentsMargins(0, 0, 0, 0)
        legend_panel_layout.addLayout(legend_buttons_layout)
        legend_panel_layout.addWidget(self.opacity_label)
        legend_panel_layout.addWidget(self.opacity_slider)
        legend_panel_layout.addWidget(legend_scroll, 1)

        # QSplitter (not a plain layout) so the user can drag the divider to
        # resize the legend panel width - it was getting too tight for longer
        # layer/port names once direction/inactive tags were added to them
        content_splitter = QSplitter(Qt.Horizontal)
        content_splitter.addWidget(self.canvas)
        content_splitter.addWidget(legend_panel)
        content_splitter.setStretchFactor(0, 1)
        content_splitter.setStretchFactor(1, 0)
        content_splitter.setSizes([900, 200])
        # a drag can otherwise shrink a pane past its minimumWidth down to 0,
        # collapsing it entirely - keep the legend panel from disappearing
        content_splitter.setCollapsible(1, False)

        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)

        # live cursor position (GDS coordinates, um) and, in measure mode, the
        # current measurement - see LayoutCanvas's cursorMoved/measureChanged
        self.position_label = QLabel("")
        self.position_label.setMinimumWidth(190)
        self.position_label.setFont(QFont("Consolas"))
        self.measure_label = QLabel("")
        self.measure_label.setFont(QFont("Consolas"))
        self._measure_text = ""
        self.canvas.cursorMoved.connect(self._on_cursor_moved)
        self.canvas.cursorLeft.connect(lambda: self.position_label.setText(""))
        self.canvas.measureChanged.connect(self._on_measure_changed)

        button_layout = QHBoxLayout()
        button_layout.addWidget(self.info_label, 1)
        button_layout.addWidget(self.measure_label)
        button_layout.addWidget(self.position_label)
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        button_layout.addWidget(refresh_btn)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.close)
        button_layout.addWidget(close_btn)

        main_layout = QVBoxLayout()
        main_layout.addWidget(content_splitter, 1)
        main_layout.addLayout(button_layout)
        self.setLayout(main_layout)

        # Ctrl+C copies the canvas (the drawn layout, not the legend/buttons) to
        # the clipboard as an image - window-scoped (default QShortcut context)
        # so it fires regardless of which child widget currently has focus, since
        # nothing in this window has its own competing text-copy behavior
        QShortcut(QKeySequence.Copy, self).activated.connect(self._copy_canvas_to_clipboard)

        # Up/Down cycles the highlighted selection through the Layers section (not
        # markers) in the same top-to-bottom order shown in the legend, when a
        # layer is currently selected - see _layer_names_ordered/_cycle_highlighted_layer().
        # Plain Key_Up/Key_Down as a window-scoped QShortcut (not a keyPressEvent
        # override) reliably wins over the canvas/slider's own default arrow-key
        # handling (scrolling/value-stepping) regardless of which child has focus -
        # confirmed empirically: Qt's ambient shortcut system intercepts the key
        # before QGraphicsView/QSlider's own keyPressEvent ever sees it, unless a
        # widget explicitly opts out via ShortcutOverride (neither does here).
        self._layer_names_ordered = []  # top-to-bottom legend order, set in refresh()
        QShortcut(QKeySequence(Qt.Key_Up), self).activated.connect(
            lambda: self._cycle_highlighted_layer(-1))
        QShortcut(QKeySequence(Qt.Key_Down), self).activated.connect(
            lambda: self._cycle_highlighted_layer(1))

        # M toggles distance measurement mode (see LayoutCanvas). Esc leaves it,
        # but is only enabled while measuring - otherwise Esc keeps its normal
        # dialog meaning (close the window).
        self._measure_mode = False
        QShortcut(QKeySequence(Qt.Key_M), self).activated.connect(
            lambda: self._set_measure_mode(not self._measure_mode))
        self._measure_escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self._measure_escape.setEnabled(False)
        self._measure_escape.activated.connect(lambda: self._set_measure_mode(False))
        self.canvas.setToolTip("Press M to measure distances: click start point, click end point")

        self.refresh()

    def _on_cursor_moved(self, x, y):
        self.position_label.setText(f"X {x:10.3f}  Y {y:10.3f} um")

    def _on_measure_changed(self, text):
        self._measure_text = text
        self._update_measure_label()

    def _update_measure_label(self):
        if not self._measure_mode:
            self.measure_label.setText("")
        else:
            self.measure_label.setText(self._measure_text or "Measure: click start point (M or Esc to exit)")

    def _set_measure_mode(self, enabled):
        self._measure_mode = enabled
        self._measure_escape.setEnabled(enabled)
        self.canvas.set_measure_mode(enabled)
        self._update_measure_label()

    def _copy_canvas_to_clipboard(self):
        QApplication.clipboard().setPixmap(self.canvas.grab())

    def _cycle_highlighted_layer(self, step):
        # only cycles an active Layers-section selection - a marker (port/source/
        # boundary) selection, or no selection at all, is left alone since
        # "the list of layers" doesn't include those
        if self._highlighted_layer_name not in self._layer_names_ordered:
            return
        index = self._layer_names_ordered.index(self._highlighted_layer_name)
        new_name = self._layer_names_ordered[(index + step) % len(self._layer_names_ordered)]
        self.set_highlighted_layer(new_name)
        self._notify_layer_selection_changed()

    def _clear_legend(self):
        self._checkboxes = []
        self._layer_items = []
        self._layer_items_by_name = {}
        self._highlight_zvalue_by_name = {}
        self._legend_layer_rows = {}
        self._layer_layernum_by_name = {}
        self._layer_names_ordered = []
        # the highlight items themselves were just destroyed by scene.clear()
        # in refresh() (called right before this) - drop the stale references,
        # but keep _highlighted_layer_name itself so it survives a refresh
        self._highlight_items = []
        while self.legend_layout.count():
            item = self.legend_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _set_all_checked(self, checked):
        for checkbox in self._checkboxes:
            checkbox.setChecked(checked)

    def _on_opacity_changed(self, value):
        self.opacity_label.setText(f"Layer opacity: {value}%")
        for item in self._layer_items:
            item.setOpacity(value / 100.0)

    def set_highlighted_layer(self, name):
        """Outline (+ hatch-fill) every drawn shape for `name` in white - a
        drawn layer's name, or a marker's (port/thermal source/boundary) own
        tooltip text. Rendered above every regular layer but below every
        marker for a layer, or above a marker's own label for a marker (see
        _highlight_zvalue_by_name) - called by MainWindow when a layer is
        selected in the Stackup Preview/Editor (None/an unknown name clears
        it), and also by clicking any item's own legend row (see
        _on_legend_layer_clicked()) - either way this is the single source of
        truth for "what's highlighted right now" across the whole window.
        Persists across refresh() via self._highlighted_layer_name. Also
        updates info_label with the selection and its polygon count.
        """
        self._highlighted_layer_name = name
        scene = self.canvas.scene()
        for item in self._highlight_items:
            scene.removeItem(item)
        self._highlight_items = []
        highlight_zvalue = self._highlight_zvalue_by_name.get(name, self._highlight_zvalue)
        for polygon_item in self._layer_items_by_name.get(name, []):
            outline = QGraphicsPolygonItem(polygon_item.polygon())
            # diagonal hatch fill (built into Qt, no new dependency) in
            # addition to the outline - draws the eye even on small/thin
            # regions where a border alone is easy to miss
            outline.setBrush(QBrush(QColor(HIGHLIGHT_COLOR), Qt.BDiagPattern))
            pen = QPen(QColor(HIGHLIGHT_COLOR), HIGHLIGHT_WIDTH)
            pen.setCosmetic(True)  # stays a thin fixed-pixel line at any zoom
            outline.setPen(pen)
            outline.setZValue(highlight_zvalue)
            scene.addItem(outline)
            self._highlight_items.append(outline)
        self._update_info_label()
        self._update_legend_selection_styling()

    def _update_legend_selection_styling(self):
        # visually mark whichever legend row (if any) matches the current
        # highlight, so clicking a row to select/deselect it has obvious
        # feedback beyond the canvas outline itself
        for name, row in self._legend_layer_rows.items():
            row.setStyleSheet("background-color: palette(highlight);" if name == self._highlighted_layer_name else "")

    def _on_legend_layer_clicked(self, name):
        # click the already-selected layer's row again to deselect it, same
        # convention as the canvas/Stackup Preview highlight
        if self._highlighted_layer_name == name:
            self.set_highlighted_layer(None)
        else:
            self.set_highlighted_layer(name)
        self._notify_layer_selection_changed()

    def _notify_layer_selection_changed(self):
        # forward a Layers-section selection/deselection made directly here to
        # the Stackup Preview/Editor (MainWindow._forward_layout_selection_to_stackup,
        # the reverse of set_highlighted_layer() above) - a marker selection
        # never reaches here (see _add_legend_row(), only Layers-section rows
        # populate _layer_layernum_by_name), so it leaves the Stackup Preview/
        # Editor's own selection untouched
        name = self._highlighted_layer_name
        if name is None:
            self.layerSelected.emit(None)
            return
        layernum = self._layer_layernum_by_name.get(name)
        if layernum is None:
            return
        self.layerSelected.emit(layernum)

    def _update_info_label(self):
        text = self._info_base_text
        if self._highlighted_layer_name:
            count = len(self._highlight_items)
            text += (f"   Selected: {self._highlighted_layer_name} "
                     f"({count} polygon{'s' if count != 1 else ''})")
        self.info_label.setText(text)

    def _section_label(self, text):
        label = QLabel(text)
        font = label.font()
        font.setBold(True)
        label.setFont(font)
        # a little extra breathing room above each section, since the legend's
        # own row/list spacing is otherwise kept tight (see legend_layout above)
        label.setContentsMargins(0, 4, 0, 0)
        return label

    def _add_legend_row(self, color_name, text, group, layer_name=None):
        # layer_name is the row's highlight key when it's selectable - a drawn
        # layer's name, or a marker's own tooltip text (see the marker loop
        # below) - omit it for a non-selectable row (there currently isn't one)
        selectable = layer_name is not None
        row = _ClickableLegendRow() if selectable else QWidget()
        row_layout = QHBoxLayout(row)
        # small vertical margin (original was 2px, fully compact was 0) - keeps
        # rows short enough to fit more of them, without feeling cramped
        row_layout.setContentsMargins(2, 1, 2, 1)

        checkbox = QCheckBox()
        checkbox.setChecked(True)
        checkbox.toggled.connect(lambda checked, g=group: g.setVisible(checked))
        self._checkboxes.append(checkbox)
        row_layout.addWidget(checkbox)

        swatch = QLabel()
        swatch.setFixedSize(14, 14)
        swatch.setStyleSheet(f"background-color: {color_name}; border: 1px solid #000000;")
        row_layout.addWidget(swatch)

        label = QLabel(text)
        row_layout.addWidget(label, 1)

        if selectable:
            # let clicks on the swatch/label reach the row itself (the
            # checkbox is left alone so it still toggles visibility)
            swatch.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            row.setCursor(Qt.PointingHandCursor)
            row.setToolTip("Click to select/deselect this item")
            row.clicked.connect(lambda name=layer_name: self._on_legend_layer_clicked(name))
            self._legend_layer_rows[layer_name] = row

        self.legend_layout.addWidget(row)

    def _metal_qcolor(self, name):
        """(colour, zmin) of a stackup metal by name, the colour as in the layer legend"""
        metals_list = getattr(self.MainWindow, "metals_list", None)
        materials_list = getattr(self.MainWindow, "materials_list", None)
        metal = None
        if metals_list is not None and hasattr(metals_list, "getbylayername"):
            metal = metals_list.getbylayername(name)
        if metal is None or materials_list is None:
            return QColor(DEFAULT_LAYER_COLOR), 0.0
        return _material_qcolor(materials_list.get_by_name(metal.material), metal.material), getattr(metal, "zmin", 0.0)

    def _extension_items(self, side, E, profile, layout_box, frame_box):
        """the graphics of a port wall moved E outward: the extended feed (the cross-section at the wall, metal by metal,
        dashed: the model adds it), the band outline, and a large outline arrow out to the wall with its length"""
        x0, x1, y0, y1 = layout_box
        fx0, fx1, fy0, fy1 = frame_box
        bx0, by0, bx1, by1 = {"xmin": (fx0, y0, x0, y1), "xmax": (x1, y0, fx1, y1),
                              "ymin": (x0, fy0, x1, y0), "ymax": (x0, y1, x1, fy1)}[side]
        vertical = side in ("xmin", "xmax")         # the wall runs along y
        items = []
        tip = (f"{side}: port wall moved {E:g} µm out. The feed is extended by the cross-section at the wall (dashed: "
               "not in the drawing, the model adds it); the reference plane stays at the layout edge")
        outline_pen = QPen(QColor(255, 255, 255, 140), 1)
        outline_pen.setCosmetic(True)
        outline_pen.setStyle(Qt.DashLine)
        frame = QGraphicsPathItem()
        path = QPainterPath()
        path.addRect(QRectF(QPointF(bx0, -by1), QPointF(bx1, -by0)))
        frame.setPath(path)
        frame.setPen(outline_pen)
        frame.setBrush(QBrush(QColor(255, 255, 255, 18)))
        frame.setToolTip(tip)
        items.append(frame)
        # the metals at the wall, lowest first (a ground plane under the lines)
        pieces = []
        for name, v0, v1 in profile:
            color, z = self._metal_qcolor(name)
            lo, hi = (max(v0, y0), min(v1, y1)) if vertical else (max(v0, x0), min(v1, x1))
            if hi > lo:
                pieces.append((z, color, lo, hi))
        for z, color, lo, hi in sorted(pieces, key=lambda p: p[0]):
            rect = (QRectF(QPointF(bx0, -hi), QPointF(bx1, -lo)) if vertical
                    else QRectF(QPointF(lo, -by1), QPointF(hi, -by0)))
            piece = QGraphicsPathItem()
            area = QPainterPath()
            area.addRect(rect)
            piece.setPath(area)
            fill = QColor(color)
            fill.setAlpha(120)
            piece.setBrush(QBrush(fill))
            pen = QPen(QColor(color).lighter(150), 1)
            pen.setCosmetic(True)
            pen.setStyle(Qt.DashLine)
            piece.setPen(pen)
            piece.setToolTip(tip)
            items.append(piece)
        # a large outline arrow from the layout edge out to the moved wall
        length = abs(bx1 - bx0) if vertical else abs(by1 - by0)
        across = abs(by1 - by0) if vertical else abs(bx1 - bx0)
        shaft = min(0.22 * length, 0.08 * across)
        head = 2.2 * shaft
        head_len = min(0.35 * length, 1.6 * head)
        start, end = 0.12 * length, 0.88 * length
        pts = [(start, -shaft / 2), (end - head_len, -shaft / 2), (end - head_len, -head / 2), (end, 0.0),
               (end - head_len, head / 2), (end - head_len, shaft / 2), (start, shaft / 2)]
        mid = (by0 + by1) / 2 if vertical else (bx0 + bx1) / 2

        def place(t, w):                              # t outward from the layout edge, w across
            if side == "xmin":
                return QPointF(x0 - t, -(mid + w))
            if side == "xmax":
                return QPointF(x1 + t, -(mid + w))
            if side == "ymin":
                return QPointF(mid + w, -(y0 - t))
            return QPointF(mid + w, -(y1 + t))
        arrow = QGraphicsPathItem()
        path = QPainterPath()
        path.addPolygon(QPolygonF([place(t, w) for t, w in pts] + [place(*pts[0])]))
        arrow.setPath(path)
        pen = QPen(QColor(255, 255, 255, 230), 2.5)
        pen.setCosmetic(True)
        pen.setJoinStyle(Qt.MiterJoin)
        arrow.setPen(pen)
        arrow.setBrush(QBrush(QColor(255, 255, 255, 40)))
        arrow.setToolTip(tip)
        items.append(arrow)
        label = QGraphicsSimpleTextItem(f"feed +{E:g} µm")
        font = QFont()
        font.setPointSize(10)
        font.setBold(True)
        label.setFont(font)
        label.setBrush(QBrush(QColor(255, 255, 255)))
        label.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        r = label.boundingRect()
        if vertical:                                  # above the arrow
            label.setTransform(QTransform.fromTranslate(-r.width() / 2, -r.height() - 2))
            label.setPos(place(length / 2, head / 2))
        else:                                         # beside the arrow
            label.setTransform(QTransform.fromTranslate(4, -r.height() / 2))
            label.setPos(place(length / 2, head / 2))
        label.setToolTip(tip)
        items.append(label)
        return items

    def _draw_moved_ports(self, sides, layout_box, frame_box, add):
        """A port on a port wall moved outward sits on the moved wall in the model (gds2palace puts its gap there): draw
        it there too (its sheet across the line, arrow and label) and dim the drawn one at the layout edge, which stays
        as the drawing has it. Runs with every redraw of the box: the drawn ports are reset first."""
        x0, x1, y0, y1 = layout_box
        fx0, fx1, fy0, fy1 = frame_box
        for mark in getattr(self, "_port_marks", []):
            for item, tip in zip(mark["items"], mark["item_tips"]):
                item.setOpacity(1.0)
                item.setToolTip(tip)
        tol = 1e-6 * max(x1 - x0, y1 - y0, 1.0) + 1e-4
        inward = {"xmin": "X", "xmax": "-X", "ymin": "Y", "ymax": "-Y"}
        for side in ("xmin", "xmax", "ymin", "ymax"):
            E = (sides[side].get("extension") or 0.0) if sides[side]["portwall"] else 0.0
            if not E:
                continue
            edge = {"xmin": x0, "xmax": x1, "ymin": y0, "ymax": y1}[side]
            wall = {"xmin": fx0, "xmax": fx1, "ymin": fy0, "ymax": fy1}[side]
            for mark in getattr(self, "_port_marks", []):
                bx0, bx1, by0, by1 = mark["box"]
                near = {"xmin": bx0, "xmax": bx1, "ymin": by0, "ymax": by1}[side]
                if abs(near - edge) > tol:
                    continue
                moved_tip = (f"{mark['tooltip']}: in the model on the port wall moved {E:g} µm out ({side}); "
                             "drawn at the layout edge")
                for item in mark["items"]:
                    item.setOpacity(0.3)
                    item.setToolTip(f"{mark['tooltip']}: drawn here; in the model on the port wall moved {E:g} µm "
                                    f"out ({side})")
                if side in ("xmin", "xmax"):
                    sheet = QLineF(QPointF(wall, -by0), QPointF(wall, -by1))
                    center = QPointF(wall, -(by0 + by1) / 2)
                else:
                    sheet = QLineF(QPointF(bx0, -wall), QPointF(bx1, -wall))
                    center = QPointF((bx0 + bx1) / 2, -wall)
                line = QGraphicsLineItem(sheet)
                pen = QPen(QColor(mark["color"]), MARKER_OUTLINE_WIDTH * 2)
                pen.setCosmetic(True)
                line.setPen(pen)
                line.setToolTip(moved_tip)
                add(line, z=1e6 + 4)            # above the extension graphics (1e6 - 3)
                arrow = QGraphicsPathItem(_arrow_path(*_direction_vector(inward[side])))
                arrow.setPen(QPen(QColor(mark["color"]), 3))
                arrow.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
                arrow.setPos(center)
                arrow.setToolTip(moved_tip)
                add(arrow, z=1e6 + 5)
                text = QGraphicsSimpleTextItem(mark["label"])
                font = QFont()
                font.setBold(True)
                text.setFont(font)
                text.setBrush(QBrush(QColor("white")))
                text.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
                r = text.boundingRect()
                text.setTransform(QTransform.fromTranslate(-r.width() / 2, -r.height() / 2))
                text.setPos(center)
                text.setToolTip(moved_tip)
                add(text, z=1e6 + 6)

    def _draw_simulation_box(self):
        """the simulation box around the layout, not to scale (see BOX_FRAME_OFFSET); nothing without box settings
        from the main window (setupThermal)"""
        scene = self.canvas.scene()
        for item in getattr(self, "_box_items", []):
            scene.removeItem(item)
        self._box_items = []
        get_sides = getattr(self.MainWindow, "box_sides_for_preview", None)
        bbox = getattr(self, "_layout_bbox", None)
        sides = get_sides() if get_sides is not None else None
        if not sides or bbox is None:
            return
        x0, x1, y0, y1 = bbox
        d = BOX_FRAME_OFFSET * max(x1 - x0, y1 - y0, 1e-9)
        offset = {}
        for side in ("xmin", "xmax", "ymin", "ymax"):
            info = sides[side]
            if info["portwall"]:
                offset[side] = info.get("extension") or 0.0        # a moved port wall: to scale, it is real geometry
            else:
                offset[side] = 0.0 if ((info["margin"] or 0) + (info["air"] or 0)) == 0 else d
        fx0, fx1 = x0 - offset["xmin"], x1 + offset["xmax"]
        fy0, fy1 = y0 - offset["ymin"], y1 + offset["ymax"]
        self._box_rect = QRectF(QPointF(fx0, -fy1), QPointF(fx1, -fy0))

        def add(item, z=-1):
            item.setZValue(z)
            scene.addItem(item)
            self._box_items.append(item)
            return item

        pen = QPen(QColor(BOX_FRAME_COLOR), 1.5)
        pen.setCosmetic(True)
        pen.setStyle(Qt.DashLine)
        frame = QGraphicsPathItem()
        path = QPainterPath()
        path.addRect(QRectF(QPointF(fx0, -fy1), QPointF(fx1, -fy0)))
        frame.setPath(path)
        frame.setPen(pen)
        add(frame)
        wall_pen = QPen(QColor(PORT_WALL_COLOR), 5)
        wall_pen.setCosmetic(True)
        ends = {"xmin": ((fx0, fy0), (fx0, fy1)), "xmax": ((fx1, fy0), (fx1, fy1)),
                "ymin": ((fx0, fy0), (fx1, fy0)), "ymax": ((fx0, fy1), (fx1, fy1))}
        # the feed extension between a moved port wall and the layout edge (not in the drawing): the cross-section at
        # the wall drawn on to the moved wall (dashed outlines: geometry the model adds), a band outline and a large
        # outline arrow pointing out to the wall
        for side in ("xmin", "xmax", "ymin", "ymax"):
            E = sides[side].get("extension") or 0.0 if sides[side]["portwall"] else 0.0
            if not E:
                continue
            for item in self._extension_items(side, E, sides[side].get("profile") or [], (x0, x1, y0, y1),
                                              (fx0, fx1, fy0, fy1)):
                add(item, z=1e6 - 3)
        self._draw_moved_ports(sides, (x0, x1, y0, y1), (fx0, fx1, fy0, fy1), add)
        for side, ((ax, ay), (bx, by)) in ends.items():
            if sides[side]["portwall"]:
                line = QGraphicsLineItem(QLineF(QPointF(ax, -ay), QPointF(bx, -by)))
                line.setPen(wall_pen)
                line.setToolTip(f"{side}: port wall (PEC at the layout edge)")
                add(line, z=self._highlight_zvalue + 0.5 if hasattr(self, "_highlight_zvalue") else 0)

        # reference plane shifted into the layout along the feed: a dashed line at its real position, in the port colour
        plane_pen = QPen(QColor(PORT_OUTLINE_COLOR), 2)
        plane_pen.setCosmetic(True)
        plane_pen.setStyle(Qt.DashLine)
        plane_font = QFont()
        plane_font.setPointSize(9)
        # Labels of the reference planes and the uniform feed ends: each at the end of its line opposite to the other
        # label of the same side (uniform feed: xmin bottom, xmax top, ymin left, ymax right; reference plane the other
        # end), and xmax's one text row further from the box edge than xmin's, so that labels of xmin and xmax at the
        # same end don't run into each other. A reference plane on the end of the uniform feed (the most a shift may
        # be) gets one label for both lines.
        def on_uniform_end(side, shift):
            end = sides[side].get("uniform") if sides[side]["portwall"] else None
            return end is not None and shift and abs(end - shift) < 0.005

        for side in ("xmin", "xmax", "ymin", "ymax"):
            shift = sides[side].get("shift", 0.0) if sides[side]["portwall"] else 0.0
            if not shift:
                continue
            if side in ("xmin", "xmax"):
                x = x0 + shift if side == "xmin" else x1 - shift
                ends, anchor = ((x, y0), (x, y1)), ((x, -y1) if side == "xmin" else (x, -y0))
            else:
                y = y0 + shift if side == "ymin" else y1 - shift
                ends, anchor = ((x0, y), (x1, y)), ((x1, -y) if side == "ymin" else (x0, -y))
            line = QGraphicsLineItem(QLineF(QPointF(ends[0][0], -ends[0][1]), QPointF(ends[1][0], -ends[1][1])))
            line.setPen(plane_pen)
            line.setToolTip(f"{side}: reference plane {shift:g} µm into the layout (Ports tab, Port walls)")
            add(line, z=1e6 - 1)
            text = f"{side} ref. plane {shift:+g} µm" + (" = end of uniform feed" if on_uniform_end(side, shift) else "")
            label = QGraphicsSimpleTextItem(text)
            label.setFont(plane_font)
            label.setBrush(QBrush(QColor(PORT_OUTLINE_COLOR)))
            label.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            r = label.boundingRect()
            row = r.height() + 2 if side == "xmax" else 0.0
            label.setTransform({"xmin": QTransform.fromTranslate(4, 2),
                                "xmax": QTransform.fromTranslate(4, -r.height() - 2 - row),
                                "ymin": QTransform.fromTranslate(-r.width() - 4, -r.height() - 2),
                                "ymax": QTransform.fromTranslate(4, -r.height() - 2)}[side])
            label.setPos(*anchor)
            add(label, z=1e6)

        # where the cross-section at a port wall stops being uniform (from the last port wall check): the device starts
        # there, and a reference plane shift must stay before it
        end_pen = QPen(QColor(UNIFORM_END_COLOR), 1.5)
        end_pen.setCosmetic(True)
        end_pen.setStyle(Qt.DotLine)
        for side in ("xmin", "xmax", "ymin", "ymax"):
            end = sides[side].get("uniform") if sides[side]["portwall"] else None
            if end is None:
                continue
            if side in ("xmin", "xmax"):
                x = x0 + end if side == "xmin" else x1 - end
                ends, anchor = ((x, y0), (x, y1)), (x, -y0)
            else:
                y = y0 + end if side == "ymin" else y1 - end
                ends, anchor = ((x0, y), (x1, y)), (x0, -y)
            line = QGraphicsLineItem(QLineF(QPointF(ends[0][0], -ends[0][1]), QPointF(ends[1][0], -ends[1][1])))
            line.setPen(end_pen)
            line.setToolTip(f"{side}: the cross-section at the port wall stays the same up to here ({end:.0f} µm); "
                            "the device starts here, a reference plane shift must stay before it")
            add(line, z=1e6 - 2)
            shift = sides[side].get("shift", 0.0)
            if on_uniform_end(side, shift):
                continue                        # the reference plane's label names both
            label = QGraphicsSimpleTextItem(f"{side} uniform feed {end:.0f} µm")
            label.setFont(plane_font)
            label.setBrush(QBrush(QColor(UNIFORM_END_COLOR)))
            label.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            r = label.boundingRect()
            # xmin and ymin at one end of their lines, xmax and ymax at the other: two walls close together do not
            # put their labels on top of each other
            if side in ("xmin", "xmax"):
                at_top = side == "xmax"
                anchor = (x, -y1) if at_top else (x, -y0)
                # xmax one text row further in than xmin's labels at the same end (see the reference planes above)
                label.setTransform(QTransform.fromTranslate(4, 2 + r.height() + 2) if at_top
                                   else QTransform.fromTranslate(4, -r.height() - 2))
            else:
                at_right = side == "ymax"
                anchor = (x1, -y) if at_right else (x0, -y)
                label.setTransform(QTransform.fromTranslate(-r.width() - 4, 2) if at_right else QTransform.fromTranslate(4, 2))
            label.setPos(*anchor)
            add(label, z=1e6)

        def text_of(side):
            # the side is clear from where the label is; a symbol before it shows the boundary type
            info = sides[side]
            if info["portwall"]:
                E = info.get("extension") or 0.0
                return "port wall" + (f", moved {E:g} µm out" if E else "")
            parts = [info["bc"]]
            if info["margin"] is not None:
                parts.append(f"oversize {info['margin']:g} µm")
            parts.append(f"air {info['air']:g} µm")
            return ", ".join(parts)

        opener = getattr(self.MainWindow, "open_box_sides_dialog", None)

        def on_click():
            if opener is not None:
                opener()
                self._draw_simulation_box()

        font = QFont()
        font.setPointSize(9)
        # (side, anchor in scene coordinates, rotation): each label, with its boundary symbol, centred on its side just
        # outside the frame; the x side labels are turned to run along the side
        mid_x, mid_y = (fx0 + fx1) / 2, -(fy0 + fy1) / 2
        anchors = [("xmin", (fx0, mid_y), -90), ("xmax", (fx1, mid_y), 90),
                   ("ymin", (mid_x, -fy0), 0), ("ymax", (mid_x, -fy1), 0)]
        gap = 6
        for side, (px, py), rotation in anchors:
            label = _ClickableBoxLabel(text_of(side), on_click)
            label.setFont(font)
            label.setBrush(QBrush(QColor(PORT_WALL_COLOR if sides[side]["portwall"] else BOX_FRAME_COLOR)))
            label.setToolTip(("Port wall: PEC at the layout edge, no dielectric oversize, no air. " if sides[side]["portwall"] else "")
                             + "Click to change the box sides (Mesh and Boundaries > Advanced...)")
            label.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            r = label.boundingRect()
            # symbol and text centred together; in the label's own (turned) coordinates out of the box is up, except
            # below the box
            size = max(16, int(1.4 * r.height()))
            total = size + 4 + r.width()
            symbol_left, text_left = -total / 2, -total / 2 + size + 4
            text_top = gap if side == "ymin" else -r.height() - gap
            turn = QTransform() if side in ("ymin", "ymax") else QTransform().rotate(rotation)
            label.setTransform(QTransform(turn).translate(text_left, text_top))
            label.setPos(px, py)
            add(label, z=1e6)
            color = QColor(PORT_WALL_COLOR if sides[side]["portwall"] else BOX_FRAME_COLOR)
            kind = "PEC" if sides[side]["portwall"] else _boundary_kind(sides[side]["bc"])
            symbol = QGraphicsPixmapItem(_boundary_symbol(kind, color, size, outward_up=side != "ymin"))
            symbol.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
            symbol.setToolTip(BOUNDARY_SYMBOL_TIPS.get(kind, ""))
            symbol.setTransform(QTransform(turn).translate(symbol_left, text_top + (r.height() - size) / 2))
            symbol.setPos(px, py)
            add(symbol, z=1e6)
        z_text = "   ".join(f"{side}: {sides[side]['bc']}, air {sides[side]['air']:g} µm" for side in ("zmin", "zmax"))
        z_label = _ClickableBoxLabel(z_text, on_click)
        z_label.setFont(font)
        z_label.setBrush(QBrush(QColor("#8fd3ff")))
        z_label.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
        r = z_label.boundingRect()
        # centred under the frame, below the ymin label
        z_label.setTransform(QTransform.fromTranslate(-r.width() / 2, 6 + r.height() + 6))
        z_label.setPos(mid_x, -fy0)
        add(z_label, z=1e6)

    def _polygon_points(self, poly):
        return QPolygonF([QPointF(float(x), float(-y)) for x, y in zip(poly.pts_x, poly.pts_y)])

    def _polygon_has_area(self, poly):
        # a Z/-Z via port is often exported as a degenerate (zero-area) point
        # or sliver rather than a real drawn shape - a hatch-fill highlight on
        # that is inherently invisible (there's nothing to fill), so callers
        # use this to skip making such a marker selectable in the first place
        # rather than offering a highlight that can never actually show
        x, y = poly.pts_x, poly.pts_y
        n = len(x)
        area2 = 0.0
        for i in range(n):
            j = (i + 1) % n
            area2 += float(x[i]) * float(y[j]) - float(x[j]) * float(y[i])
        return abs(area2) > 1e-9

    def refresh(self):
        # check the live field text, not just MainWindow.metals_list below - that
        # can be stale (holding a *previous* successful load) if the XML field was
        # since changed to a path that doesn't exist, since read_XML() silently
        # no-ops on a missing file rather than clearing the old stackup data
        gdsfile = self._gds_override_path or self.MainWindow.file_tab.gds_file_edit.text()
        xmlfile = self.MainWindow.file_tab.XML_file_edit.text()
        if not os.path.isfile(gdsfile) or not os.path.isfile(xmlfile):
            QMessageBox.warning(self, "Error", "Load a GDSII file and XML stackup first")
            return

        if not self.MainWindow.file_tab.save_values():
            return  # save_values() already showed its own warning

        metals_list = self.MainWindow.metals_list
        dielectrics_list = self.MainWindow.dielectrics_list
        materials_list = self.MainWindow.materials_list
        if metals_list is None or dielectrics_list is None or materials_list is None:
            # both files exist but read_XML() couldn't parse the stackup - it
            # already showed a detailed QMessageBox.critical with the parse error
            return

        marker_dicts = self.MainWindow.get_layout_preview_markers()
        marker_by_layernum = {int(m["source_layernum"]): m for m in marker_dicts}

        saved_values = self.MainWindow.saved_values
        layernumbers = metals_list.getlayernumbers()
        layernumbers.extend(marker_by_layernum.keys())

        gds_path_to_read = self._gds_override_path or saved_values["GdsFile"]

        # cheap (no flattening) pre-check before committing to the potentially
        # very slow read_gds() + scene-building work below - see
        # _estimate_polygon_count()'s docstring for why this doesn't just
        # flatten and count directly
        estimated_count = _estimate_polygon_count(
            gds_path_to_read, saved_values["cellname"], layernumbers, saved_values["purpose"])
        if estimated_count is not None and estimated_count > POLYGON_COUNT_WARNING_THRESHOLD:
            reply = QMessageBox.warning(
                self, "Large layout",
                f"This layout has an estimated {estimated_count:,} polygons on the "
                "selected layers/purpose. Loading it here can make this window very "
                "slow or unresponsive for a long time.\n\nContinue anyway?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply != QMessageBox.Yes:
                self._info_base_text = (
                    f"Not loaded: estimated {estimated_count:,} polygons "
                    f"exceeds the {POLYGON_COUNT_WARNING_THRESHOLD:,}-polygon warning threshold")
                self._update_info_label()
                return

        # reading/preprocessing the GDS and building every polygon item below
        # can take a while for a large layout - show a wait cursor for the
        # whole stretch, not just the read_gds() call, since building the
        # scene/legend afterward can itself be slow for a high polygon count.
        # processEvents() forces the cursor to actually paint before this
        # thread blocks on the (synchronous, no other yield point) work below.
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()
        try:
            captured_stdout = io.StringIO()
            try:
                with contextlib.redirect_stdout(captured_stdout):
                    allpolygons = gds_reader.read_gds(
                        gds_path_to_read, layernumbers,
                        cellname=saved_values["cellname"],
                        purposelist=saved_values["purpose"],
                        metals_list=metals_list,
                        preprocess=saved_values["preprocess_gds"],
                        merge_polygon_size=saved_values["merge_polygon_size"],
                        gds_boundary_layers=dielectrics_list.get_boundary_layers(),
                        mirror=False, offset_x=0, offset_y=0, layernumber_offset=0)
            except (Exception, SystemExit) as e:
                # SystemExit carries no useful message of its own (old-style
                # print(...); exit(...) failures put the real reason only in
                # what was printed) - but a genuinely raised exception has a
                # real message that must not be silently dropped just because
                # something was also printed first (e.g. "Reading GDSII input
                # file: ...").
                printed = captured_stdout.getvalue().strip()
                if isinstance(e, SystemExit):
                    details = printed or str(e)
                else:
                    details = (printed + "\n\n" + str(e)) if printed else str(e)
                QMessageBox.critical(self, "Error", f"Could not read GDSII layout:\n\n{details}")
                return

            polygons_by_layer = {}
            for poly in allpolygons.polygons:
                polygons_by_layer.setdefault(poly.layernum, []).append(poly)

            scene = self.canvas.scene()
            self.canvas.forget_measurement_items()
            scene.clear()
            self._box_items = []
            # per port polygon: its number, box, direction and drawn items; _draw_simulation_box draws a port on a
            # moved port wall again where the model puts it and dims these
            self._port_marks = []
            self._layout_bbox = allpolygons.get_bounding_box()
            self._clear_legend()

            # regular stackup layers, bottom (lowest zmin) to top - so later (higher)
            # layers are drawn last and are not hidden by lower ones underneath
            regular_layers = []
            for layernum, polys in polygons_by_layer.items():
                if layernum in marker_by_layernum:
                    continue
                metal = metals_list.getbylayernumber(layernum)
                regular_layers.append((metal, layernum, polys))
            regular_layers.sort(key=lambda entry: entry[0].zmin if entry[0] is not None else 0.0)
            # sits strictly above every regular layer's zValue (0..len-1) and
            # strictly below the marker tier (len+1 and up, see marker_zvalue
            # below) - the highlight must never cover a port/source/boundary
            self._highlight_zvalue = len(regular_layers)

            self.legend_layout.addWidget(self._section_label("Layers"))
            layer_legend_rows = []
            for zindex, (metal, layernum, polys) in enumerate(regular_layers):
                if metal is not None:
                    material = materials_list.get_by_name(metal.material)
                    color = _material_qcolor(material, metal.material)
                    name = metal.name
                else:
                    color = QColor(DEFAULT_LAYER_COLOR)
                    name = f"Layer {stackup_reader.layer_text(layernum)}"
                self._layer_layernum_by_name[name] = layernum

                group = _VisibilityGroup()

                # 134, or 68/20 for a stackup layer with a Datatype (its layer id is not a GDS layer number)
                tooltip = f"{name} [{stackup_reader.layer_text(layernum)}]"
                for poly in polys:
                    item = QGraphicsPolygonItem(self._polygon_points(poly))
                    item.setBrush(QBrush(color))
                    item.setPen(Qt.NoPen)
                    item.setToolTip(tooltip)
                    item.setAcceptHoverEvents(True)
                    item.setZValue(zindex)
                    item.setOpacity(self.opacity_slider.value() / 100.0)
                    scene.addItem(item)
                    group.add(item)
                    self._layer_items.append(item)
                    self._layer_items_by_name.setdefault(name, []).append(item)
                    self._highlight_zvalue_by_name[name] = self._highlight_zvalue

                zmin = metal.zmin if metal is not None else 0.0
                zmax = metal.zmax if metal is not None else 0.0
                layer_legend_rows.append((zmin, zmax, color.name(), tooltip, group, name))

            # legend lists layers top-to-bottom by z position, largest first (the
            # physically topmost layer at the top of the list) - sorted explicitly
            # here rather than just reversing the ascending draw-order list above
            # (needed there for correct on-canvas layering), so identical-zmin ties
            # break consistently by zmax instead of arbitrarily
            layer_legend_rows.sort(key=lambda row: (row[0], row[1]), reverse=True)
            for zmin, zmax, color_name, tooltip, group, name in layer_legend_rows:
                self._add_legend_row(color_name, tooltip, group, layer_name=name)
            # same top-to-bottom order as the legend - see _cycle_highlighted_layer()
            self._layer_names_ordered = [name for *_, name in layer_legend_rows]
            self._update_legend_selection_styling()

            # marker shapes (EM ports / thermal sources / thermal boundaries),
            # always drawn on top of every regular layer, highlighted and always
            # labeled (not just on hover), grouped into their own legend sections
            present_groups = [name for name in MARKER_GROUP_ORDER
                               if any(m["group"] == name for m in marker_by_layernum.values())]
            marker_zvalue = len(regular_layers) + 1
            for group_name in present_groups:
                self.legend_layout.addWidget(self._section_label(group_name))
                for layernum, polys in polygons_by_layer.items():
                    marker = marker_by_layernum.get(layernum)
                    if marker is None or marker["group"] != group_name:
                        continue

                    kind = marker["kind"]
                    fill_color, outline_color = MARKER_STYLES[kind]
                    group = _VisibilityGroup()

                    if kind == "port":
                        portnumber = marker["portnumber"]
                        label_text = f"P{portnumber}"
                        tooltip = f"Port {portnumber} [{layernum}] {_signed_direction(marker.get('direction', ''))}"
                        if float(marker.get("voltage", 1)) == 0:
                            tooltip += " (inactive)"
                        # a via port with finite xy area gets an extra effective-
                        # centerline overlay further below (see is_via_port); an
                        # in-plane port's drawn rectangle *is* the real geometry,
                        # so it never gets one.
                        is_via_port = marker.get("target_layername") is None
                    elif kind == "source":
                        label_text = format_power(marker["power"])
                        tooltip = f"Source [{layernum}] {label_text}"
                        is_via_port = False
                    else:  # "boundary"
                        label_text = _format_value(marker["temp"], "K")
                        tooltip = f"Boundary [{layernum}] {label_text}"
                        is_via_port = False

                    for poly in polys:
                        item = QGraphicsPolygonItem(self._polygon_points(poly))
                        item.setBrush(QBrush(fill_color))
                        # cosmetic pen: stroke stays MARKER_OUTLINE_WIDTH device
                        # pixels regardless of canvas zoom, instead of scaling
                        # with it - what keeps a near-zero-width marker visible.
                        # Unchanged for every marker kind, including via ports
                        # made from a genuine zero-width line - only a via port
                        # with finite xy area also gets the extra, fatter dashed
                        # centerline drawn further below to make the effective
                        # line stand out, rather than this frame being altered.
                        marker_pen = QPen(QColor(outline_color), MARKER_OUTLINE_WIDTH)
                        marker_pen.setCosmetic(True)
                        item.setPen(marker_pen)
                        item.setToolTip(tooltip)
                        item.setAcceptHoverEvents(True)
                        item.setZValue(marker_zvalue)
                        scene.addItem(item)
                        group.add(item)
                        # keyed by tooltip (this marker's own, unique-in-practice
                        # label) rather than name - a marker has no other stable
                        # identity to select it by. Highlight z sits above this
                        # marker's own label tier (marker_zvalue+2, see below) so
                        # the hatch is actually visible instead of hidden under it.
                        # Skip a degenerate (zero-area) shape - typically a Z/-Z via
                        # port with no real drawn geometry - a hatch-fill highlight
                        # on it could never actually be visible
                        if self._polygon_has_area(poly):
                            self._layer_items_by_name.setdefault(tooltip, []).append(item)
                            self._highlight_zvalue_by_name[tooltip] = marker_zvalue + 3

                        center_x = (poly.xmin + poly.xmax) / 2
                        center_y = -(poly.ymin + poly.ymax) / 2

                        # a real marker polygon is often a thin sliver that all but
                        # disappears at normal zoom, so also mark its centroid with
                        # a fixed-pixel-size symbol - stays visible at any zoom
                        # level, same trick as the label below. In-plane ports
                        # (X/Y/-X/-Y) get a direction arrow; Z/-Z via ports get a
                        # polarity marker; thermal sources/boundaries have no
                        # direction to show, so just a plain marker dot.
                        if kind == "port":
                            direction_text = marker.get("direction", "")
                            vector = _direction_vector(direction_text)
                            if vector is not None:
                                arrow = QGraphicsPathItem(_arrow_path(*vector))
                                arrow.setPen(QPen(QColor(outline_color), 3))
                                marker_items = [arrow]
                            else:
                                negative = str(direction_text).strip().upper() == "-Z"
                                marker_items = _via_marker_items(negative)
                        else:
                            marker_items = _plain_marker_items(outline_color)

                        drawn = [item]
                        for marker_item in marker_items:
                            marker_item.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
                            marker_item.setPos(center_x, center_y)
                            marker_item.setZValue(marker_zvalue + 1)
                            marker_item.setToolTip(tooltip)
                            scene.addItem(marker_item)
                            group.add(marker_item)
                            drawn.append(marker_item)

                        # A via port (from_layername/to_layername, not target_layername)
                        # whose drawn marker polygon has finite size in BOTH x and y isn't
                        # meshed as that full rectangle. gds2palace's add_ports()
                        # (util_simulation_setup.py) makes one of two things from it:
                        # - a narrow box (a line): one sheet along the longer axis, at the
                        #   min edge of the shorter axis (not its center);
                        # - a shape with area (gds2palace 0.12.0 and newer, see
                        #   via_port_is_tube()): a tube port, the four side walls of the
                        #   bounding box.
                        # Show those effective sheets so a finite-area via port doesn't
                        # look like it becomes a full sheet.
                        # Unlike the fixed-pixel-size markers above, this must scale/pan
                        # with the real geometry, so it's added directly rather than
                        # through the ItemIgnoresTransformations + setPos() path.
                        if is_via_port:
                            size_x = poly.xmax - poly.xmin
                            size_y = poly.ymax - poly.ymin
                            if size_x > 0 and size_y > 0:
                                is_tube = _via_port_is_tube(size_x, size_y)
                                x0, x1, y0, y1 = poly.xmin, poly.xmax, -poly.ymin, -poly.ymax
                                if is_tube:
                                    lines = [QLineF(QPointF(x0, y0), QPointF(x0, y1)), QLineF(QPointF(x1, y0), QPointF(x1, y1)),
                                             QLineF(QPointF(x0, y0), QPointF(x1, y0)), QLineF(QPointF(x0, y1), QPointF(x1, y1))]
                                    sheet_tooltip = (" - tube port: the four side walls of the drawn shape "
                                                     "(for a port that stands for a conductor, not de-embedded)")
                                elif size_y > size_x:
                                    lines = [QLineF(QPointF(x0, y0), QPointF(x0, y1))]
                                else:
                                    lines = [QLineF(QPointF(x0, y0), QPointF(x1, y0))]
                                if not is_tube:
                                    sheet_tooltip = (" - effective via port sheet "
                                                     "(gds2palace pins the shorter axis to its min edge)")
                                for line in lines:
                                    centerline_item = QGraphicsLineItem(line)
                                    # fat and dashed, deliberately much bolder than the
                                    # input frame's own solid MARKER_OUTLINE_WIDTH
                                    # outline, so it reads as the actual simulated sheet
                                    # rather than getting lost inside the drawn rectangle
                                    centerline_pen = QPen(QColor(outline_color), MARKER_OUTLINE_WIDTH * 2)
                                    centerline_pen.setCosmetic(True)
                                    centerline_pen.setStyle(Qt.DashLine)
                                    centerline_item.setPen(centerline_pen)
                                    centerline_item.setToolTip(tooltip + sheet_tooltip)
                                    centerline_item.setZValue(marker_zvalue + 1)
                                    scene.addItem(centerline_item)
                                    group.add(centerline_item)
                                    drawn.append(centerline_item)

                        text = QGraphicsSimpleTextItem(label_text)
                        font = QFont()
                        font.setBold(True)
                        text.setFont(font)
                        text.setBrush(QBrush(QColor("white")))
                        text.setFlag(QGraphicsItem.ItemIgnoresTransformations, True)
                        # setPos() below places the *item's own origin* (top-left of
                        # its bounding rect, not its center) at the marker location -
                        # use a local setTransform() to center the glyph on that
                        # origin first; it combines independently of the setPos()
                        # that follows
                        text_rect = text.boundingRect()
                        text.setTransform(QTransform.fromTranslate(-text_rect.width() / 2, -text_rect.height() / 2))
                        text.setPos(center_x, center_y)
                        # a *uniform* z-value across every marker (not just "above
                        # this marker's own symbol") - two nearby markers' items
                        # interleave by scene insertion order at equal z, so
                        # without this a later-drawn marker could cover an
                        # earlier one's label
                        text.setZValue(marker_zvalue + 2)
                        scene.addItem(text)
                        group.add(text)
                        drawn.append(text)
                        if kind == "port":
                            self._port_marks.append({
                                "label": label_text, "tooltip": tooltip, "color": outline_color,
                                "direction": marker.get("direction", ""),
                                "box": (poly.xmin, poly.xmax, poly.ymin, poly.ymax), "items": drawn,
                                "item_tips": [i.toolTip() for i in drawn]})

                    # only selectable if at least one of its polygons actually has
                    # area to highlight (see _polygon_has_area()) - otherwise the
                    # row would look clickable but could never show anything
                    highlightable = tooltip in self._layer_items_by_name
                    self._add_legend_row(outline_color, tooltip, group,
                                          layer_name=tooltip if highlightable else None)

            self._info_base_text = (
                f"GDS: {os.path.basename(gds_path_to_read)}   "
                f"Cell: {saved_values['cellname'] or '(top cell)'}   "
                f"Purpose: {saved_values['purpose']}")

            # re-apply any active cross-window highlight - the polygon items it
            # outlines were just rebuilt from scratch above; this also refreshes
            # info_label (base text + selection, if any) via _update_info_label()
            self.set_highlighted_layer(self._highlighted_layer_name)

            self._box_rect = None
            self._draw_simulation_box()

            # fit the layout and its box: labels have a fixed size in pixels, and on a small layout they would
            # dominate the bounding rectangle and leave the layout small in a corner
            rect = scene.itemsBoundingRect()
            if self._box_rect is not None:
                m = 0.18 * max(self._box_rect.width(), self._box_rect.height())
                rect = self._box_rect.adjusted(-m, -m, m, m)
            if not rect.isEmpty():
                scene.setSceneRect(rect)
                self.canvas.fitInView(rect, Qt.KeepAspectRatio)
        finally:
            QApplication.restoreOverrideCursor()
