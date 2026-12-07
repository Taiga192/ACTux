import json
import os
import signal
import subprocess
from typing import NamedTuple

from PySide6.QtCore import QFileSystemWatcher, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from common import (
    OVERLAYS_FILE,
    allow_origin,
    host_pid,
    origin_of,
    overlays_pid,
    read_json,
    wait_until_gone,
    write_json,
)
from pages.cactbot import CACTBOT
from paths import APP, LOGS, ROOT, STATE
from widgets import heading, hint

OVERLAY_DEFAULTS = {
    'name': '',
    'url': '',
    'x': 40,
    'y': 40,
    'w': 500,
    'h': 300,
    'opacity': 1.0,
    'zoom': 1.0,
    'clickthrough': True,
    'enabled': True,
}


class Preset(NamedTuple):
    group: str
    label: str
    name: str
    url: str
    width: object
    height: object
    note: str = ''


PRESETS = [
    Preset('cactbot', 'raidboss: timeline + callouts', 'cactbot', CACTBOT + 'raidboss/raidboss.html?alerts=1&timeline=1&{modern}', 1100, 300),
    Preset('cactbot', 'raidboss: callouts only', 'cactbot alerts', CACTBOT + 'raidboss/raidboss.html?alerts=1&timeline=0&{modern}', 1100, 300),
    Preset('cactbot', 'raidboss: timeline only', 'cactbot timeline', CACTBOT + 'raidboss/raidboss.html?alerts=0&timeline=1&{modern}', 400, 300),
    Preset('cactbot', 'oopsyraidsy (mistakes)', 'oopsy', CACTBOT + 'oopsyraidsy/oopsyraidsy.html?{modern}', 500, 250),
    Preset('cactbot', 'oopsyraidsy summary', 'oopsy summary', CACTBOT + 'oopsyraidsy/oopsy_summary.html?{modern}', 500, 400),
    Preset(
        'cactbot',
        'jobs (buffs, procs, gauges)',
        'cactbot jobs',
        CACTBOT + 'jobs/jobs.html?{modern}',
        600,
        300,
        "cactbot's job details (jobDetail) are not provided yet, so parts stay empty",
    ),
    Preset('cactbot', 'radar (hunt marks)', 'radar', CACTBOT + 'radar/radar.html?{modern}', 300, 300),
    Preset('cactbot', 'eureka / Bozja tracker', 'eureka', CACTBOT + 'eureka/eureka.html?{modern}', 400, 400),
    Preset('cactbot', 'pull counter', 'pull counter', CACTBOT + 'pullcounter/pullcounter.html?{modern}', 200, 60),
    Preset('cactbot', 'DPS: xephero', 'xephero', CACTBOT + 'dps/xephero/xephero-cactbot.html?{modern}', 600, 300),
    Preset('cactbot', 'DPS: rdmty', 'rdmty', CACTBOT + 'dps/rdmty/dps.html?{modern}', 600, 300),
    Preset('cactbot', 'test (shows what the overlay receives)', 'cactbot test', CACTBOT + 'test/test.html?{modern}', 400, 400),
    Preset('DPS meter', 'mopimopi (IINACT proxy)', 'mopimopi', 'http://proxy.iinact.com/overlay/mopimopi/?{legacy}', 520, 320),
    Preset('DPS meter', 'MopiMopi', 'MopiMopi', 'https://haeruhaeru.github.io/mopimopi/?{legacy}', 600, 500),
    Preset('DPS meter', 'Kagerou', 'Kagerou', 'http://kagerou.hibiya.moe/overlay/?{legacy}', 500, 300),
    Preset('DPS meter', 'Ember Overlay', 'Ember', 'https://goldenchrysus.github.io/ffxiv/ember-overlay/?{modern}', 600, 400),
    Preset('DPS meter', 'Horizoverlay', 'Horizoverlay', 'https://bsides.github.io/horizoverlay/?{legacy}', '90%', 300),
    Preset('DPS meter', 'Ikegami', 'Ikegami', 'https://idyllshi.re/ikegami/?{legacy}', '90%', 500),
    Preset('DPS meter', 'Skyline', 'Skyline', 'https://skyline.dsrkafuu.net/?{legacy}', '90%', 500),
    Preset('DPS meter', 'Kagami', 'Kagami', 'https://sgosiaco.github.io/kagami/?{modern}', 800, 400),
    Preset('DPS meter', 'Glass', 'Glass', 'https://piousvenom.github.io/ffxiv-glass-overlay/?{modern}', 675, 430),
    Preset('DPS meter', 'Basic RainbowMage (miniparse)', 'miniparse', '{local}/miniparse.html?{modern}', 700, 300),
    Preset('Other', 'Ember Spell Timers', 'Ember spells', 'https://goldenchrysus.github.io/ffxiv/ember-overlay/?mode=spells&{modern}', 300, 400),
    Preset('Other', 'SkillDisplay', 'SkillDisplay', 'https://rawrington.github.io/SkillDisplay/?{legacy}', 800, 300),
    Preset('Other', 'Klondike', 'Klondike', 'https://kalilistic.github.io/klondike/?{modern}', 200, 290),
    Preset('Other', 'NextUI (full UI replacement)', 'NextUI', 'https://kaminaris.github.io/Next-UI/?{modern}', '100%', '100%'),
    Preset('Other', 'Deep Dungeon Overlay', 'Deep Dungeon', 'https://iamlokken.github.io/DeepDungeonOverlay/overlay/?{modern}', 300, 650),
    Preset('Other', 'Deep Dungeon Target Info', 'DD target', 'https://iamlokken.github.io/DeepDungeonOverlay/overlay/targetinfo/?{modern}', 500, 70),
    Preset('Other', 'Relic Tracker', 'Relic Tracker', 'https://darknesskxiv.github.io/ffxiv-relique/?{modern}', 500, 700),
    Preset('Enmity / target', 'Enmity (relative values)', 'Enmity', '{local}/enmity/enmity_relative.html?{modern}', 300, 400),
    Preset('Enmity / target', 'Enmity (absolute values)', 'Enmity abs', '{local}/enmity/enmity_absolute.html?{modern}', 300, 400),
    Preset('Enmity / target', 'Enmity (aggro list)', 'Aggro list', '{local}/enmity/aggrolist.html?{modern}', 300, 400),
    Preset('Enmity / target', 'Target bar', 'Target bar', '{local}/targetbars/target.html?{modern}', 500, 600),
    Preset('Enmity / target', 'Focus target bar', 'Focus target', '{local}/targetbars/focus_target.html?{modern}', 500, 600),
    Preset('Enmity / target', 'Hover target bar', 'Hover target', '{local}/targetbars/hover_target.html?{modern}', 500, 600),
    Preset('Enmity / target', 'Target of target bar', 'Target of target', '{local}/targetbars/target_of_target.html?{modern}', 500, 600),
    Preset('', 'Custom URL', 'overlay', '', 500, 300),
]


def preset_url(template, port):
    return template.format(
        modern=f'OVERLAY_WS=ws://127.0.0.1:{port}/ws',
        legacy=f'HOST_PORT=ws://127.0.0.1:{port}/',
        local='file://' + ROOT + '/web/overlayplugin',
    )


class Preview(QWidget):
    moved = Signal(int, QRect)
    picked = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 180)
        self.setMouseTracking(True)
        self.screen_size = QSize(2560, 1440)
        self.boxes = []
        self.selected = -1
        self.drag = None

    def set_boxes(self, screen_size, boxes, selected):
        self.screen_size = screen_size
        self.boxes = boxes
        self.selected = selected
        self.update()

    def scale_and_offset(self):
        margin = 8
        scale = min(
            (self.width() - 2 * margin) / self.screen_size.width(),
            (self.height() - 2 * margin) / self.screen_size.height(),
        )
        offset = QPoint(
            int((self.width() - self.screen_size.width() * scale) / 2),
            int((self.height() - self.screen_size.height() * scale) / 2),
        )
        return scale, offset

    def to_view(self, rect):
        scale, offset = self.scale_and_offset()
        return QRect(
            offset.x() + int(rect.x() * scale),
            offset.y() + int(rect.y() * scale),
            max(4, int(rect.width() * scale)),
            max(4, int(rect.height() * scale)),
        )

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        palette = self.palette()
        scale, offset = self.scale_and_offset()
        screen = QRect(
            offset.x(), offset.y(), int(self.screen_size.width() * scale), int(self.screen_size.height() * scale)
        )
        painter.fillRect(screen, palette.color(QPalette.Base).darker(115))
        painter.setPen(QPen(palette.color(QPalette.Mid), 1))
        painter.drawRect(screen)

        for index, name, rect, shown in self.boxes:
            box = self.to_view(rect)
            selected = index == self.selected
            color = palette.color(QPalette.Highlight) if selected else palette.color(QPalette.Text)
            fill = QColor(color)
            fill.setAlpha(90 if selected else (40 if shown else 15))
            painter.fillRect(box, fill)
            pen = QPen(color, 2 if selected else 1)
            pen.setStyle(Qt.SolidLine if shown else Qt.DashLine)
            painter.setPen(pen)
            painter.drawRect(box)
            label = name if shown else name + ' (hidden)'
            painter.drawText(box.adjusted(4, 2, -4, -2), Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, label)
            if selected:
                painter.fillRect(QRect(box.right() - 7, box.bottom() - 7, 8, 8), color)

    def hit(self, position):
        for index, _, rect, _ in reversed(self.boxes):
            box = self.to_view(rect)
            corner = QRect(box.right() - 10, box.bottom() - 10, 14, 14)
            if index == self.selected and corner.contains(position):
                return index, 'size', rect
        for index, _, rect, _ in reversed(self.boxes):
            if self.to_view(rect).contains(position):
                return index, 'move', rect
        return None

    def mousePressEvent(self, event):
        position = event.position().toPoint()
        found = self.hit(position)
        if not found:
            return
        index, mode, rect = found
        self.drag = (index, mode, QRect(rect), position)
        self.selected = index
        self.picked.emit(index)
        self.update()

    def mouseMoveEvent(self, event):
        position = event.position().toPoint()
        if not self.drag:
            found = self.hit(position)
            if found and found[1] == 'size':
                self.setCursor(Qt.SizeFDiagCursor)
            elif found:
                self.setCursor(Qt.OpenHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)
            return

        index, mode, start, pressed_at = self.drag
        scale, _ = self.scale_and_offset()
        dx = (position.x() - pressed_at.x()) / scale
        dy = (position.y() - pressed_at.y()) / scale
        screen_width, screen_height = self.screen_size.width(), self.screen_size.height()
        if mode == 'move':
            x = min(max(0, start.x() + dx), screen_width - start.width())
            y = min(max(0, start.y() + dy), screen_height - start.height())
            rect = QRect(int(x), int(y), start.width(), start.height())
        else:
            width = min(max(80, start.width() + dx), screen_width - start.x())
            height = min(max(40, start.height() + dy), screen_height - start.y())
            rect = QRect(start.x(), start.y(), int(width), int(height))
        self.moved.emit(index, rect)

    def mouseReleaseEvent(self, _):
        self.drag = None


class OverlaysPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.loading = False
        self.config = read_json(OVERLAYS_FILE, {'screen': '', 'overlays': []})
        self.written = None
        self.save_timer = QTimer(self, singleShot=True, interval=150, timeout=self.save)

        layout = QVBoxLayout(self)
        layout.addWidget(heading('Overlays'))
        layout.addLayout(self.build_top_row())
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        body.addWidget(self.build_list_column())
        form_column = QVBoxLayout()
        body.addLayout(form_column, 1)
        form_column.addLayout(self.build_form())
        self.preview = Preview()
        self.preview.moved.connect(self.preview_moved)
        self.preview.picked.connect(self.overlay_list.setCurrentRow)
        form_column.addWidget(self.preview, 1)
        form_column.addWidget(
            hint(
                'Changes apply right away. Drag a box above to move it on that monitor, '
                'or turn on "Move/resize in game" and drag the overlay itself.'
            )
        )

        self.watcher = QFileSystemWatcher([STATE], self)
        self.watcher.directoryChanged.connect(self.changed_on_disk)
        self.refresh()
        self.status()

    def build_top_row(self):
        row = QHBoxLayout()
        self.state_label = QLabel()
        self.hide_unfocused = QCheckBox("Hide when the game isn't focused")
        self.hide_unfocused.setToolTip(
            'KDE Plasma: overlays disappear when another window is active '
            '(they stay while this settings window or move/resize mode is active). Other desktops: always visible.'
        )
        self.hide_unfocused.toggled.connect(self.set_hide_unfocused)
        self.editing = QCheckBox('Move/resize in game')
        self.editing.setToolTip(
            'Shows blue boxes on the overlays: drag them, corner to resize. Same as ./overlays.py edit'
        )
        self.editing.toggled.connect(self.set_editing)
        self.restart_button = QPushButton('Start overlays')
        self.restart_button.clicked.connect(self.restart_overlays)
        row.addWidget(self.state_label, 1)
        row.addWidget(self.hide_unfocused)
        row.addWidget(self.editing)
        row.addWidget(self.restart_button)
        return row

    def build_list_column(self):
        column = QVBoxLayout()
        self.overlay_list = QListWidget()
        self.overlay_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.overlay_list.currentRowChanged.connect(self.show_row)
        self.overlay_list.model().rowsMoved.connect(self.reordered)
        self.overlay_list.itemChanged.connect(self.check_changed)
        column.addWidget(self.overlay_list, 1)

        self.preset = QComboBox()
        self.preset.setMaxVisibleItems(30)
        group = None
        for index, preset in enumerate(PRESETS):
            if preset.group != group:
                group = preset.group
                if self.preset.count():
                    self.preset.insertSeparator(self.preset.count())
                if group:
                    self.preset.addItem(group)
                    self.preset.model().item(self.preset.count() - 1).setEnabled(False)
            label = ('    ' if group else '') + preset.label + ('  (limited)' if preset.note else '')
            self.preset.addItem(label, index)
            if preset.note:
                self.preset.setItemData(self.preset.count() - 1, preset.note, Qt.ToolTipRole)
        self.preset.setCurrentIndex(self.preset.findData(0))
        column.addWidget(self.preset)
        self.preset_note = hint('')
        column.addWidget(self.preset_note)
        self.preset.currentIndexChanged.connect(self.preset_changed)

        buttons = QHBoxLayout()
        for label, action in (('Add', self.add), ('Duplicate', self.duplicate), ('Remove', self.remove)):
            button = QPushButton(label)
            button.clicked.connect(action)
            buttons.addWidget(button)
        column.addLayout(buttons)

        container = QWidget()
        container.setLayout(column)
        container.setMaximumWidth(300)
        return container

    def build_form(self):
        form = QFormLayout()
        self.name = QLineEdit()
        self.name.editingFinished.connect(self.rename)
        form.addRow('Name', self.name)
        self.url = QLineEdit()
        self.url.editingFinished.connect(self.url_changed)
        form.addRow('URL', self.url)

        screens = QGuiApplication.screens()
        self.screen_choice = QComboBox()
        self.screen_choice.addItem('Same as default', '')
        for screen in screens:
            size = screen.geometry()
            self.screen_choice.addItem(f'{screen.name()}  ({size.width()}x{size.height()})', screen.name())
        self.screen_choice.currentIndexChanged.connect(lambda: self.set('screen', self.screen_choice.currentData()))
        form.addRow('Monitor', self.screen_choice)
        self.default_screen = QComboBox()
        self.default_screen.addItem('Primary monitor', '')
        for screen in screens:
            self.default_screen.addItem(screen.name(), screen.name())
        self.default_screen.currentIndexChanged.connect(self.set_default_screen)
        form.addRow('Default monitor', self.default_screen)

        grid = QGridLayout()
        self.geometry_boxes = {}
        for index, (key, label) in enumerate((('x', 'X'), ('y', 'Y'), ('w', 'Width'), ('h', 'Height'))):
            box = QSpinBox()
            box.setRange(0 if key in 'xy' else 40, 10000)
            box.setSuffix(' px')
            box.valueChanged.connect(lambda value, key=key: self.set(key, value))
            self.geometry_boxes[key] = box
            row, column = index // 2, (index % 2) * 2
            grid.addWidget(QLabel(label), row, column)
            grid.addWidget(box, row, column + 1)
        form.addRow('Position', grid)

        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(10, 100)
        self.opacity_label = QLabel()
        self.opacity.valueChanged.connect(self.opacity_changed)
        opacity_row = QHBoxLayout()
        opacity_row.addWidget(self.opacity, 1)
        opacity_row.addWidget(self.opacity_label)
        form.addRow('Opacity', opacity_row)

        self.zoom = QDoubleSpinBox()
        self.zoom.setRange(0.25, 4)
        self.zoom.setSingleStep(0.05)
        self.zoom.setSuffix('x')
        self.zoom.valueChanged.connect(lambda value: self.set('zoom', round(value, 2)))
        form.addRow('Zoom', self.zoom)
        self.clickthrough = QCheckBox('Click-through (mouse goes to the game)')
        self.clickthrough.toggled.connect(lambda value: self.set('clickthrough', value))
        form.addRow('', self.clickthrough)
        self.enabled = QCheckBox('Show this overlay')
        self.enabled.toggled.connect(lambda value: self.set('enabled', value))
        form.addRow('', self.enabled)

        self.form_widgets = [
            self.name,
            self.url,
            self.screen_choice,
            *self.geometry_boxes.values(),
            self.opacity,
            self.zoom,
            self.clickthrough,
            self.enabled,
        ]
        return form

    def overlays(self):
        return self.config.setdefault('overlays', [])

    def current(self):
        row = self.overlay_list.currentRow()
        return self.overlays()[row] if 0 <= row < len(self.overlays()) else None

    def refresh(self, select=None):
        self.loading = True
        row = self.overlay_list.currentRow() if select is None else select
        self.overlay_list.clear()
        for overlay in self.overlays():
            item = QListWidgetItem(overlay.get('name', '?'))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if overlay.get('enabled', True) else Qt.Unchecked)
            self.overlay_list.addItem(item)
        self.default_screen.setCurrentIndex(max(0, self.default_screen.findData(self.config.get('screen', ''))))
        self.editing.setChecked(bool(self.config.get('editing')))
        self.hide_unfocused.setChecked(self.config.get('hideUnfocused', True))
        self.loading = False
        self.overlay_list.setCurrentRow(min(max(row, 0), len(self.overlays()) - 1))
        self.show_row(self.overlay_list.currentRow())

    def show_row(self, _row):
        overlay = self.current()
        self.loading = True
        for widget in self.form_widgets:
            widget.setEnabled(overlay is not None)
        if overlay:
            overlay = {**OVERLAY_DEFAULTS, **overlay}
            self.name.setText(overlay['name'])
            self.url.setText(overlay['url'])
            self.url.setCursorPosition(0)
            index = self.screen_choice.findData(overlay.get('screen', ''))
            self.screen_choice.setCurrentIndex(index if index >= 0 else 0)
            for key, box in self.geometry_boxes.items():
                box.setValue(int(overlay[key]))
            self.opacity.setValue(int(round(overlay['opacity'] * 100)))
            self.opacity_label.setText(f'{self.opacity.value()}%')
            self.zoom.setValue(overlay['zoom'])
            self.clickthrough.setChecked(overlay['clickthrough'])
            self.enabled.setChecked(overlay['enabled'])
        self.loading = False
        self.draw_preview()

    def screen_of(self, overlay):
        name = (overlay or {}).get('screen') or self.config.get('screen', '')
        screens = QGuiApplication.screens()
        return next((screen for screen in screens if screen.name() == name), QGuiApplication.primaryScreen())

    def draw_preview(self):
        screen = self.screen_of(self.current())
        boxes = []
        for index, overlay in enumerate(self.overlays()):
            if self.screen_of(overlay).name() != screen.name():
                continue
            rect = QRect(
                int(overlay.get('x', 0)),
                int(overlay.get('y', 0)),
                int(overlay.get('w', 400)),
                int(overlay.get('h', 300)),
            )
            boxes.append((index, overlay.get('name', '?'), rect, overlay.get('enabled', True)))
        self.preview.set_boxes(screen.geometry().size(), boxes, self.overlay_list.currentRow())

    def set(self, key, value):
        overlay = self.current()
        if self.loading or overlay is None or overlay.get(key) == value:
            return
        overlay[key] = value
        if key == 'enabled':
            self.loading = True
            self.overlay_list.currentItem().setCheckState(Qt.Checked if value else Qt.Unchecked)
            self.loading = False
        self.draw_preview()
        self.save_timer.start()

    def opacity_changed(self, value):
        self.opacity_label.setText(f'{value}%')
        self.set('opacity', round(value / 100, 2))

    def preset_changed(self):
        index = self.preset.currentData()
        self.preset_note.setText(PRESETS[index].note if index is not None else '')

    def check_changed(self, item):
        if self.loading:
            return
        row = self.overlay_list.row(item)
        if not 0 <= row < len(self.overlays()):
            return
        self.overlays()[row]['enabled'] = item.checkState() == Qt.Checked
        if row == self.overlay_list.currentRow():
            self.show_row(row)
        self.draw_preview()
        self.save_timer.start()

    def preview_moved(self, index, rect):
        self.overlays()[index].update(x=rect.x(), y=rect.y(), w=rect.width(), h=rect.height())
        if index == self.overlay_list.currentRow():
            self.loading = True
            for key, value in zip('xywh', (rect.x(), rect.y(), rect.width(), rect.height())):
                self.geometry_boxes[key].setValue(value)
            self.loading = False
        self.draw_preview()
        if not self.save_timer.isActive():
            self.save_timer.start(100)

    def rename(self):
        overlay = self.current()
        name = self.name.text().strip()
        if self.loading or overlay is None or name == overlay['name']:
            return
        if not name or any(other is not overlay and other['name'] == name for other in self.overlays()):
            QMessageBox.warning(self, 'Name', 'Every overlay needs its own name.')
            self.name.setText(overlay['name'])
            return
        overlay['name'] = name
        self.overlay_list.currentItem().setText(name)
        self.draw_preview()
        self.save_timer.start()

    def set_default_screen(self):
        if self.loading:
            return
        self.config['screen'] = self.default_screen.currentData()
        self.draw_preview()
        self.save_timer.start()

    def reordered(self, *_):
        names = [self.overlay_list.item(row).text() for row in range(self.overlay_list.count())]
        by_name = {overlay['name']: overlay for overlay in self.overlays()}
        self.config['overlays'] = [by_name[name] for name in names if name in by_name]
        self.save_timer.start()

    def unique_name(self, base):
        taken = {overlay['name'] for overlay in self.overlays()}
        name, counter = base, 2
        while name in taken:
            name = f'{base} {counter}'
            counter += 1
        return name

    def add(self):
        index = self.preset.currentData()
        if index is None:
            return
        preset = PRESETS[index]
        port = self.main_window.settings.get('port', 10601)
        screen = self.screen_of(self.current()).geometry()

        def pixels(value, full):
            return int(full * int(value[:-1]) / 100) if isinstance(value, str) else value

        width = pixels(preset.width, screen.width())
        height = pixels(preset.height, screen.height())
        if (width, height) == (screen.width(), screen.height()):
            x, y = 0, 0
        else:
            x, y = min(40, screen.width() - width), min(40, screen.height() - height)
        overlay = {
            **OVERLAY_DEFAULTS,
            'name': self.unique_name(preset.name),
            'url': preset_url(preset.url, port),
            'w': width,
            'h': height,
            'x': max(0, x),
            'y': max(0, y),
        }
        if self.current() and self.current().get('screen'):
            overlay['screen'] = self.current()['screen']
        if preset.url:
            allow_origin(overlay['url'])
        self.overlays().append(overlay)
        self.refresh(len(self.overlays()) - 1)
        self.save()
        if not preset.url:
            self.url.setFocus()

    def url_changed(self):
        url = self.url.text().strip()
        if self.loading or self.current() is None or url == self.current().get('url'):
            return
        if allow_origin(url):
            self.preset_note.setText(f'Allowed {origin_of(url)} to connect.')
        self.set('url', url)

    def duplicate(self):
        overlay = self.current()
        if not overlay:
            return
        copy = {
            **overlay,
            'name': self.unique_name(overlay['name']),
            'x': overlay.get('x', 0) + 30,
            'y': overlay.get('y', 0) + 30,
        }
        self.overlays().append(copy)
        self.refresh(len(self.overlays()) - 1)
        self.save()

    def remove(self):
        overlay = self.current()
        if not overlay:
            return
        if QMessageBox.question(self, 'Remove overlay', f'Remove "{overlay["name"]}"?') == QMessageBox.Yes:
            self.overlays().remove(overlay)
            self.refresh()
            self.save()

    def set_hide_unfocused(self, hide):
        if self.loading:
            return
        self.config['hideUnfocused'] = hide
        self.save()

    def set_editing(self, editing):
        if self.loading:
            return
        self.config['editing'] = editing
        self.save()

    def save(self):
        self.save_timer.stop()
        self.written = write_json(OVERLAYS_FILE, self.config)

    def changed_on_disk(self, *_):
        try:
            text = open(OVERLAYS_FILE).read()
        except OSError:
            return
        if text == self.written or self.save_timer.isActive():
            return
        try:
            config = json.loads(text)
        except ValueError:
            return
        self.config = config
        self.written = text
        self.refresh()

    def status(self):
        pid = overlays_pid()
        self.restart_button.setText('Restart overlays' if pid else 'Start overlays')
        self.editing.setEnabled(bool(pid))
        self.state_label.setText(f'Overlay windows are running (pid {pid}).' if pid else 'Overlay windows are not running.')

    def restart_overlays(self):
        pid = overlays_pid()
        if pid:
            os.kill(pid, signal.SIGTERM)
            wait_until_gone(overlays_pid)
        environment = dict(os.environ)
        host = host_pid()
        if host:
            environment['ACT_HOST_PID'] = str(host)
        os.makedirs(LOGS, exist_ok=True)
        subprocess.Popen(
            [APP + '/overlays.py'],
            cwd=ROOT,
            env=environment,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=open(LOGS + '/overlays.log', 'w'),
            stderr=subprocess.STDOUT,
        )
        QTimer.singleShot(1500, self.status)
