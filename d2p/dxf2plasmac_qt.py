import math
import os
import sys
from pathlib import Path

from qtpy import API_NAME
from qtpy.QtCore import (
    QPointF,
    QRectF,
    QSettings,
    QSize,
    Qt,
    QTimer,
)
from qtpy.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QIcon,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
    QPolygonF,
)
from qtpy.QtWidgets import (
    QAction,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsScene,
    QGraphicsView,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSpacerItem,
    QStackedWidget,
    QStyle,
    QStyleOptionGraphicsItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)
from shapely.geometry import (
    GeometryCollection,
    MultiPolygon,
    Polygon,
)

import dxf2plasmac_core

if sys.version_info >= (3, 12):
    from typing import override
else:
    from typing_extensions import override

TAG_LAYER    = 0
TAG_MODE     = 1
TAG_SEQUENCE = 2
TAG_SEGMENT  = 3
TAG_TYPE     = 4
TAG_COLOR    = 5

def get_asset_path(relative_path: str) -> str:
    ''' resolves paths for local pixi development and compiled pyinstaller bundles '''
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


class Canvas(QGraphicsView):
    ''' QGraphicsView with no scrollbars, with mouse and button zoom/pan '''
    def __init__(self, scene: QGraphicsScene):
        super().__init__(scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self._is_panning = False
        self._pan_mode_active = True
        self._pan_start = None

    def zoom_all(self):
        ''' zoom to fit with a delay to ensure processing is complete '''
        self.scene().setSceneRect(self.scene().itemsBoundingRect())
        QTimer.singleShot(0, self.zoom_all_zoom)

    def zoom_all_zoom(self):
        ''' complete the zoom '''
        pad = 8
        rect = self.scene().itemsBoundingRect()
        if not rect.isNull():
            rect.adjust(-pad, -pad, pad, pad)
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def zoom_step(self, factor, anchor_pos=None):
        ''' zoom by mouse wheel or button steps '''
        if anchor_pos is None:
            anchor_pos = self.viewport().rect().center()
        old_pos = self.mapToScene(anchor_pos)
        self.scale(factor, factor)
        new_pos = self.mapToScene(anchor_pos)
        delta = new_pos - old_pos
        self.translate(delta.x(), delta.y())

    def pan_step(self, x, y):
        ''' pan by right mouse drag or buttons '''
        scale = self.transform().m11()
        self.translate(x / scale, y / scale)

    @override
    def wheelEvent(self, event):
        ''' zoom by wheel '''
        zoom_factor = 1.05 if event.angleDelta().y() > 0 else (1 / 1.05)
        self.zoom_step(zoom_factor, event.pos())

    @override
    def mousePressEvent(self, event):
        ''' start pan by right mouse '''
        if event.button() == Qt.MouseButton.RightButton:
            self._is_panning = True
            self._pan_start = event.pos()
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    @override
    def mouseMoveEvent(self, event):
        ''' pan by mouse drag '''
        if self._is_panning and self._pan_start is not None:
            delta = event.pos() - self._pan_start
            self._pan_start = event.pos()
            self.pan_step(delta.x(), delta.y())
            event.accept()
        else:
            super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event):
        ''' end pan by mouse '''
        if self._is_panning:
            self._is_panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class OutlinePath(QGraphicsPathItem):
    ''' simple outline path without selection '''
    @override
    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(max(self.pen().widthF(), 1))
        return stroker.createStroke(self.path())


class OutlineCutPath(OutlinePath):
    ''' outline path with a selection marker cross '''
    def __init__(self, parent, path, marker_item):
        super().__init__(path)
        self.parent = parent
        self.marker = marker_item
        self.setAcceptHoverEvents(True)

    def get_closest_point(self, local_pos, samples=200):
        ''' find closest point on the path to the mouse '''
        path = self.path()
        closest_pt = QPointF()
        min_dist = float('inf')
        # coarse search along the path
        best_t = 0.0
        for i in range(samples + 1):
              t = i / samples
              pt = path.pointAtPercent(t)
              dist = math.hypot(pt.x() - local_pos.x(), pt.y() - local_pos.y())
              if dist < min_dist:
                    min_dist = dist
                    closest_pt = pt
                    best_t = t
        # fine search around the best_t for sub-pixel accuracy
        step = 1.0 / samples
        start_t = max(0.0, best_t - step)
        end_t = min(1.0, best_t + step)
        for i in range(21):
          t = start_t + (end_t - start_t) * (i / 20.0)
          pt = path.pointAtPercent(t)
          dist = math.hypot(pt.x() - local_pos.x(), pt.y() - local_pos.y())
          if dist < min_dist:
            min_dist = dist
            closest_pt = pt
        return closest_pt

    @override
    def paint(self, painter, option, widget=None):
        ''' hide item selection rectangle '''
        opt = QStyleOptionGraphicsItem(option)
        opt.state &= ~QStyle.StateFlag.State_Selected
        super().paint(painter, opt, widget)

    @override
    def hoverMoveEvent(self, event):
        ''' show and update the marker cross position '''
        closest_pt = self.get_closest_point(event.pos())
        self.marker.setPos(self.mapToScene(closest_pt))
        self.marker.setVisible(True)
        super().hoverMoveEvent(event)

    @override
    def hoverLeaveEvent(self, event):
        ''' hide the marker cross when the mouse leaves the line.'''
        if not self.parent.selected_item:
            self.marker.setVisible(False)
        if event:
            super().hoverLeaveEvent(event)


class DXFGUI(QStackedWidget):
    def __init__(self, units='metric', scribe=False, icon_color='#000000', settings=None):
        super().__init__()
        self.initialized = False
        self.settings = settings if settings else QSettings('dxf2plasmac', 'QtPlasmaC')
        self.scene = QGraphicsScene(-5000, -5000, 10000, 10000)
        self.scene.selectionChanged.connect(self.item_selection_changed)
        self.canvas = Canvas(self.scene)
        self.icon_path = get_asset_path(os.path.join('assets', 'icons'))
        self.current_path = self.settings.value('current-path', '', str)
        self.new_file = ''
        self.gcode_file = ''
        self.selected_item = ''
        self.last_plot = (0.0, 0.0)
        self.cross_marker = None
        self.canvas_color = '#9a9a9a'
        self.shape_color = '#5d5d5d'
        self.rapid_color = '#bebebe'
        self.leadin_color = '#3c70f7'
        self.cut_color_external = '#dc0000'
        self.cut_color_internal = '#00dc00'
        self.spot_color = '#0000dc'
        self.scribe_color = '#dc00dc'
        self.invalid_color  = '#ffff00'
        self.cross_marker_color = '#ff0000'
        self.origin_marker_color = '#000000'
        self.icon_color = icon_color
        self.menu_width = 120
        self.D2P = dxf2plasmac_core.DXF2Plasmac(units, scribe)
        self._setup_ui()
        self.hole_check.setChecked(self.settings.value('small-holes', False, bool))
        self.spot_size.setValue(self.settings.value('spot-size', 0, float))
        self.D2P.small_hole_type = 1 if self.hole_check.isChecked() else 0
        self.D2P.spot_diameter = self.spot_size.value()
        self.initialized = True
        print(f"dxf2plasmac for {API_NAME}")

    @override
    def hideEvent(self, a0):
        self.settings.setValue('current-path', self.current_path)
        self.settings.setValue('small-holes', self.hole_check.isChecked())
        self.settings.setValue('spot-size', self.spot_size.value())
        super().hideEvent(a0)

    def set_checkbuttons(self):
        buttons = self.layer_group.findChildren(QCheckBox)
        for button in buttons:
            button.setChecked(True)
        self.D2P.ignored = []
        self.show_rapids.setChecked(True)
        self.show_lead_ins.setChecked(True)
        self.show_feeds.setChecked(True)
        self.show_spots.setChecked(True)
        self.show_shapes.setChecked(True)

    def import_dxf(self):
        ''' load and process a dxf file '''
        file, _ = QFileDialog.getOpenFileName(
            self,
            'Open DXF File',
            filter='DXF File (*.dxf);;Any File (*)',
            directory=self.current_path,
            options=QFileDialog.Option.DontUseNativeDialog
        )
        if file:
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
            self.set_checkbuttons()
            self.status.setText(f"dxf file: {Path(file).name}")
            self.current_path = str(Path(file).parent)
            self.new_file = True
            self.D2P.open_dxf(file)
            if self.error_check():
                return
            self.create_layer_widgets()
            post = 'in' if self.D2P.units == 'imperial' else 'mm'
            self.status.setText(f"dxf file: {Path(file).name}     Size: {self.D2P.size[0]}{post} x {self.D2P.size[1]}{post}")
            self.do_plot()

    def export_gcode(self):
        ''' write gcode to a file '''
        path = os.path.join(self.current_path, Path(self.D2P.loaded_file).stem)
        file, _ = QFileDialog.getSaveFileName(
            self,
            'Save GCode File',
            f"{path}.ngc",
            filter='GCode File (*.ngc);;Any File (*)',
            options=QFileDialog.Option.DontUseNativeDialog
        )
        if file:
            self.gcode_file = file
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
            self.D2P.write_gcode(file)
            self.error_check()

    def reload(self, buttons=False):
        ''' reload current file or project '''
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        if buttons:
            self.set_checkbuttons()
        self.D2P.reload_file()
        if self.error_check():
            return
        self.create_layer_widgets()
        post = 'in' if self.D2P.units == 'imperial' else 'mm'
        self.status.setText(f"dxf file: {Path(self.D2P.loaded_file).name}     Size: {self.D2P.size[0]}{post} x {self.D2P.size[1]}{post}")
        # self.new_file = True # if we want to zoom all after reload
        self.do_plot()

    def open_project(self):
        ''' open a saved project '''
        file, _ = QFileDialog.getOpenFileName(
            self,
            'Open Project',
            filter='Project File (*.d2p);;Any File(*)',
            directory=self.current_path,
            options=QFileDialog.Option.DontUseNativeDialog
        )
        if file:
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
            self.set_checkbuttons()
            self.status.setText(f"project file: {Path(file).name}")
            self.current_path = str(Path(file).parent)
            self.new_file = True
            self.selected_item = ''
            self.D2P.open_project(file)
            if self.error_check():
                return
            self.hole_check.setChecked(self.D2P.small_hole_type != 0)
            self.spot_size.setValue(self.D2P.spot_diameter)
            self.create_layer_widgets()
            post = 'in' if self.D2P.units == 'imperial' else 'mm'
            self.status.setText(f"project file: {Path(file).name}     Size: {self.D2P.size[0]}{post} x {self.D2P.size[1]}{post}")
            self.do_plot()

    def save_project(self):
        ''' save job as a project '''
        path = os.path.join(self.current_path, Path(self.D2P.loaded_file).stem)
        file, _ = QFileDialog.getSaveFileName(
            self,
            'Save Project',
            f"{path}.d2p",
            filter='Project File (*.d2p);;(Any File (*)',
            options=QFileDialog.Option.DontUseNativeDialog
        )
        if file:
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
            self.current_path = str(Path(file).parent)
            self.D2P.save_project(file)
            self.error_check()

    def show_about(self):
        title = f"dxf2plasmac\n\nVersion: {dxf2plasmac_core.VERSION} on {API_NAME}"
        message = (
            'A basic converter from DXF to QtPlasmaC G-code'
            '\n'
            '\nPortions of this software utilize the following:'
            '\nezdxf library. <https://github.com/mozman/ezdxf>'
            '\nshapely library <https://github.com/shapely/shapely>'
            '\n'
            '\nLicensing info for these can be found in ATTRIBUTIONS.md'
        )
        mb = QMessageBox(self)
        mb.setIcon(QMessageBox.Icon.Information)
        mb.setText(title)
        mb.setInformativeText(message)
        mb.setStandardButtons(QMessageBox.StandardButton.Ok)
        mb.exec()

    def do_plot(self):
        ''' plot the job '''
        QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
        self.last_plot = (0.0, 0.0)
        self.plot(self.D2P.shape_points, 'shape', True)
        if self.D2P.scribe_points:
            self.plot(self.D2P.scribe_points, 'scribe', False)
        if self.D2P.spot_points:
            self.plot(self.D2P.spot_points, 'spot', False)
        if self.D2P.cut_points:
            self.plot(self.D2P.cut_points, 'cut', False)
        if getattr(self.D2P, 'collision_geometries', None):
            self.plot_collisions()
        if self.new_file:
            self.canvas.zoom_all()
            self.new_file = False

    def plot(self, points, mode:str='shape', clear:bool=False):
        ''' plot a shape or a cut '''
        target_min = 1.0 * self.D2P.scale
        target = max(max(self.D2P.size[0], self.D2P.size[1]) / 50, target_min)
        seq = 0
        # keep pyright quiet
        path = ''
        item = ''
        # delete all existing objects
        if clear:
            self.scene.clear()
            self.cross_marker = self.create_cross_marker(self.cross_marker_color)
            self.scene.addItem(self.cross_marker)
        # draw origin pointers once only
        if mode == 'shape':
            self.create_origin_marker(self.origin_marker_color, target)
        # iterate through layers
        for layer in self.D2P.layers:
            # get appropriate cut sequence ignored
            if layer in self.D2P.ignored:
                continue
            if mode == 'scribe':
                paths = self.D2P.sequences[layer]['scribe']
            elif mode == 'spot':
                paths = self.D2P.sequences[layer]['spot']
            elif mode == 'cut':
                paths = self.D2P.sequences[layer]['cut']
            else:
                # scribe was added in v1.1 and will not be in earlier projects
                if self.D2P.scribe_points is not None:
                    paths = self.D2P.sequences[layer]['scribe'] + self.D2P.sequences[layer]['spot'] + self.D2P.sequences[layer]['cut']
                else:
                    paths = self.D2P.sequences[layer]['spot'] + self.D2P.sequences[layer]['cut']
            # iterate through paths
            for seq, cut in enumerate(paths):
                if not points or not points[layer][cut]:
                    continue
                # iterate through segments
                for segment in points[layer][cut]:
                    line = points[layer][cut][segment]
                    if 'start' not in line:
                        continue
                    # get x and y, invert y
                    x1 = line['start'][0] if segment > 0 or mode == 'shape' else self.last_plot[0]
                    y1 = line['start'][1] * -1 if segment > 0 or mode == 'shape' else self.last_plot[1] * -1
                    x2 = line['end'][0]
                    y2 = line['end'][1] * -1
                    if mode != 'shape':
                        self.last_plot = (line['end'][0], line['end'][1])
                    color = (
                        QColor(self.rapid_color) if segment == 0 else
                        QColor(self.scribe_color) if mode == 'scribe' else
                        QColor(self.spot_color) if mode == 'spot' else
                        QColor(self.shape_color) if mode == 'shape' else
                        QColor(self.invalid_color) if not self.D2P.sequences[layer]['lead-in'][cut]['valid'] else
                        QColor(self.leadin_color) if segment == 1 else
                        QColor(self.cut_color_external) if self.D2P.sequences[layer]['external'][cut] else
                        QColor(self.cut_color_internal)
                    )
                    seg_type = (
                        'rapid' if segment == 0 else
                        'lead-in' if segment == 1 else
                        'scribe' if mode == 'scribe' else
                        'spot' if mode == 'spot' else
                        'feed' if mode == 'cut' else
                        'shape'
                    )
                    pen = QPen(color, 2)
                    pen.setCosmetic(True)
                    # rapid segment
                    if segment == 0:
                        path = QPainterPath()
                        path.moveTo(x1, y1)
                        path.lineTo(x2, y2)
                        # add an arrow to center point
                        xc = (x1 + x2) / 2
                        yc = (y1 + y2) / 2
                        ang = math.atan2(y2-y1, x2-x1)
                        xs = xc + target * math.cos(ang + math.radians(150))
                        ys = yc + target * math.sin(ang + math.radians(150))
                        xe = xc + target * math.cos(ang + math.radians(210))
                        ye = yc + target * math.sin(ang + math.radians(210))
                        path.moveTo(xs, ys)
                        path.lineTo(xc, yc)
                        path.lineTo(xe, ye)
                    # arc lead-in segment
                    elif segment == 1 and 'cp' in line:
                        x = line['cp'][0]
                        y = line['cp'][1] * -1
                        r = line['r']
                        ang = line['sa']
                        span = line['e']
                        path = QPainterPath()
                        path.arcMoveTo(QRectF(x-r, y-r, r*2, r*2), ang)
                        path.arcTo(QRectF(x-r, y-r, r*2, r*2), ang, span)
                    # circle
                    elif 'cp' in line:
                        x = line['cp'][0]
                        y = line['cp'][1] * -1
                        r = line['r']
                        path = QPainterPath()
                        path.addEllipse(x-r, y-r, r*2, r*2)
                    # line
                    else:
                        path = QPainterPath()
                        path.moveTo(x1, y1)
                        path.lineTo(x2, y2)
                    # segment 0 (rapid) is not modifiable therefore not selectable
                    if segment == 0:
                        item = self.scene.addPath(path, pen)
                    else:
                        item = OutlinePath(path) if mode == 'shape' else OutlineCutPath(self, path, self.cross_marker)
                        # use brush without pen when spotting
                        if mode == 'spot':
                            item.setBrush(QBrush(QColor(color), Qt.BrushStyle.SolidPattern))
                            item.setPen(QPen(Qt.PenStyle.NoPen))
                        # use pen for everything else
                        else:
                            item.setPen(pen)
                        if mode in ['cut', 'spot', 'scribe']:
                            item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
                        self.scene.addItem(item)
                    # tag all segments
                    item.setData(TAG_LAYER, layer)
                    item.setData(TAG_MODE, mode)
                    item.setData(TAG_SEQUENCE, str(seq))
                    item.setData(TAG_SEGMENT, str(line['seg']))
                    item.setData(TAG_TYPE, seg_type)
                    item.setData(TAG_COLOR, QColor(color).name())
        self.hide_paths_by_tag()
        QApplication.restoreOverrideCursor()

    def plot_collisions(self):
        ''' highlight unresolved external collisions '''
        color = QColor(self.invalid_color)
        pen = QPen(color, 2)
        pen.setCosmetic(True)
        fill = QColor(color)
        fill.setAlpha(90)
        brush = QBrush(fill)

        def _shapely_to_path(geom) -> QPainterPath:
            p = QPainterPath()
            p.setFillRule(Qt.FillRule.OddEvenFill)
            if geom.is_empty:
                return p
            if isinstance(geom, Polygon):
                p.addPolygon(QPolygonF([QPointF(x, y * -1) for x, y in geom.exterior.coords]))
                for interior in geom.interiors:
                    p.addPolygon(QPolygonF([QPointF(x, y * -1) for x, y in interior.coords]))
            elif isinstance(geom, (MultiPolygon, GeometryCollection)):
                for sub in geom.geoms:
                    p.addPath(_shapely_to_path(sub))
            return p

        for geom in self.D2P.collision_geometries:
            item = self.scene.addPath(_shapely_to_path(geom), pen, brush)
            item.setZValue(100)
            item.setData(TAG_TYPE, 'collision')

    def hide_paths_by_tag(self):
        ''' show/hide paths by tag '''
#FIXME  if this causes performance hit on large files
#       it may be worthwhile making a tag dict rather
#       than iterating through every item in the scene
        layer_boxes = self.layer_group.findChildren(QCheckBox)
        hide_layers = [cb.text().strip() for cb in layer_boxes if not cb.isChecked()]
        hide_types = []
        if not self.show_rapids.isChecked(): hide_types.append('rapid')
        if not self.show_lead_ins.isChecked(): hide_types.append('lead-in')
        if not self.show_feeds.isChecked(): hide_types.append('feed')
        if not self.show_spots.isChecked(): hide_types.append('spot')
        if self.D2P.scribe and not self.show_scribes.isChecked(): hide_types.append('scribe')
        if not self.show_shapes.isChecked(): hide_types.append('shape')
        for item in self.scene.items():
            if item == self.cross_marker:
                continue
            item.setVisible(True)
            if isinstance(item, QGraphicsPathItem):
                if hide_layers and item.data(TAG_LAYER) in hide_layers:
                    item.setVisible(False)
                if hide_types and item.data(TAG_TYPE) in hide_types:
                    item.setVisible(False)

    def toggle_layer(self, state, layer):
        ''' show/hide layers by name '''
        if state:
            self.D2P.ignored.remove(layer)
        else:
            self.D2P.ignored.append(layer)
        self.do_plot()

    def create_cross_marker(self, color='#FF0000'):
        ''' create a marker cross '''
        size = self.D2P.size[0] / 40
        pen = QPen(QColor(color), 2)
        pen.setCosmetic(True)
        path = QPainterPath()
        path.moveTo(-size, -size)
        path.lineTo(size, size)
        path.moveTo(-size, size)
        path.lineTo(size, -size)
        cross = QGraphicsPathItem(path)
        cross.setPen(pen)
        cross.setVisible(False)
        return cross

    def create_origin_marker(self, color='#000000', target=1.0):
        ''' create a marker for the origin '''
        pen = QPen(QColor(color), 2)
        pen.setCosmetic(True)
        path = QPainterPath()
        path.moveTo(-target, 0)
        path.lineTo(-target/2, 0)
        path.moveTo(target, 0)
        path.lineTo(target/2, 0)
        path.moveTo(0, -target)
        path.lineTo(0, -target/2)
        path.moveTo(0, target)
        path.lineTo(0, target/2)
        cross = QGraphicsPathItem(path)
        cross.setPen(pen)
        self.scene.addItem(cross)
        ring = QGraphicsEllipseItem(target/-1.5, target/-1.5, target*1.5, target*1.5)
        ring.setPen(pen)
        self.scene.addItem(ring)

    def create_layer_widgets(self):
        ''' create layer checkboxes in the sidebar '''
        self.clear_layout(self.layer_layout)
        for layer in self.D2P.layers:
            if layer == 'scribe' and not self.D2P.scribe:
                continue
            check = QCheckBox(f" {layer}")
            if layer not in self.D2P.ignored:
                check.setChecked(True)
            check.stateChanged.connect(lambda s, l=layer: self.toggle_layer(s, l))
            check.setToolTip(self.layer_tt)
            self.layer_layout.addWidget(check)

    def clear_layout(self, layout):
        ''' remove layer checkboxes from the sidebar '''
        if layout is not None:
            while layout.count():
                item = layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

    def load_material_file(self, file):
        ''' load materials from material file '''
        self.D2P.load_materials(file)
        if self.error_check():
            return
        self.material_select.clear()
        self.material_select.addItems(self.D2P.material_names)
        self.show_material()
        if self.D2P.loaded_file:
            self.do_plot()

    def show_material(self):
        ''' display material values in the sidebar'''
        self.kerf_width.setValue(float(self.D2P.material['kw']))
        self.cut_speed.setValue(float(self.D2P.material['fr']))
        self.cut_height.setValue(float(self.D2P.material['ch']))
        self.pierce_height.setValue(float(self.D2P.material['ph']))
        self.pierce_delay.setValue(float(self.D2P.material['pd']))

    def material_selected(self, _event):
        ''' new material selected ''' # 1: Default
        material = self.material_select.currentText()
        if material != '1: Default':
            self.D2P.select_material(material.split(':')[0].strip())
            self.show_material()
            if self.D2P.loaded_file:
                self.do_plot()

    def kerf_width_changed(self, value):
        ''' kerf width changed, redraw if required '''
        self.D2P.change_kerf_width(value)
        self.do_plot()

    def hole_check_changed(self):
        self.D2P.small_hole_type = 1 if self.hole_check.isChecked() else 0

    def spot_size_changed(self):
        if self.initialized:
            self.D2P.change_spot_size(self.spot_size.value())
            self.error_check()
            # if self.D2P.loaded_file:
            self.do_plot()

    def get_path_coord_from_global(self, global_pos) -> QPointF:
        ''' get path real coordinate from the global coordinate '''
        path = self.selected_item
        viewport_pos = self.canvas.viewport().mapFromGlobal(global_pos)
        scene_pos = self.canvas.mapToScene(viewport_pos)
        path_pos = path.mapFromScene(scene_pos)
        return path_pos

    def cut_sequence_changed(self, mode, cut, seq, layer):
        ''' cut sequence has been changed '''
        # add 1 here so user doesn't see cut sequence #0
        mini = 1
        maxi = len(self.D2P.sequences[layer][mode])
        new_seq, ok = QInputDialog.getInt(self,
                'Cut Sequence',
                f"Select a new {mode} position\nfrom {mini} to {maxi}",
                seq + 1,
                mini,
                maxi,
                1)
        if ok and new_seq != seq + 1:
            self.D2P.change_cut_sequence(mode, layer, cut, new_seq)

    def cut_start_changed(self, mode, layer, cut, segment):
        ''' start segment has been changed '''
        x = self.cross_marker.x() if self.cross_marker is not None else 0
        y = self.cross_marker.y() if self.cross_marker is not None else 0
        pos = (x, -y)
        if mode == 'scribe':
            data = self.D2P.scribe_points[layer][cut][int(segment)]
        else:
            data = self.D2P.cut_points[layer][cut][int(segment)]
        # circle
        if 'cp' in data:
            ang = math.atan2(pos[1]-data['cp'][1], pos[0]-data['cp'][0])
            self.D2P.change_cut_start_angle(mode, layer, cut, math.degrees(ang))
        # line
        else:
            self.D2P.change_cut_start_position(mode, layer, cut, int(segment), pos)

    def lead_in_length_changed(self, cut, radius, external_cut, layer):
        ''' lead-in length has been changed '''
        maxi = radius if radius and radius < self.D2P.small_hole_dia and not external_cut else 10
        length, ok = QInputDialog.getDouble(self,
                'Lead-in Length',
                f"Enter a new lead-in length\nfom 0 to {maxi}",
                self.D2P.sequences[layer]['lead-in'][cut]['length'],
                0,
                maxi,
                2)
        if ok:
            self.D2P.change_lead_in_length(layer, cut, length)

    def lead_in_angle_changed(self, cut, layer):
        ''' lead-in angle has been changed '''
        angle, ok = QInputDialog.getInt(self,
                'Lead-in Angle',
                'Enter lead-in angle:',
                self.D2P.sequences[layer]['lead-in'][cut]['angle'],
                10,
                90,
                 1)
        if ok:
            self.D2P.change_lead_in_angle(layer, cut, angle)

    def scribe_changed(self, state, cut, layer):
        self.D2P.change_scribe(state, layer, cut)
        self.error_check()

    def error_check(self):
        ''' display warnings and or errors '''
        QApplication.restoreOverrideCursor()
        QApplication.processEvents()  # Let cursor translation finish first
        if self.D2P.warning:
            QMessageBox.warning(self, 'Warning', '\n'.join(self.D2P.warning))
        if self.D2P.error:
            QMessageBox.critical(self, 'Error', self.D2P.error)
            return True
        return False

    def menu_popup(self, position, title, options) ->str:
        ''' context menu '''
        option = ''
        menu = QMenu(self)

        def answer(text):
            nonlocal option
            nonlocal menu
            option = text
            menu.close()

        menu.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        menu.setWindowModality(Qt.WindowModality.ApplicationModal)
        menu.setFixedWidth(self.menu_width)
        menu.setStyleSheet('QMenu{padding: 0px 0px; margin: 0px} QMenu::item{padding: 4px 4px; margin: 2px}')
        title_label = QLabel(title)
        title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        title_action = QWidgetAction(menu)
        title_action.setDefaultWidget(title_label)
        menu.addAction(title_action)
        menu.addSeparator()
        for opt in options:
            if opt:
                action = QAction(opt, self)
                action.triggered.connect(lambda checked=False, a=opt: answer(a))
                menu.addAction(action)
        menu.exec(position)
        return option

    def show_option_menu(self, position):
        ''' display the context menu at the mouse cursor position '''
        if self.selected_item:
            seq = int(self.selected_item.data(TAG_SEQUENCE))
            layer = self.selected_item.data(TAG_LAYER)
            mode = self.selected_item.data(TAG_MODE)
            cut = self.D2P.sequences[layer][mode][seq]
            path = self.D2P.paths[layer][self.D2P.sequences[layer][mode][seq]]
            segment = self.selected_item.data(TAG_SEGMENT)
            external_cut = self.D2P.sequences[layer]['external'][self.D2P.sequences[layer][mode][seq]]
            radius = path.get('r', None) if isinstance(path, dict) else None
            opts = []
            if segment == 0:
                return
            title = f"Layer '{layer}': {mode} {seq + 1}"
            if mode == 'scribe':
                opts.append('Change Scribe Sequence')
                opts.append('Set As Start Point')
                if layer != 'scribe':
                    opts.append('Scribe \u2192 Cut')
            elif mode == 'spot':
                opts.append('Change Spot Sequence')
            else:
                opts.append('Change Cut Sequence')
                if isinstance(path, dict) or path.is_closed:
                    opts.append('External \u2192 Internal' if self.D2P.sequences[layer]['external'][cut] else 'Internal \u2192 External')
                    opts.append('Set As Start Point')
                    if radius and radius > self.D2P.small_hole_dia / 2 or external_cut or not radius:
                        opts.append('Line \u2192 Arc' if self.D2P.sequences[layer]['lead-in'][cut]['type'] == 'line' else 'Arc \u2192 Line')
                        if self.D2P.sequences[layer]['lead-in'][cut]['type'] == 'line':
                            opts.append('Change Lead-in Angle')
                    opts.insert(-1, 'Change Lead-in Length')
                if self.D2P.scribe:
                    opts.append('Cut \u2192 Scribe')
            opts.append('Cancel')
            option = self.menu_popup(position, title, opts)
            valid = True
            match option:
                case 'Change Scribe Sequence':
                    self.cut_sequence_changed(mode, cut, seq, layer)
                case 'Change Spot Sequence':
                    self.cut_sequence_changed(mode, cut, seq, layer)
                case 'Change Cut Sequence':
                    self.cut_sequence_changed(mode, cut, seq, layer)
                case 'Internal \u2192 External' | 'External \u2192 Internal':
                    self.D2P.toggle_side(layer, cut)
                case 'Set As Start Point':
                    self.cut_start_changed(mode, layer, cut, segment)
                case 'Line \u2192 Arc' | 'Arc \u2192 Line':
                    self.D2P.toggle_lead(layer, cut)
                case 'Change Lead-in Length':
                    self.lead_in_length_changed(cut, radius, external_cut, layer)
                case 'Change Lead-in Angle':
                    self.lead_in_angle_changed(cut, layer)
                case 'Cut \u2192 Scribe' | 'Scribe \u2192 Cut':
                    state = option == 'Cut \u2192 Scribe'
                    self.scribe_changed(state, cut, layer)
                case _:
                    valid = False
            if valid:
                self.error_check()
                # ensure option is complete before plotting
                QTimer.singleShot(100, self.do_plot)
            self.selected_item = ''
            self.scene.clearSelection()
            if self.cross_marker:
                self.cross_marker.setVisible(False)

    def item_selection_changed(self):
        ''' item has been selected or deselected '''
        if self.scene.selectedItems():
            self.selected_item = self.scene.selectedItems()[0]
            self.show_option_menu(QCursor.pos())
        else:
            self.selected_item = ''

    def colorize_icon(self, image, color):
        path = os.path.join(self.icon_path, image)
        pixmap = QPixmap(path)
        painter = QPainter(pixmap)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        painter.fillRect(pixmap.rect(), QColor(color))
        painter.end()
        return QIcon(pixmap)

    def _setup_ui(self):
        ''' create the ui '''
        main = QWidget()
        self.addWidget(main)
        # layout
        layout = QGridLayout(main)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        # canvas at row 1 column 1
        layout.addWidget(self.canvas, 1, 1)
        # toolbar at row 0
        self.toolbar = QHBoxLayout()
        self.toolbar.setContentsMargins(0, 0, 0, 0)
        icon_size = 48
        pan_step = 50  # pixels per click
        spacing = 24
        # file
        btn_import_dxf = QToolButton()
        btn_import_dxf.setFixedSize(QSize(icon_size, icon_size))
        btn_import_dxf.setIcon(self.colorize_icon('import_dxf.png', self.icon_color))
        btn_import_dxf.setIconSize(QSize(icon_size, icon_size))
        btn_import_dxf.setToolTip('Import DXF file')
        btn_import_dxf.clicked.connect(self.import_dxf)
        self.toolbar.addWidget(btn_import_dxf)
        btn_export_gcode = QToolButton()
        btn_export_gcode.setFixedSize(QSize(icon_size, icon_size))
        btn_export_gcode.setIcon(self.colorize_icon('export_gcode.png', self.icon_color))
        btn_export_gcode.setIconSize(QSize(icon_size, icon_size))
        btn_export_gcode.setToolTip('Export Gcode file')
        btn_export_gcode.clicked.connect(self.export_gcode)
        self.toolbar.addWidget(btn_export_gcode)
        self.toolbar.addSpacing(spacing)
        # reload
        btn_reload = QToolButton()
        btn_reload.setFixedSize(QSize(icon_size, icon_size))
        btn_reload.setIcon(self.colorize_icon('reload.png', self.icon_color))
        btn_reload.setIconSize(QSize(icon_size, icon_size))
        btn_reload.setToolTip('Reload DXF file or project')
        btn_reload.clicked.connect(lambda _checked=False: self.reload(True))
        self.toolbar.addWidget(btn_reload)
        self.toolbar.addSpacing(spacing)
        # project
        btn_open_project = QToolButton()
        btn_open_project.setFixedSize(QSize(icon_size, icon_size))
        btn_open_project.setIcon(self.colorize_icon('open_project.png', self.icon_color))
        btn_open_project.setIconSize(QSize(icon_size, icon_size))
        btn_open_project.setToolTip('Open a saved project')
        btn_open_project.clicked.connect(self.open_project)
        self.toolbar.addWidget(btn_open_project)
        btn_save_project = QToolButton()
        btn_save_project.setFixedSize(QSize(icon_size, icon_size))
        btn_save_project.setIcon(self.colorize_icon('save_project.png', self.icon_color))
        btn_save_project.setIconSize(QSize(icon_size, icon_size))
        btn_save_project.setToolTip('Save a project')
        btn_save_project.clicked.connect(self.save_project)
        self.toolbar.addWidget(btn_save_project)
        self.toolbar.addSpacing(spacing)
        # info
        btn_info = QToolButton()
        btn_info.setFixedSize(QSize(icon_size, icon_size))
        btn_info.setIcon(self.colorize_icon('info.png', self.icon_color))
        btn_info.setIconSize(QSize(icon_size, icon_size))
        btn_info.setToolTip('Information')
        btn_info.clicked.connect(self.show_about)
        self.toolbar.addWidget(btn_info)
        self.toolbar.addSpacing(spacing)
        # zoom
        btn_zoom_all = QToolButton()
        btn_zoom_all.setFixedSize(QSize(icon_size, icon_size))
        btn_zoom_all.setIcon(self.colorize_icon('zoom_all.png', self.icon_color))
        btn_zoom_all.setIconSize(QSize(icon_size, icon_size))
        btn_zoom_all.clicked.connect(self.canvas.zoom_all)
        btn_zoom_all.setToolTip('Zoom to fit')
        self.toolbar.addWidget(btn_zoom_all)
        self.toolbar.addSpacing(spacing)
        btn_zoom_in = QToolButton()
        btn_zoom_in.setFixedSize(QSize(icon_size, icon_size))
        btn_zoom_in.setIcon(self.colorize_icon('zoom_in.png', self.icon_color))
        btn_zoom_in.setIconSize(QSize(icon_size, icon_size))
        btn_zoom_in.clicked.connect(lambda: self.canvas.zoom_step(1.25))
        btn_zoom_in.setToolTip('Zoom in')
        self.toolbar.addWidget(btn_zoom_in)
        btn_zoom_out = QToolButton()
        btn_zoom_out.setFixedSize(QSize(icon_size, icon_size))
        btn_zoom_out.setIcon(self.colorize_icon('zoom_out.png', self.icon_color))
        btn_zoom_out.setIconSize(QSize(icon_size, icon_size))
        btn_zoom_out.clicked.connect(lambda: self.canvas.zoom_step(0.8))
        btn_zoom_out.setToolTip('Zoom out')
        self.toolbar.addWidget(btn_zoom_out)
        self.toolbar.addSpacing(spacing)
        # pan
        btn_pan_left = QToolButton()
        btn_pan_left.setFixedSize(QSize(icon_size, icon_size))
        btn_pan_left.setIcon(self.colorize_icon('pan_left.png', self.icon_color))
        btn_pan_left.setIconSize(QSize(icon_size, icon_size))
        btn_pan_left.clicked.connect(lambda: self.canvas.pan_step(pan_step, 0))
        btn_pan_left.setToolTip('Pan left')
        self.toolbar.addWidget(btn_pan_left)
        btn_pan_right = QToolButton()
        btn_pan_right.setFixedSize(QSize(icon_size, icon_size))
        btn_pan_right.setIcon(self.colorize_icon('pan_right.png', self.icon_color))
        btn_pan_right.setIconSize(QSize(icon_size, icon_size))
        btn_pan_right.clicked.connect(lambda: self.canvas.pan_step(-pan_step, 0))
        btn_pan_right.setToolTip('Pan right')
        self.toolbar.addWidget(btn_pan_right)
        btn_pan_up = QToolButton()
        btn_pan_up.setFixedSize(QSize(icon_size, icon_size))
        btn_pan_up.setIcon(self.colorize_icon('pan_up.png', self.icon_color))
        btn_pan_up.setIconSize(QSize(icon_size, icon_size))
        btn_pan_up.clicked.connect(lambda: self.canvas.pan_step(0, pan_step))
        btn_pan_up.setToolTip('Pan up')
        self.toolbar.addWidget(btn_pan_up)
        btn_pan_down = QToolButton()
        btn_pan_down.setFixedSize(QSize(icon_size, icon_size))
        btn_pan_down.setIcon(self.colorize_icon('pan_down.png', self.icon_color))
        btn_pan_down.setIconSize(QSize(icon_size, icon_size))
        btn_pan_down.clicked.connect(lambda: self.canvas.pan_step(0, -pan_step))
        btn_pan_down.setToolTip('Pan down')
        self.toolbar.addWidget(btn_pan_down)
        self.toolbar_spacer = QSpacerItem(40, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.toolbar.addItem(self.toolbar_spacer)
        layout.addLayout(self.toolbar, 0, 0, 1, 2)
        # sidebar at row 1 column 0
        self.sidebar_container = QWidget()
        self.sidebar_container.setFixedWidth(180)
        sidebar = QVBoxLayout(self.sidebar_container)
        sidebar.setContentsMargins(0, 0, 0, 0)
        # layers
        self.layer_tt  = 'Layer Inhibit\n'
        self.layer_tt += 'Unchecked layers are not processed for the preview\n'
        self.layer_tt += 'nor are they sent to the resulting G-code'
        self.layer_group = QGroupBox('Layers')
        self.layer_group.setToolTip(self.layer_tt)
        self.layer_layout = QVBoxLayout(self.layer_group)
        self.layer_layout.setContentsMargins(0, 0, 0, 0)
        self.layer_layout.setSpacing(12)
        sidebar.addWidget(self.layer_group)
        # spacer
        sidebar_spacer1 = QSpacerItem(20, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sidebar.addItem(sidebar_spacer1)
        # view
        view_tt  = 'View Inhibit\n'
        view_tt += 'Unchecked paths are hidden from the preview\n'
        view_tt += 'they will be sent to the resulting G-code'
        view_group = QGroupBox('View')
        view_group.setToolTip(view_tt)
        view_layout = QVBoxLayout(view_group)
        view_layout.setContentsMargins(0, 0, 0, 0)
        view_layout.setSpacing(12)
        self.show_rapids = QCheckBox(' Rapid Segments')
        self.show_rapids.setChecked(True)
        self.show_rapids.stateChanged.connect(self.hide_paths_by_tag)
        self.show_rapids.setToolTip(view_tt)
        view_layout.addWidget(self.show_rapids)
        self.show_lead_ins = QCheckBox(' Lead-in Segments')
        self.show_lead_ins.setChecked(True)
        self.show_lead_ins.stateChanged.connect(self.hide_paths_by_tag)
        self.show_lead_ins.setToolTip(view_tt)
        view_layout.addWidget(self.show_lead_ins)
        self.show_feeds = QCheckBox(' Feed Segments')
        self.show_feeds.setChecked(True)
        self.show_feeds.stateChanged.connect(self.hide_paths_by_tag)
        self.show_feeds.setToolTip(view_tt)
        view_layout.addWidget(self.show_feeds)
        self.show_spots = QCheckBox(' Spotting Segments')
        self.show_spots.setChecked(True)
        self.show_spots.stateChanged.connect(self.hide_paths_by_tag)
        self.show_spots.setToolTip(view_tt)
        view_layout.addWidget(self.show_spots)
        self.show_scribes = QCheckBox(' Scribe Segments')
        self.show_scribes.setChecked(True)
        self.show_scribes.stateChanged.connect(self.hide_paths_by_tag)
        self.show_scribes.setToolTip(view_tt)
        view_layout.addWidget(self.show_scribes)
        if not self.D2P.scribe:
            self.show_scribes.hide()
        self.show_shapes = QCheckBox(' Shapes')
        self.show_shapes.setChecked(True)
        self.show_shapes.stateChanged.connect(self.hide_paths_by_tag)
        self.show_shapes.setToolTip(view_tt)
        view_layout.addWidget(self.show_shapes)
        sidebar.addWidget(view_group)
        # spacer
        sidebar_spacer2 = QSpacerItem(20, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sidebar.addItem(sidebar_spacer2)
        # holes
        hole_group = QGroupBox('Holes')
        hole_layout = QGridLayout(hole_group)
        hole_layout.setContentsMargins(0, 0, 0, 0)
        hole_layout.setSpacing(4)
        self.hole_check = QCheckBox(' Small Holes')
        self.hole_check.setChecked(True)
        self.hole_check.stateChanged.connect(self.hole_check_changed)
        self.hole_check.setToolTip('If checked small holes will cut slower')
        hole_layout.addWidget(self.hole_check, 0, 0, 1, 2)
        spot_size_L = QLabel('Spotting Size')
        spot_size_L.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        spot_size_L.setToolTip('Holes smaller than this will be spotted insead of being cut')
        hole_layout.addWidget(spot_size_L, 1, 0)
        self.spot_size = QDoubleSpinBox()
        self.spot_size.setRange(0, 20)
        self.spot_size.valueChanged.connect(lambda _checked=False: self.spot_size_changed())
        self.spot_size.setToolTip('Holes smaller than this will be spotted insead of being cut')
        hole_layout.addWidget(self.spot_size, 1, 1)
        sidebar.addWidget(hole_group)
        # spacer
        sidebar_spacer3 = QSpacerItem(20, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        sidebar.addItem(sidebar_spacer3)
        # materials
        material_group = QGroupBox('Material')
        material_layout = QGridLayout(material_group)
        material_layout.setContentsMargins(0, 0, 0, 0)
        material_layout.setSpacing(4)
        kerf_width_L = QLabel('Kerf Width')
        kerf_width_L.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        material_layout.addWidget(kerf_width_L, 0, 0)
        self.kerf_width = QDoubleSpinBox()
        self.kerf_width.setRange(0, 5)
        self.kerf_width.valueChanged.connect(self.kerf_width_changed)
        material_layout.addWidget(self.kerf_width, 0, 1)
        cut_speed_L = QLabel('CutSpeed')
        cut_speed_L.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        material_layout.addWidget(cut_speed_L, 1, 0)
        self.cut_speed = QDoubleSpinBox()
        self.cut_speed.setRange(0, 10000)
        material_layout.addWidget(self.cut_speed, 1, 1)
        cut_height_L = QLabel('Cut Height')
        cut_height_L.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        material_layout.addWidget(cut_height_L, 2, 0)
        self.cut_height = QDoubleSpinBox()
        self.cut_height.setRange(0, 10)
        material_layout.addWidget(self.cut_height, 2, 1)
        pierce_height_L = QLabel('Pierce Height')
        pierce_height_L.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        material_layout.addWidget(pierce_height_L, 3, 0)
        self.pierce_height = QDoubleSpinBox()
        self.pierce_height.setRange(0, 10)
        material_layout.addWidget(self.pierce_height, 3, 1)
        pierce_delay_L = QLabel('Pierce Delay')
        pierce_delay_L.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        material_layout.addWidget(pierce_delay_L, 4, 0)
        self.pierce_delay = QDoubleSpinBox()
        self.pierce_delay.setRange(0, 10)
        material_layout.addWidget(self.pierce_delay, 4, 1)
        sidebar.addWidget(material_group)
        layout.addWidget(self.sidebar_container, 1, 0)
        # statusbar at row 2 for material and status
        statusbar_container = QWidget()
        statusbar_container.setFixedHeight(24)
        statusbar = QHBoxLayout(statusbar_container)
        statusbar.setContentsMargins(0, 0, 0, 0)
        statusbar.setSpacing(8)
        material_L = QLabel('Material')
        material_L.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        material_L.setFixedWidth(84)
        statusbar.addWidget(material_L)
        self.material_select = QComboBox()
        self.material_select.setFixedWidth(200)
        self.material_select.activated.connect(self.material_selected)
        statusbar.addWidget(self.material_select)
        statusbar_spacer = QSpacerItem(20, 20, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        statusbar.addItem(statusbar_spacer)
        self.status = QLabel('')
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        statusbar.addWidget(self.status)
        statusbar.addSpacing(8)
        layout.addWidget(statusbar_container, 2, 0, 1, 2)
        # set a default material
        self.kerf_width.setValue(round(1.0 * self.D2P.scale, 2))
        self.cut_speed.setValue(round(1000.0 * self.D2P.scale, 2))
        self.cut_height.setValue(round(1.0 * self.D2P.scale, 2))
        self.pierce_height.setValue(round(3.0 * self.D2P.scale, 2))
        self.pierce_delay.setValue(1.0)
        self.material_select.addItem('1: Default')
        self.D2P.material['nu'] = '1'
        self.D2P.material['na'] = 'Default'
        self.D2P.material['ph'] = self.pierce_height.value()
        self.D2P.material['pd'] = self.pierce_delay.value()
        self.D2P.material['ch'] = self.cut_height.value()
        self.D2P.material['fr'] = self.cut_speed.value()
        self.D2P.material['kw'] = self.kerf_width.value()
        self.D2P.kerf = float(self.kerf_width.value())
