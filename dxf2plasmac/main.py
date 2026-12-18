import os
import sys
from pathlib import Path

from qtpy.QtCore import (
   QSettings,
    QSize,
    Qt,
)
from qtpy.QtGui import QColor
from qtpy.QtWidgets import (
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dxf2plasmac.dxf2plasmac_qt import DXFGUI

if sys.version_info >= (3, 12):
    from typing import override  # pyright: ignore[reportUnreachable]
else:
    from typing_extensions import override

def get_asset_path(relative_path: str) -> str:
    ''' resolves paths for local pixi development and compiled pyinstaller bundles '''
    try:
        base_path = sys._MEIPASS
    except AttributeError:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('dxf2plasmac')
        self.resize(1000, 650)
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        self.layout = QVBoxLayout(central_widget)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(0)
        self.stack = QStackedWidget()
        self.layout.addWidget(self.stack)
        self.icon_color = '#000000'
        self.material_file = ''
        self.settings = QSettings('dxf2plasmac', 'standalone')
        self.create_prefs_frame()
        self.load_preferences()
        self.dxf_gui = DXFGUI('metric', self.scribe_enable.isChecked(), self.icon_color)
        self.stack.insertWidget(0, self.dxf_gui)
        self.stack.setCurrentIndex(0)
        self.dxf_gui.sidebar_container.setFixedWidth(160)
        self.dxf_gui.menu_width = 164
        self.icon_path = get_asset_path(os.path.join('src', 'dxf2plasmac', 'assets', 'icons'))
        i_size = 48
        # settings toolbutton
        settings_btn = QToolButton()
        settings_btn.setFixedSize(i_size, i_size)
        settings_btn.setIcon(self.dxf_gui.colorize_icon('settings.png', QColor(self.icon_color)))
        settings_btn.setIconSize(QSize(i_size, i_size))
        settings_btn.setToolTip('Show settings page')
        settings_btn.clicked.connect(self.settings_toggle)
        self.dxf_gui.toolbar.insertWidget(10, settings_btn)
        self.dxf_gui.toolbar.insertSpacing(11, 24)
        # shutdown toolbutton
        shutdown_btn = QToolButton()
        shutdown_btn.setFixedSize(i_size, i_size)
        shutdown_btn.setIcon(self.dxf_gui.colorize_icon('power.png', QColor(self.icon_color)))
        shutdown_btn.setIconSize(QSize(i_size, i_size))
        shutdown_btn.setIconSize(QSize(28, 28))
        shutdown_btn.setToolTip('Shutdown')
        shutdown_btn.clicked.connect(self.close)
        self.dxf_gui.toolbar.addStretch()
        self.dxf_gui.toolbar.addWidget(shutdown_btn)
        # setup is complete so apply preferences
        self.apply_preferences()

    @override
    def hideEvent(self, a0):
        g = self.geometry()
        geom = f"{g.x()} {g.y()} {g.width()} {g.height()}"
        self.settings.setValue('geometry', geom)
        super().hideEvent(a0)

    def settings_toggle(self):
        ''' toggle view between main and settings pages '''
        self.stack.setCurrentIndex(not self.stack.currentIndex())

    def combo_right_align(self, widget):
        ''' right align combobox '''
        widget.setEditable(True)
        line_edit = widget.lineEdit()
        line_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        line_edit.setReadOnly(True)

    def create_prefs_frame(self):
        ''' create preferences frame '''
        # blank frame to cover the window
        pf = QFrame()
        self.stack.addWidget(pf)
        pf_layout = QVBoxLayout(pf)
        # smaller centered frame to contain the widgets
        prefs = QFrame()
        pf_layout.addWidget(prefs, alignment=Qt.AlignmentFlag.AlignCenter)
        # grid layout for widgets
        layout= QGridLayout(prefs)
        row = 0
        # parameter widgets
        params = QLabel('Parameters')
        params.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(params, row, 0, 1, 2)
        row += 1
        units = QLabel('Units')
        units.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(units, row, 0)
        self.units = QComboBox()
        self.units.addItems(['metric', 'imperial'])
        self.combo_right_align(self.units)
        layout.addWidget(self.units, row, 1)
        row += 1
        precision = QLabel('Precision')
        precision.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(precision, row, 0)
        self.precision = QComboBox()
        self.precision.addItems(['2', '3', '4', '5', '6'])
        self.combo_right_align(self.precision)
        layout.addWidget(self.precision, row, 1)
        row += 1
        lead_length = QLabel('Lead-in Length')
        lead_length.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(lead_length, row, 0)
        self.lead_length = QDoubleSpinBox()
        layout.addWidget(self.lead_length, row, 1)
        row += 1
        lead_angle = QLabel('Lead-in Angle')
        lead_angle.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(lead_angle, row, 0)
        self.lead_angle = QSpinBox()
        layout.addWidget(self.lead_angle, row, 1)
        row += 1
        lead_type = QLabel('Lead-in Type')
        lead_type.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(lead_type, row, 0)
        self.lead_type = QComboBox()
        self.lead_type.addItems(['line', 'arc'])
        self.combo_right_align(self.lead_type)
        layout.addWidget(self.lead_type, row, 1)
        row += 1
        small_hole = QLabel('Small Hole Dimeter')
        small_hole.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(small_hole, row, 0)
        self.small_hole = QDoubleSpinBox()
        layout.addWidget(self.small_hole, row, 1)
        row += 1
        scribeL = QLabel('Scribe Enable')
        scribeL.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(scribeL, row, 0)
        self.scribe_enable = QCheckBox()
        self.scribe_enable.setChecked(False)
        layout.addWidget(self.scribe_enable, row, 1)
        row += 1
        flattening = QLabel('Arc Flattening Distance')
        flattening.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(flattening, row, 0)
        self.flattening = QDoubleSpinBox()
        self.flattening.setDecimals(int(self.precision.currentText()) + 1)
        layout.addWidget(self.flattening, row, 1)
        row += 1
        gap = QLabel('Gap Tolerance')
        gap.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(gap, row, 0)
        self.gap = QDoubleSpinBox()
        self.gap.setDecimals(int(self.precision.currentText()) + 1)
        layout.addWidget(self.gap, row, 1)
        # material widgets
        row += 1
        materials = QLabel('Material File')
        materials.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(materials, row, 0)
        self.materials = QPushButton()
        self.materials.clicked.connect(self.set_material_file)
        layout.addWidget(self.materials, row, 1, 1, 4)
        # action widgets
        row += 1
        actions = QHBoxLayout()
#FIXME - action buttons not filling to the right
        # actions.setContentsMargins(0, 0, 0, 0)
        # actions.setSpacing(6)
        save = QPushButton('Save')
        save.setToolTip('Apply the current settings and save them')
        save.clicked.connect(self.save_prefs)
        actions.addWidget(save)
        apply = QPushButton('Apply')
        apply.setToolTip('Apply the current settings')
        apply.clicked.connect(self.apply_preferences)
        actions.addWidget(apply)
        reload = QPushButton('Reload')
        reload.setToolTip('Load the currently saved settings and apply them')
        reload.clicked.connect(self.reload_prefs)
        actions.addWidget(reload)
        close = QPushButton('Close')
        close.setToolTip('Close the settings page')
        close.clicked.connect(self.settings_toggle)
        actions.addWidget(close)
        close.setFocus()
        layout.addLayout(actions, row, 0, 1, 5)
        # color widgets
        row = 0
        colors = QLabel('Colors')
        colors.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(colors, row, 3, 1, 2)
        row += 1
        canvas = QLabel('Canvas Back')
        canvas.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(canvas, row, 3)
        self.canvas = QPushButton()
        self.canvas.clicked.connect(self.change_color)
        self.canvas.setText('#9a9a9a')
        layout.addWidget(self.canvas, row, 4)
        row += 1
        rapid = QLabel('Rapid Move')
        rapid.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(rapid, row, 3)
        self.rapid = QPushButton()
        self.rapid.clicked.connect(self.change_color)
        self.rapid.setText('#bebebe')
        layout.addWidget(self.rapid, row, 4)
        row += 1
        internal = QLabel('Internal Cut')
        internal.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(internal, row, 3)
        self.internal = QPushButton()
        self.internal.clicked.connect(self.change_color)
        self.internal.setText('#00dc00')
        layout.addWidget(self.internal, row, 4)
        row += 1
        external = QLabel('External Cut')
        external.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(external, row, 3)
        self.external = QPushButton()
        self.external.clicked.connect(self.change_color)
        self.external.setText('#dc0000')
        layout.addWidget(self.external, row, 4)
        row += 1
        shape = QLabel('Original Shape')
        shape.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(shape, row, 3)
        self.shape = QPushButton()
        self.shape.clicked.connect(self.change_color)
        self.shape.setText('#5d5d5d')
        layout.addWidget(self.shape, row, 4)
        row += 1
        spot = QLabel('Spotting')
        spot.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(spot, row, 3)
        self.spot = QPushButton()
        self.spot.clicked.connect(self.change_color)
        self.spot.setText('#0000dc')
        layout.addWidget(self.spot, row, 4)
        row += 1
        self.scribeL = QLabel('Scribing')
        self.scribeL.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.scribeL, row, 3)
        self.scribe = QPushButton()
        self.scribe.clicked.connect(self.change_color)
        self.scribe.setText('#dc00dc')
        layout.addWidget(self.scribe, row, 4)
        if not self.scribe_enable.isChecked():
            self.scribeL.hide()
            self.scribe.hide()
        row += 1
        leadin = QLabel('Lead-in')
        leadin.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(leadin, row, 3)
        self.leadin = QPushButton()
        self.leadin.clicked.connect(self.change_color)
        self.leadin.setText('#3c70f7')
        layout.addWidget(self.leadin, row, 4)
        row += 1
        invalid = QLabel('Invalid')
        invalid.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(invalid, row, 3)
        self.invalid = QPushButton()
        self.invalid.clicked.connect(self.change_color)
        self.invalid.setText('#ffff00')
        layout.addWidget(self.invalid, row, 4)

    def change_color(self):
        ''' change button color '''
        get_color = QColorDialog.getColor(
            initial=QColor(f"{self.sender().text()}"),
            parent=self,
            title="Select a Color"
        )
        if get_color.isValid():
            color = get_color.name()
            self.sender().setText(color)
            self.sender().setStyleSheet(f"background-color: {color};")

    def set_material_file(self, _event):
        ''' get and set material file '''
        hint = self.material_file if self.material_file else self.dxf_gui.current_path
        file, _ = QFileDialog.getOpenFileName(
            self,
            'Set Material File',
            hint,
            'QtPlasmaC Material File *.cfg;;Any File *',
            options=QFileDialog.DontUseNativeDialog
        )
        if file:
            self.material_file = file
            self.materials.setText(Path(self.material_file).name)
            self.dxf_gui.load_material_file(file)

    def save_prefs(self):
        ''' save button call '''
        self.apply_preferences()
        self.save_preferences()

    def reload_prefs(self):
        ''' reload button call '''
        self.load_preferences()
        self.apply_preferences()

    def apply_preferences(self):
        ''' apply preference page widget values to the gui '''
        self.dxf_gui.D2P.units = self.units.currentText()
        self.dxf_gui.D2P.precision = int(self.precision.currentText())
        self.dxf_gui.D2P.lead_length = self.lead_length.value()
        self.dxf_gui.D2P.lead_angle = self.lead_angle.value()
        self.dxf_gui.D2P.lead_type = self.lead_type.currentText()
        self.dxf_gui.D2P.small_hole = self.small_hole.value()
        self.dxf_gui.D2P.flattening_distance = self.flattening.value()
        self.dxf_gui.D2P.gap_tolerance = self.gap.value()
        self.dxf_gui.canvas_color = self.canvas.text()
        self.dxf_gui.rapid_color = self.rapid.text()
        self.dxf_gui.cut_color_internal = self.internal.text()
        self.dxf_gui.cut_color_external = self.external.text()
        self.dxf_gui.spot_color = self.spot.text()
        self.dxf_gui.scribe_color = self.scribe.text()
        self.dxf_gui.shape_color = self.shape.text()
        self.dxf_gui.leadin_color = self.leadin.text()
        self.dxf_gui.invalid_color = self.invalid.text()
        if self.material_file:
            self.materials.setText(Path(self.material_file).name)
            self.dxf_gui.load_material_file(self.material_file)
        self.dxf_gui.canvas.setStyleSheet(f"background-color: {self.canvas.text()}")
        if self.scribe_enable.isChecked():
            self.scribeL.show()
            self.scribe.show()
            self.dxf_gui.show_scribes.show()
            self.dxf_gui.D2P.scribe = True
        else:
            self.scribeL.hide()
            self.scribe.hide()
            self.dxf_gui.show_scribes.hide()
            self.dxf_gui.D2P.scribe = False
        for layer in self.dxf_gui.D2P.layers:
            for path in self.dxf_gui.D2P.sequences[layer]['lead-in']:
                self.dxf_gui.D2P.sequences[layer]['lead-in'][path]['length'] = self.dxf_gui.D2P.lead_length
                self.dxf_gui.D2P.sequences[layer]['lead-in'][path]['angle'] = self.dxf_gui.D2P.lead_angle
                self.dxf_gui.D2P.sequences[layer]['lead-in'][path]['type'] = self.dxf_gui.D2P.lead_type
        if self.dxf_gui.D2P.loaded_file:
            self.dxf_gui.reload()

    def load_preferences(self):
        ''' load values from preferences file '''
        # linter quieting
        units = ''
        precision = ''
        lead_length = 0.0
        small_hole = 0.0
        flattening = 0.0
        gap = 0.0
        # check if preferences have ever been saved
        prefs = self.settings.value('preferences_initialized', False, bool)
        # if not set some sane defaults
        if not prefs:
            title='Units Selection'
            message='Should metric be saved as the default units?'
            response = QMessageBox.question(
                self,
                title,
                message,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            match(response):
                case QMessageBox.Yes:
                    units = 'metric'
                    precision = '2'
                    lead_length = 3.0
                    small_hole = 32.0
                    flattening = 0.010
                    gap = 0.010
                case _:
                    units = 'dinosaur'
                    precision = '3'
                    lead_length = 0.12
                    small_hole = 1.25
                    flattening = 0.004
                    gap = 0.004
        # get parameters
        self.units.setCurrentText(self.settings.value('units', units, str))
        self.precision.setCurrentText(self.settings.value('precision', precision, str))
        self.lead_length.setValue(self.settings.value('lead_length', lead_length, float))
        self.lead_angle.setValue(self.settings.value('lead_angle', 45, int))
        self.lead_type.setCurrentText(self.settings.value('lead_type', 'arc', str))
        self.small_hole.setValue(self.settings.value('small_hole', small_hole, float))
        self.flattening.setValue(self.settings.value('flattening', flattening, float))
        self.gap.setValue(self.settings.value('gap', gap, float))
        self.scribe_enable.setChecked(self.settings.value('scribe_enable', False, bool))
        self.material_file = self.settings.value('material_file', '', str)
        x, y, w, h = self.settings.value('geometry', '', str).split()
        self.setGeometry(int(x), int(y), int(w), int(h))
        # get colors
        self.canvas.setText(self.settings.value('canvas_color', '#9a9a9a', str))
        self.rapid.setText(self.settings.value('rapid_color', '#bebebe', str))
        self.internal.setText(self.settings.value('internal_color', '#00dc00', str))
        self.external.setText(self.settings.value('external_color', '#dc0000', str))
        self.spot.setText(self.settings.value('spot_color', '#0000dc', str))
        self.scribe.setText(self.settings.value('scribe_color', '#dc00dc', str))
        self.shape.setText(self.settings.value('shape_color', '#5d5d5d', str))
        self.leadin.setText(self.settings.value('leadin_color', '#3c70f7', str))
        self.invalid.setText(self.settings.value('canvas_color', '#ffff00', str))
        # set color button colors
        self.canvas.setStyleSheet(f"background-color: {self.canvas.text()}")
        self.rapid.setStyleSheet(f"background-color: {self.rapid.text()}")
        self.internal.setStyleSheet(f"background-color: {self.internal.text()}")
        self.external.setStyleSheet(f"background-color: {self.external.text()}")
        self.spot.setStyleSheet(f"background-color: {self.spot.text()}")
        self.scribe.setStyleSheet(f"background-color: {self.scribe.text()}")
        self.shape.setStyleSheet(f"background-color: {self.shape.text()}")
        self.leadin.setStyleSheet(f"background-color: {self.leadin.text()}")
        self.invalid.setStyleSheet(f"background-color: {self.invalid.text()}")
        # first ever save
        if not prefs:
            self.settings.setValue('preferences_initialized', True)
            self.save_preferences()

    def save_preferences(self):
        ''' save standalone.py variables to preferences file '''
        self.settings.setValue('units', self.units.currentText())
        self.settings.setValue('precision', self.precision.currentText())
        self.settings.setValue('lead_length', self.lead_length.value())
        self.settings.setValue('lead_angle', self.lead_angle.value())
        self.settings.setValue('lead_type', self.lead_type.currentText())
        self.settings.setValue('small_hole', self.small_hole.value())
        self.settings.setValue('scribe_enable', self.scribe_enable.isChecked())
        self.settings.setValue('flattening', self.flattening.value())
        self.settings.setValue('gap', self.gap.value())
        self.settings.setValue('canvas', self.canvas.text())
        self.settings.setValue('rapid', self.rapid.text())
        self.settings.setValue('internal', self.internal.text())
        self.settings.setValue('external', self.external.text())
        self.settings.setValue('spot', self.spot.text())
        self.settings.setValue('scribe', self.scribe.text())
        self.settings.setValue('shape', self.shape.text())
        self.settings.setValue('leadin', self.leadin.text())
        self.settings.setValue('invalid', self.invalid.text())
        self.settings.setValue('material_file', self.material_file)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    app.setStyleSheet("""
        QCheckBox::indicator {
            background-color: #800000;
            border-radius: 4px;
        }
        QCheckBox::indicator:checked {
            background-color: #008000;
        }
        QComboBox QAbstractItemView {
            selection-background-color: #808080;
            selection-color: black;
        }
        QGroupBox {
            border: 0px;
            margin-top: 20px;
            font-weight: bold;
        }
        QGroupBox::title {
            padding-top: -36px;
        }
        QMenu::item:selected {
            background-color: #808080;
        }
        QSpinBox, QDoubleSpinBox {
            border: 1px solid #808080;
            border-radius: 4px;
            padding: 2px;
            qproperty-alignment: AlignRight;
        }
        QSpinBox::up-button, QSpinBox::down-button,
        QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
            width: 0;
            height: 0;
            border: 0;
        }
        QWidget {
            background-color: #A9A9A9
        }
    """)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
