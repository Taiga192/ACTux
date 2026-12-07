#!/usr/bin/python3
import html
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from typing import NamedTuple
from urllib.parse import urlsplit
from xml.etree import ElementTree

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import gamepath
import notifications
import restart
import triggers
from PySide6.QtCore import (
    QCoreApplication,
    QFileSystemWatcher,
    QPoint,
    QProcess,
    QProcessEnvironment,
    QRect,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QPainter, QPalette, QPen, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

ROOT = os.path.dirname(os.path.realpath(__file__))
STATE = ROOT + '/state'
LOGS = ROOT + '/logs'
OVERLAYS_FILE = STATE + '/overlays.json'
SETTINGS_FILE = STATE + '/settings.json'
ORIGINS_FILE = STATE + '/allowed-origins.txt'
PID_FILE = STATE + '/settings.pid'
HOST_LOG = LOGS + '/host.log'
HISTORY_FILE = LOGS + '/encounters.jsonl'
APP_NAME = 'ACTux'
CACTBOT = 'https://overlayplugin.github.io/cactbot/ui/'
REPOSITORY_LIST = 'https://raw.githubusercontent.com/paissaheavyindustries/Triggernometry/master/Repositories/manifest.xml'

DEFAULTS = {
    'audio': {'sink': '', 'volume': 100, 'mute': False},
    'tts': {'engine': 'google', 'lang': 'en', 'speed': 1.0, 'voice': '', 'piperModel': ''},
    'port': 10601,
    'encounterTimeout': 6,
    'recording': True,
    'keepCapturesDays': 0,
    'keepLogsDays': 0,
    'parseFilter': 'party',
    'antiAfk': False,
    'antiAfkSeconds': 120,
    'triggernometry': {'enabled': False},
    'autoUpdate': True,
}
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
LANGUAGES = [
    ('English', 'en'),
    ('English (UK)', 'en-GB'),
    ('English (Australia)', 'en-AU'),
    ('German', 'de'),
    ('French', 'fr'),
    ('Japanese', 'ja'),
]


class Preset(NamedTuple):
    group: str
    label: str
    name: str
    url: str
    width: object
    height: object
    note: str = ''


# Pages under web/overlayplugin come from OverlayPlugin (MIT, see web/overlayplugin/LICENSE.txt).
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

CACTBOT_DARK_CSS = '''
.overlay-header { background-color: #2f4558 !important; border-color: #555 !important; }
.trigger-expansion-header { background-color: #3b3f52 !important; border-color: #555 !important; }
.trigger-file-header { background-color: #4a4232 !important; border-color: #555 !important; }
.timeline-edit-header, .timeline-scroller { background-color: #33363a !important; border-color: #555 !important; }
#butter-bar { background-color: #5c5214 !important; border-color: #555 !important; }
.trigger-set-override-warning { background-color: #4a3d12 !important; color: #ffe08a !important; }
.overlay-header:before, .trigger-expansion-header:before, .trigger-file-header:before, .timeline-edit-header:before { border-top-color: #ccc !important; }
.collapsed .overlay-header:before, .collapsed .trigger-expansion-header:before, .collapsed .trigger-file-header:before,
.collapsed .timeline-edit-header:before { border-top-color: transparent !important; border-left-color: #ccc !important; }
.regex-text { color: #ddd !important; } .sound-text { color: #8ab4ff !important; }
'''


def preset_url(template, port):
    return template.format(
        modern=f'OVERLAY_WS=ws://127.0.0.1:{port}/ws',
        legacy=f'HOST_PORT=ws://127.0.0.1:{port}/',
        local='file://' + ROOT + '/web/overlayplugin',
    )


def origin_of(url):
    parts = urlsplit(url)
    if parts.scheme == 'file':
        return 'file://'
    if parts.scheme in ('http', 'https'):
        return f'{parts.scheme}://{parts.netloc}'
    return None


def allow_origin(url):
    origin = origin_of(url)
    if not origin:
        return False
    if os.path.exists(ORIGINS_FILE):
        lines = open(ORIGINS_FILE).read().splitlines()
    else:
        lines = ['# websites allowed to connect; one per line']
    if origin in (line.strip() for line in lines):
        return False
    with open(ORIGINS_FILE + '.tmp', 'w') as file:
        file.write('\n'.join(lines + [origin]) + '\n')
    os.replace(ORIGINS_FILE + '.tmp', ORIGINS_FILE)
    return True


def read_json(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(data, indent=1)
    with open(path + '.tmp', 'w') as file:
        file.write(text)
    os.replace(path + '.tmp', path)
    return text


def load_settings():
    settings = json.loads(json.dumps(DEFAULTS))
    for key, value in read_json(SETTINGS_FILE, {}).items():
        if isinstance(value, dict) and isinstance(settings.get(key), dict):
            settings[key].update(value)
        else:
            settings[key] = value
    return settings


def processes():
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            yield int(entry), open(f'/proc/{entry}/cmdline', 'rb').read().split(b'\0')
        except OSError:
            pass


def host_pid():
    for pid, arguments in processes():
        if any(a.endswith(b'acthost.dll') for a in arguments) and b'live' in arguments:
            return pid
    return None


def game_running():
    return any(any(a.lower().endswith(b'ffxiv_dx11.exe') for a in arguments) for _, arguments in processes())


def pid_from_file(path, script):
    try:
        pid = int(open(path).read())
        return pid if script.encode() in open(f'/proc/{pid}/cmdline', 'rb').read() else None
    except (OSError, ValueError):
        return None


def overlays_pid():
    return pid_from_file(OVERLAYS_FILE + '.pid', 'overlays.py')


def settings_pid():
    return pid_from_file(PID_FILE, 'settings.py')


def host_answers(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.3):
            return True
    except OSError:
        return False


def start_host():
    subprocess.Popen(
        [ROOT + '/start.sh'],
        cwd=ROOT,
        env={**os.environ, 'ACT_NO_SETTINGS': '1'},
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def log_folder(settings):
    folder = str(settings.get('logFolder') or '').strip()
    return os.path.expanduser(folder) if folder else LOGS


def open_path(path):
    subprocess.Popen(['xdg-open', path])


def audio_sinks():
    try:
        result = subprocess.run(['pactl', '-f', 'json', 'list', 'sinks'], capture_output=True, text=True, timeout=5)
        return [(sink['name'], sink.get('description') or sink['name']) for sink in json.loads(result.stdout)]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def installed(*names):
    folders = os.environ.get('PATH', '').split(':')
    return any(os.access(os.path.join(folder, name), os.X_OK) for name in names for folder in folders)


def app_icon():
    icon = QIcon.fromTheme('applications-games')
    return icon if not icon.isNull() else QApplication.style().standardIcon(QStyle.SP_ComputerIcon)


def hint(text):
    label = QLabel(text)
    label.setWordWrap(True)
    label.setForegroundRole(QPalette.PlaceholderText)
    return label


def heading(text):
    label = QLabel(text)
    font = label.font()
    font.setPointSizeF(font.pointSizeF() * 1.35)
    font.setBold(True)
    label.setFont(font)
    return label


def monospace_log():
    view = QPlainTextEdit()
    view.setReadOnly(True)
    view.setFont(QFont('monospace'))
    return view


def number(value):
    try:
        return float(str(value).rstrip('%').replace(',', ''))
    except ValueError:
        return 0.0


def wait_until_gone(get_pid):
    for _ in range(50):
        if not get_pid():
            break
        time.sleep(0.1)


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
            [ROOT + '/overlays.py'],
            cwd=ROOT,
            env=environment,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=open(LOGS + '/overlays.log', 'w'),
            stderr=subprocess.STDOUT,
        )
        QTimer.singleShot(1500, self.status)


class AudioPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        settings = main_window.settings
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Audio and callouts'))
        form = QFormLayout()
        layout.addLayout(form)

        self.sink = QComboBox()
        self.sink.setMinimumWidth(320)
        refresh = QPushButton('Refresh')
        refresh.clicked.connect(self.load_sinks)
        sink_row = QHBoxLayout()
        sink_row.addWidget(self.sink, 1)
        sink_row.addWidget(refresh)
        form.addRow('Output device', sink_row)
        self.load_sinks()
        self.sink.currentIndexChanged.connect(lambda: main_window.put(('audio', 'sink'), self.sink.currentData()))

        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 130)
        self.volume.setValue(int(settings['audio']['volume']))
        self.volume_label = QLabel(f'{self.volume.value()}%')
        self.volume.valueChanged.connect(self.volume_changed)
        volume_row = QHBoxLayout()
        volume_row.addWidget(self.volume, 1)
        volume_row.addWidget(self.volume_label)
        form.addRow('Volume', volume_row)

        self.mute = QCheckBox('Mute callouts and sounds')
        self.mute.setChecked(settings['audio']['mute'])
        self.mute.toggled.connect(lambda value: main_window.put(('audio', 'mute'), value))
        form.addRow('', self.mute)

        layout.addSpacing(12)
        layout.addWidget(heading('Text to speech'))
        form = QFormLayout()
        layout.addLayout(form)

        self.engine = QComboBox()
        engines = (
            ('google', 'Google (online)', True, ''),
            ('espeak-ng', 'eSpeak NG (offline)', installed('espeak-ng'), ' (not installed: sudo pacman -S espeak-ng)'),
            ('piper', 'Piper (offline)', installed('piper', 'piper-tts'), ' (not installed: piper-tts-bin from the AUR)'),
        )
        for key, label, available, missing in engines:
            self.engine.addItem(label if available else label + missing, key)
            self.engine.model().item(self.engine.count() - 1).setEnabled(available)
        self.engine.setCurrentIndex(max(0, self.engine.findData(settings['tts']['engine'])))
        self.engine.currentIndexChanged.connect(self.engine_changed)
        form.addRow('Engine', self.engine)

        self.language = QComboBox()
        for label, code in LANGUAGES:
            self.language.addItem(label, code)
        self.language.setCurrentIndex(max(0, self.language.findData(settings['tts']['lang'])))
        self.language.currentIndexChanged.connect(
            lambda: main_window.put(('tts', 'lang'), self.language.currentData())
        )
        form.addRow('Language', self.language)

        self.voice = QLineEdit(settings['tts']['voice'])
        self.voice.setPlaceholderText('eSpeak voice, e.g. en-us (empty = language)')
        self.voice.editingFinished.connect(lambda: main_window.put(('tts', 'voice'), self.voice.text().strip()))
        form.addRow('Voice', self.voice)

        self.piper_model = QLineEdit(settings['tts']['piperModel'])
        self.piper_model.setPlaceholderText('/path/to/voice.onnx')
        self.piper_model.editingFinished.connect(
            lambda: main_window.put(('tts', 'piperModel'), self.piper_model.text().strip())
        )
        form.addRow('Piper voice model', self.piper_model)

        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.5, 2.5)
        self.speed.setSingleStep(0.05)
        self.speed.setSuffix('x')
        self.speed.setValue(float(settings['tts']['speed']))
        self.speed.valueChanged.connect(lambda value: main_window.put(('tts', 'speed'), round(value, 2)))
        form.addRow('Speed', self.speed)

        self.test_text = QLineEdit('Tankbuster on you')
        test = QPushButton('Test')
        test.clicked.connect(self.test)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test_text, 1)
        test_row.addWidget(test)
        form.addRow('Test', test_row)

        self.message = hint('')
        layout.addWidget(self.message)
        self.update_engine_fields()
        layout.addStretch(1)
        layout.addWidget(
            hint(
                'Callouts from cactbot (set its alert output to "TTS only" or "text and TTS") play here. '
                'Changes apply right away. Sounds played by the overlay pages themselves use the output device '
                'after "Restart overlays".'
            )
        )

    def load_sinks(self):
        current = self.main_window.settings['audio']['sink']
        self.sink.blockSignals(True)
        self.sink.clear()
        self.sink.addItem('System default', '')
        for name, description in audio_sinks():
            self.sink.addItem(description, name)
        index = self.sink.findData(current)
        if index < 0 and current:
            self.sink.addItem(f'{current} (not found)', current)
            index = self.sink.count() - 1
        self.sink.setCurrentIndex(max(0, index))
        self.sink.blockSignals(False)

    def volume_changed(self, value):
        self.volume_label.setText(f'{value}%')
        self.main_window.put(('audio', 'volume'), value)

    def engine_changed(self):
        self.main_window.put(('tts', 'engine'), self.engine.currentData())
        self.update_engine_fields()

    def update_engine_fields(self):
        engine = self.engine.currentData()
        self.voice.setEnabled(engine == 'espeak-ng')
        self.piper_model.setEnabled(engine == 'piper')
        self.language.setEnabled(engine != 'piper')
        if engine == 'google':
            self.message.setText('Google: each new callout text is sent to Google once, then played from state/tts-cache.')
        else:
            self.message.setText('')

    def test(self):
        self.main_window.flush()
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.MergedChannels)

        def finished(code, _):
            if code == 0:
                self.message.setText('Test played.')
            else:
                output = bytes(process.readAll()).decode(errors='replace').strip()
                self.message.setText('Test failed: ' + output[-300:])

        process.finished.connect(finished)
        process.start('python3', ['-I', ROOT + '/tts.py', '--', self.test_text.text()])
        self.message.setText('Playing…')


class ConnectionPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Connection'))
        form = QFormLayout()
        layout.addLayout(form)

        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(int(main_window.settings['port']))
        self.port.editingFinished.connect(self.port_changed)
        form.addRow('WebSocket port', self.port)
        form.addRow(
            '',
            hint(
                'IINACT uses 10501, so the default here is 10601. Changing it also updates the overlay URLs. '
                'Applies when the host starts.'
            ),
        )

        layout.addSpacing(12)
        layout.addWidget(
            QLabel(
                'Websites allowed to connect (one per line). Pages on 127.0.0.1 / localhost are always allowed. '
                'Adding an overlay adds its website here.'
            )
        )
        self.origins = QPlainTextEdit()
        self.origins.setPlainText(open(ORIGINS_FILE).read() if os.path.exists(ORIGINS_FILE) else '')
        layout.addWidget(self.origins, 1)

        save = QPushButton('Save list')
        save.clicked.connect(self.save_origins)
        self.message = hint('')
        row = QHBoxLayout()
        row.addWidget(self.message, 1)
        row.addWidget(save)
        layout.addLayout(row)

    def port_changed(self):
        old, new = int(self.main_window.settings['port']), self.port.value()
        if old == new:
            return
        self.main_window.put(('port',), new)
        overlays_page = self.main_window.pages['Overlays']
        changed = 0
        for overlay in overlays_page.overlays():
            url = overlay.get('url', '')
            url = url.replace(f'127.0.0.1:{old}', f'127.0.0.1:{new}').replace(f'localhost:{old}', f'localhost:{new}')
            if url != overlay.get('url'):
                overlay['url'] = url
                changed += 1
        if changed:
            overlays_page.save()
            overlays_page.show_row(overlays_page.overlay_list.currentRow())
        self.message.setText(f'Port saved, {changed} overlay URL(s) updated. Restart the host to use it.')

    def showEvent(self, event):
        if os.path.exists(ORIGINS_FILE):
            self.origins.setPlainText(open(ORIGINS_FILE).read())
        super().showEvent(event)

    def save_origins(self):
        text = self.origins.toPlainText().strip() + '\n'
        with open(ORIGINS_FILE + '.tmp', 'w') as file:
            file.write(text)
        os.replace(ORIGINS_FILE + '.tmp', ORIGINS_FILE)
        self.message.setText('Saved. The host picks it up right away.')


class ParserPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        settings = main_window.settings
        put = main_window.put
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Parser and logs'))
        form = QFormLayout()
        layout.addLayout(form)

        self.source = QComboBox()
        self.source.addItem('Deucalion, network as backup (works any time)', 'auto')
        self.source.addItem('Network capture only (no injection, start before login)', 'network')
        self.source.setCurrentIndex(max(0, self.source.findData(settings.get('source', 'auto'))))
        self.source.currentIndexChanged.connect(lambda: put(('source',), self.source.currentData()))
        form.addRow('Packet source', self.source)
        form.addRow(
            '',
            hint(
                'Deucalion (ff14wed/deucalion, the same thing ACT uses) is loaded into the game and hands over '
                'packets the game already decoded, so the host can start or restart in the middle of a session. '
                'Without it, the host has to run before you log in.'
            ),
        )

        self.parse_filter = QComboBox()
        filters = (
            ('My party', 'party'),
            ('My party and alliance', 'alliance'),
            ('Everyone (also players outside your party)', 'all'),
            ('Only me', 'self'),
        )
        for label, value in filters:
            self.parse_filter.addItem(label, value)
        self.parse_filter.setCurrentIndex(max(0, self.parse_filter.findData(settings.get('parseFilter', 'party'))))
        self.parse_filter.currentIndexChanged.connect(lambda: put(('parseFilter',), self.parse_filter.currentData()))
        form.addRow('Show in the DPS meter', self.parse_filter)
        form.addRow(
            '',
            hint(
                "Like ACT's parse filter. Fights only start when someone counted here is involved, so strangers "
                "fighting next to you don't replace your last fight. Party members come from the party list and "
                "the game's memory. Applies right away."
            ),
        )

        self.timeout = QSpinBox()
        self.timeout.setRange(2, 120)
        self.timeout.setSuffix(' s')
        self.timeout.setValue(int(settings['encounterTimeout']))
        self.timeout.valueChanged.connect(lambda value: put(('encounterTimeout',), value))
        form.addRow('Encounter ends after', self.timeout)
        form.addRow('', hint('Seconds without combat before the DPS meter closes the encounter.'))

        self.folder = QLineEdit(log_folder(settings))
        self.folder.setPlaceholderText(LOGS)
        self.folder.editingFinished.connect(lambda: self.set_folder(self.folder.text()))
        browse = QPushButton('Browse…')
        browse.clicked.connect(self.browse_folder)
        default = QPushButton('Default')
        default.clicked.connect(lambda: self.set_folder(''))
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder, 1)
        folder_row.addWidget(browse)
        folder_row.addWidget(default)
        form.addRow('Combat logs and captures', folder_row)
        form.addRow(
            '',
            hint(
                'Where Network_native_*.log (for the FFLogs uploader) and capture_*.pcap go. '
                'Status, console and history stay in the logs folder next to ACTux.'
            ),
        )

        self.recording = QCheckBox('Record network captures (capture_*.pcap)')
        self.recording.setChecked(settings['recording'])
        self.recording.toggled.connect(lambda value: put(('recording',), value))
        form.addRow('', self.recording)
        form.addRow(
            '',
            hint(
                'Captures let a session be re-parsed later (replay mode). '
                'They can contain chat, so they never leave this PC.'
            ),
        )

        self.keep_captures = self.days_box(settings['keepCapturesDays'], 'keepCapturesDays', put)
        form.addRow('Delete captures older than', self.keep_captures)
        self.keep_logs = self.days_box(settings['keepLogsDays'], 'keepLogsDays', put)
        form.addRow('Delete combat logs older than', self.keep_logs)
        form.addRow('', hint('Old files are deleted when the host starts. All of these apply on the next start.'))

        self.usage = QLabel()
        open_logs = QPushButton('Open logs folder')
        open_logs.clicked.connect(lambda: open_path(log_folder(self.main_window.settings)))
        row = QHBoxLayout()
        row.addWidget(self.usage, 1)
        row.addWidget(open_logs)
        layout.addSpacing(12)
        layout.addLayout(row)
        layout.addStretch(1)
        self.show_usage()

    @staticmethod
    def days_box(value, key, put):
        box = QSpinBox()
        box.setRange(0, 365)
        box.setSpecialValueText('Keep forever')
        box.setSuffix(' days')
        box.setValue(int(value))
        box.valueChanged.connect(lambda days: put((key,), days))
        return box

    def browse_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, 'Folder for combat logs and captures', self.folder.text() or LOGS)
        if chosen:
            self.set_folder(chosen)

    def set_folder(self, folder):
        folder = folder.strip()
        if os.path.abspath(os.path.expanduser(folder or LOGS)) == os.path.abspath(LOGS):
            folder = ''
        if folder:
            try:
                os.makedirs(os.path.expanduser(folder), exist_ok=True)
            except OSError as error:
                QMessageBox.warning(self, 'Log folder', f"Can't use {folder}: {error.strerror}")
                self.folder.setText(log_folder(self.main_window.settings))
                return
        self.main_window.put(('logFolder',), folder)
        self.folder.setText(log_folder(self.main_window.settings))
        self.show_usage()

    def show_usage(self):
        capture_bytes = log_bytes = captures = logs = 0
        folder = log_folder(self.main_window.settings)
        entries = os.scandir(folder) if os.path.isdir(folder) else []
        for entry in entries:
            if entry.name.startswith('capture_'):
                capture_bytes += entry.stat().st_size
                captures += 1
            elif entry.name.startswith('Network_'):
                log_bytes += entry.stat().st_size
                logs += 1
        self.usage.setText(
            f'{captures} captures ({capture_bytes / 1e6:.1f} MB), {logs} combat logs ({log_bytes / 1e6:.1f} MB)'
        )


class AntiAfkPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        settings = main_window.settings
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Anti-AFK'))
        form = QFormLayout()
        layout.addLayout(form)

        self.enabled = QCheckBox("Don't let the game log me out for being AFK")
        self.enabled.setChecked(bool(settings['antiAfk']))
        self.enabled.toggled.connect(self.toggled)
        form.addRow('', self.enabled)
        form.addRow(
            '',
            hint(
                'For login queues on a new expansion or patch, waiting for a raid or party finder, or gathering. '
                'Every couple of minutes it presses Left Ctrl in the game window, but only while the game is in the '
                'background or nobody touched it for a minute, so it never gets in the way of your own typing. '
                'Ctrl alone does nothing in game. Works without the DPS meter running, so also on patch day when '
                "the parser isn't updated yet. Same idea as NightmareXIV's AntiAfkKick."
            ),
        )

        self.interval = QSpinBox()
        self.interval.setRange(30, 600)
        self.interval.setSuffix(' s')
        self.interval.setValue(int(settings['antiAfkSeconds']))
        self.interval.valueChanged.connect(lambda value: main_window.put(('antiAfkSeconds',), value))
        form.addRow('Press every', self.interval)
        form.addRow('', hint('The game logs you out after about 30 minutes, so anything up to a few minutes is safe.'))

        self.state_label = QLabel()
        self.state_label.setWordWrap(True)
        layout.addSpacing(12)
        layout.addWidget(self.state_label)
        layout.addStretch(1)
        self.refresh()

    def toggled(self, enabled):
        self.main_window.put(('antiAfk',), enabled)
        self.main_window.flush()
        if enabled:
            subprocess.Popen(
                [sys.executable, ROOT + '/antiafk.py'],
                stdout=subprocess.DEVNULL,
                stderr=open(LOGS + '/antiafk.err', 'a'),
                start_new_session=True,
            )
        QTimer.singleShot(1500, self.refresh)

    def refresh(self):
        status = read_json(STATE + '/antiafk.status', {})
        state = status.get('state')
        last = status.get('last', '')
        if not self.enabled.isChecked():
            text = 'Off.'
        elif state == 'on':
            text = f"On. {status.get('presses', 0)} key presses so far."
            if last:
                text += f' Last: {last}'
        elif state == 'waiting':
            text = 'On, waiting for the game to start.'
        elif state == 'error':
            text = 'Problem: ' + last
        else:
            text = 'Starting…'
        self.state_label.setText(text)


class UpdatesPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.process = None
        self.restart_after = False
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Updates'))
        self.versions = QLabel()
        self.versions.setWordWrap(True)
        layout.addWidget(self.versions)

        self.automatic = QCheckBox('Install updates when ACTux starts')
        self.automatic.setChecked(bool(main_window.settings['autoUpdate']))
        self.automatic.toggled.connect(lambda enabled: main_window.put(('autoUpdate',), enabled))
        layout.addWidget(self.automatic)
        layout.addWidget(
            hint(
                'Updates ACTux itself from GitHub, and the parser, Unscrambler, Deucalion and Triggernometry. '
                'While it runs, ACTux checks every 30 minutes and right after a game patch, and tells you under '
                'Notifications when something new is out. It never restarts on its own: install with "Restart now" '
                'there, or the next time you start ACTux. '
                'Everything is built and tested first; if that fails, the current version keeps running.'
            )
        )
        self.last_run = hint('')
        layout.addWidget(self.last_run)
        self.show_versions()

        row = QHBoxLayout()
        self.buttons = []
        for label, arguments in (
            ('Check for updates', ['--check']),
            ('Install update…', ['--gui']),
            ('Roll back', ['--rollback']),
        ):
            button = QPushButton(label)
            button.clicked.connect(lambda _, arguments=arguments: self.run(arguments))
            row.addWidget(button)
            self.buttons.append(button)
        row.addStretch(1)
        layout.addLayout(row)

        self.output = monospace_log()
        layout.addWidget(self.output, 1)

        self.question = QLabel()
        self.yes = QPushButton('Yes')
        self.no = QPushButton('No')
        self.yes.clicked.connect(lambda: self.answer('y'))
        self.no.clicked.connect(lambda: self.answer('n'))
        row = QHBoxLayout()
        row.addWidget(self.question, 1)
        row.addWidget(self.yes)
        row.addWidget(self.no)
        layout.addLayout(row)
        self.set_asking(False)
        layout.addWidget(
            hint(
                'Installing builds and checks a staging copy first and only switches over when the checks pass. '
                'ACTux asks to restart afterwards.'
            )
        )

    def show_versions(self):
        versions = read_json(STATE + '/installed.json', {})
        parts = [
            f'ACTux {actux_version()}',
            f'FFXIV_ACT_Plugin {versions.get("ravahn", "?")}',
            f'Unscrambler {versions.get("unscrambler", "?")[:10]}',
        ]
        for name, folder in (('Deucalion', 'deucalion'), ('Triggernometry', 'triggernometry')):
            version = read_json(f'{ROOT}/{folder}/version.json', {}).get('version')
            if version:
                parts.append(f'{name} {version}')
        self.versions.setText(', '.join(parts))
        self.last_run.setText(last_automatic_update())

    def set_asking(self, asking):
        self.yes.setVisible(asking)
        self.no.setVisible(asking)
        self.question.setText('The updater is asking (see above).' if asking else '')

    def run(self, arguments):
        if self.process:
            return
        host = host_pid()
        if host and arguments != ['--check']:
            answer = QMessageBox.question(
                self,
                'Stop host',
                'The host has to be stopped to change versions. Stop it now?\n'
                'Do not do this in the middle of a fight.',
            )
            if answer != QMessageBox.Yes:
                return
            os.kill(host, signal.SIGTERM)
            wait_until_gone(host_pid)
        self.restart_after = arguments != ['--check']

        self.output.clear()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.setWorkingDirectory(ROOT)
        environment = QProcessEnvironment.systemEnvironment()
        environment.insert('PYTHONUNBUFFERED', '1')
        self.process.setProcessEnvironment(environment)
        self.process.readyRead.connect(self.read_output)
        self.process.finished.connect(self.finished)
        for button in self.buttons:
            button.setEnabled(False)
        self.process.start('python3', [ROOT + '/update.py', *arguments])

    def read_output(self):
        text = bytes(self.process.readAll()).decode(errors='replace')
        self.output.moveCursor(QTextCursor.End)
        self.output.insertPlainText(text)
        self.output.ensureCursorVisible()
        if text.rstrip().endswith('[y/N]'):
            self.set_asking(True)

    def answer(self, reply):
        self.set_asking(False)
        if self.process:
            self.process.write((reply + '\n').encode())
        self.output.insertPlainText(reply + '\n')

    def finished(self, code, _):
        messages = {
            0: 'Done.',
            10: 'An update is available: use "Install update…".',
            5: 'Stop the host first.',
        }
        self.show_versions()
        self.output.appendPlainText('\n' + messages.get(code, f'Finished with code {code}.'))
        self.set_asking(False)
        for button in self.buttons:
            button.setEnabled(True)
        self.process = None
        asked, self.restart_after = self.restart_after, False
        if asked:
            answer = QMessageBox.question(
                self, 'Restart ACTux', 'Restart ACTux now to use the new version?', QMessageBox.Yes | QMessageBox.No
            )
            if answer == QMessageBox.Yes:
                restart_actux(self, update=False)


class NotificationsPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.signature = None
        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(heading('Notifications'), 1)
        self.clear = QPushButton('Clear all')
        self.clear.clicked.connect(self.clear_all)
        row.addWidget(self.clear)
        layout.addLayout(row)

        self.empty = hint('Nothing new. Update news and problems ACTux runs into show up here.')
        layout.addWidget(self.empty)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.cards = QWidget()
        self.cards_layout = QVBoxLayout(self.cards)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.addStretch(1)
        scroll.setWidget(self.cards)
        layout.addWidget(scroll, 1)

    def refresh(self, items):
        signature = [(item.get('id'), item.get('text')) for item in items]
        if signature == self.signature:
            return
        self.signature = signature
        while self.cards_layout.count() > 1:
            widget = self.cards_layout.takeAt(0).widget()
            if widget:
                widget.deleteLater()
        for item in reversed(items):
            self.cards_layout.insertWidget(self.cards_layout.count() - 1, self.card(item))
        self.empty.setVisible(not items)
        self.clear.setEnabled(bool(items))

    def card(self, item):
        frame = QFrame()
        frame.setFrameShape(QFrame.StyledPanel)
        layout = QVBoxLayout(frame)
        top = QHBoxLayout()
        title = QLabel(item.get('title', ''))
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        top.addWidget(title, 1)
        top.addWidget(QLabel(time.strftime('%Y-%m-%d %H:%M', time.localtime(item.get('time', 0)))))
        layout.addLayout(top)
        text = QLabel(item.get('text', ''))
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(text)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        if item.get('action') == 'restart':
            restart_button = QPushButton('Restart now')
            restart_button.clicked.connect(lambda: restart_actux(self, update=True))
            buttons.addWidget(restart_button)
        dismiss = QPushButton('Dismiss')
        dismiss.clicked.connect(lambda: self.dismiss(item.get('id')))
        buttons.addWidget(dismiss)
        layout.addLayout(buttons)
        return frame

    def dismiss(self, identifier):
        notifications.dismiss(identifier)
        self.main_window.check_notifications()

    def clear_all(self):
        notifications.dismiss_all()
        self.main_window.check_notifications()


def in_combat():
    try:
        return host_pid() is not None and open(STATE + '/combat.txt').read().strip() == '1'
    except OSError:
        return False


def restart_actux(parent, update):
    if in_combat():
        answer = QMessageBox.warning(
            parent,
            'In combat',
            'You are in combat. Restarting now stops the parser, overlays and triggers for the rest of this fight.\n'
            'Restart anyway?',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
    restart.detach('update' if update else 'asked to', update=update)


class AboutPage(QWidget):
    GITHUB = 'https://github.com/Taiga192/ACTux'
    KOFI = 'https://ko-fi.com/taiga192'

    def __init__(self, main_window):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.addWidget(heading('About'))

        top = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(app_icon().pixmap(64, 64))
        top.addWidget(icon)
        name = QVBoxLayout()
        title = QLabel(APP_NAME)
        font = title.font()
        font.setPointSizeF(font.pointSizeF() * 1.8)
        font.setBold(True)
        title.setFont(font)
        name.addWidget(title)
        self.version = QLabel()
        self.version.setTextInteractionFlags(Qt.TextSelectableByMouse)
        name.addWidget(self.version)
        top.addLayout(name, 1)
        layout.addLayout(top)

        layout.addWidget(hint('A native Linux parser, overlays and triggers for FFXIV. MIT licensed.'))

        for label, text, url in (
            ('Source code and issues', 'GitHub', self.GITHUB),
            ('Like ACTux?', 'Buy me a coffee', self.KOFI),
        ):
            row = QHBoxLayout()
            caption = QLabel(label)
            caption.setMinimumWidth(170)
            row.addWidget(caption)
            button = QPushButton(text)
            button.clicked.connect(lambda _, url=url: QDesktopServices.openUrl(QUrl(url)))
            row.addWidget(button)
            link = QLabel(f'<a href="{url}">{url}</a>')
            link.setOpenExternalLinks(True)
            row.addWidget(link)
            row.addStretch(1)
            layout.addLayout(row)
        layout.addStretch(1)

    def showEvent(self, event):
        self.version.setText(build_version())
        super().showEvent(event)


def build_version():
    try:
        result = subprocess.run(
            ['git', '-C', ROOT, 'log', '-1', '--format=%h %cs'], capture_output=True, text=True, timeout=5
        )
        dirty = subprocess.run(
            ['git', '-C', ROOT, 'status', '--porcelain', '--untracked-files=no'],
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return 'Build unknown'
    parts = result.stdout.split()
    if result.returncode or len(parts) < 2:
        return 'Build unknown'
    text = f'Build {parts[0]} from {parts[1]}'
    return text + ', with local changes' if dirty.stdout.strip() else text


def actux_version():
    try:
        result = subprocess.run(
            ['git', '-C', ROOT, 'log', '-1', '--format=%h (%cs)'], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.SubprocessError):
        return '?'
    return result.stdout.strip() or '?'


def last_automatic_update():
    path = LOGS + '/update.log'
    try:
        lines = [line for line in open(path).read().splitlines() if line.strip()]
        when = time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(path)))
    except OSError:
        return ''
    outcomes = ('Updates installed', 'ACTux was updated', 'An update', 'update check failed', 'up to date', 'no update')
    summary = next((line for line in reversed(lines) if line.startswith(outcomes)), '')
    return f'Last automatic check: {when}, {summary}' if summary else f'Last automatic check: {when}'


def read_status_log():
    lines = []
    modified = None
    try:
        info = os.stat(LOGS + '/status.log')
        modified = info.st_mtime
        with open(LOGS + '/status.log', 'rb') as file:
            file.seek(max(0, info.st_size - 60000))
            lines = file.read().decode(errors='replace').splitlines()[1:]
    except OSError:
        pass
    return lines, modified


def is_status_line(line):
    return ' overlays ' in line and ' keypkts ' in line


class StatusPage(QWidget):
    FIELDS = (
        'Host',
        'Game',
        'Opcodes',
        'Packet source',
        'Decryption keys',
        'Overlays connected',
        'Parser',
        'Overlay windows',
    )
    LIVE_FIELDS = ('Packet source', 'Decryption keys', 'Overlays connected', 'Parser')

    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Status'))
        form = QFormLayout()
        layout.addLayout(form)
        self.fields = {}
        for name in self.FIELDS:
            label = QLabel()
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.fields[name] = label
            form.addRow(name, label)

        self.start_button = QPushButton('Start host')
        self.start_button.clicked.connect(self.start_host)
        self.stop_button = QPushButton('Stop host')
        self.stop_button.clicked.connect(self.stop_host)
        row = QHBoxLayout()
        row.addWidget(self.start_button)
        row.addWidget(self.stop_button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addWidget(
            hint(
                'Start the host before logging in to a character (or log out to the title screen and back in): '
                'the decryption keys only come at login.'
            )
        )
        layout.addSpacing(8)
        layout.addWidget(QLabel('Errors and notes from the host (logs/status.log)'))
        self.notes = monospace_log()
        layout.addWidget(self.notes, 1)

    def refresh(self):
        host = host_pid()
        self.start_button.setEnabled(not host)
        self.stop_button.setEnabled(bool(host))
        fields = self.fields
        port = self.main_window.settings.get('port')
        fields['Host'].setText(f'running (pid {host}), port {port}' if host else 'not running')
        fields['Game'].setText('running' if game_running() else 'not running')

        version = gamepath.game_version()
        if not version:
            fields['Opcodes'].setText('game version unknown')
        elif os.path.exists(f'{ROOT}/opcodes/{version}.txt'):
            fields['Opcodes'].setText(f'game {version}: opcodes found')
        else:
            fields['Opcodes'].setText(f'game {version}: no opcode file for this version, run Updates')

        overlays = overlays_pid()
        fields['Overlay windows'].setText(f'running (pid {overlays})' if overlays else 'not running')

        lines, modified = read_status_log()
        fresh = host and modified is not None and time.time() - modified < 20
        last = next((line.split(' | ')[0].split() for line in reversed(lines) if is_status_line(line)), None)

        def value(key):
            try:
                return last[last.index(key) + 1]
            except (ValueError, IndexError, TypeError, AttributeError):
                return '?'

        if fresh and last:
            deucalion = value('deu') == 'on'
            fields['Packet source'].setText(f'Deucalion ({value("deupk")} packets)' if deucalion else 'network capture')
            if deucalion:
                keys = 'not needed (Deucalion)'
            elif value('keypkts') not in ('0', '?'):
                keys = 'received'
            else:
                keys = 'not yet: log out to the title screen and back in, or use Deucalion'
            fields['Decryption keys'].setText(keys)
            fields['Overlays connected'].setText(value('overlays'))
            fields['Parser'].setText(
                f'{value("lines")} log lines, {value("enc")} encounters, {value("errors")} errors'
            )
        else:
            for name in self.LIVE_FIELDS:
                fields[name].setText('—')

        notes = [line for line in lines if not is_status_line(line)][-200:]
        text = '\n'.join(notes) or 'nothing'
        if text != self.notes.toPlainText():
            self.notes.setPlainText(text)
            self.notes.moveCursor(QTextCursor.End)

    def start_host(self):
        start_host()
        QTimer.singleShot(3000, self.refresh)

    def stop_host(self):
        host = host_pid()
        if not host:
            return
        answer = QMessageBox.question(
            self,
            'Stop host',
            'Stop the host? Overlays started with it close too, '
            'and parsing stops until you start it again (then relog).',
        )
        if answer == QMessageBox.Yes:
            os.kill(host, signal.SIGTERM)
            QTimer.singleShot(1500, self.refresh)


class ConsolePage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.read_offset = 0
        self.inode = None
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Console'))
        self.info = hint('')
        layout.addWidget(self.info)
        self.output = monospace_log()
        self.output.setMaximumBlockCount(5000)
        self.output.setLineWrapMode(QPlainTextEdit.NoWrap)
        layout.addWidget(self.output, 1)

        previous = QPushButton('Previous run')
        previous.clicked.connect(lambda: open_path(LOGS + '/host.prev.log'))
        open_logs = QPushButton('Open logs folder')
        open_logs.clicked.connect(lambda: open_path(LOGS))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(previous)
        row.addWidget(open_logs)
        layout.addLayout(row)

        self.timer = QTimer(self, interval=1000, timeout=self.read)
        self.timer.start()
        self.read()

    def read(self):
        try:
            info = os.stat(HOST_LOG)
            if info.st_ino != self.inode or info.st_size < self.read_offset:
                self.inode = info.st_ino
                self.read_offset = 0
                self.output.clear()
            if info.st_size == self.read_offset:
                return
            with open(HOST_LOG, 'rb') as file:
                file.seek(max(self.read_offset, info.st_size - 2_000_000))
                raw = file.read()
        except OSError:
            if host_pid():
                self.info.setText('No output yet. Started from a terminal, the host writes there instead.')
            else:
                self.info.setText('The host is not running. Start it on the Status page.')
            return

        raw = raw[: raw.rfind(b'\n') + 1]
        if not raw:
            return
        self.read_offset += len(raw)
        scroll = self.output.verticalScrollBar()
        at_bottom = scroll.value() >= scroll.maximum() - 4
        self.output.moveCursor(QTextCursor.End)
        self.output.insertPlainText(raw.decode('utf-8', 'replace'))
        if at_bottom:
            scroll.setValue(scroll.maximum())
        if host_pid():
            self.info.setText('Output of the running host (logs/host.log).')
        else:
            self.info.setText('The host has stopped: this is its last output.')


class CactbotPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.view = None
        self.host_up = None
        self.page_layout = QVBoxLayout(self)
        self.page_layout.setContentsMargins(0, 0, 0, 0)
        self.placeholder = hint('')
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.page_layout.addWidget(self.placeholder, 1)
        self.timer = QTimer(self, interval=1000, timeout=self.check)

    def port(self):
        return int(self.main_window.settings.get('port', 10601))

    def showEvent(self, event):
        super().showEvent(event)
        self.check()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def check(self):
        up = host_answers(self.port())
        if up == self.host_up:
            return
        self.host_up = up
        if not up:
            if host_pid():
                self.placeholder.setText('Waiting for the host…')
            else:
                self.placeholder.setText("Start the host (Status page) to change cactbot's settings. The host stores them.")
            self.placeholder.show()
            if self.view:
                self.view.hide()
            return
        if self.view is None:
            self.create_view()
        self.placeholder.hide()
        self.view.show()
        self.view.setUrl(QUrl(CACTBOT + f'config/config.html?OVERLAY_WS=ws://127.0.0.1:{self.port()}/ws'))

    def create_view(self):
        from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.view = QWebEngineView(self)
        self.page_layout.addWidget(self.view, 1)
        background = self.palette().color(QPalette.Window)
        self.view.page().setBackgroundColor(background)
        if background.lightness() >= 128:
            return
        self.view.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, True)
        script = QWebEngineScript()
        script.setName('dark')
        script.setInjectionPoint(QWebEngineScript.DocumentReady)
        script.setWorldId(QWebEngineScript.ApplicationWorld)
        script.setSourceCode(
            '(() => { const style = document.createElement("style"); style.textContent = %s; '
            'document.head.appendChild(style); })()' % json.dumps(CACTBOT_DARK_CSS)
        )
        self.view.page().scripts().insert(script)


class RepositoryDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Add trigger repositories')
        self.resize(640, 520)
        layout = QVBoxLayout(self)
        layout.addWidget(hint('Repositories are trigger packs that other players keep up to date. Tick the ones you want.'))
        self.choices = QTreeWidget()
        self.choices.setHeaderLabels(['Repository', 'Description'])
        self.choices.setColumnWidth(0, 260)
        layout.addWidget(self.choices, 1)
        form = QFormLayout()
        self.custom_name = QLineEdit()
        self.custom_address = QLineEdit()
        self.custom_address.setPlaceholderText('https://…/triggers.xml')
        form.addRow('Other repository', self.custom_address)
        form.addRow('Name', self.custom_name)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.load()

    def load(self):
        try:
            request = urllib.request.Request(REPOSITORY_LIST, headers={'User-Agent': 'actux-settings'})
            with urllib.request.urlopen(request, timeout=15) as response:
                root = ElementTree.fromstring(response.read())
        except (OSError, ElementTree.ParseError) as error:
            item = QTreeWidgetItem([f'The repository list could not be loaded ({error})'])
            self.choices.addTopLevelItem(item)
            return
        for category in self.children(root, 'Categories'):
            item = self.category_item(category)
            if item:
                self.choices.addTopLevelItem(item)
        self.choices.expandAll()

    @staticmethod
    def children(element, name):
        found = element.find(name)
        return list(found) if found is not None else []

    def category_item(self, category):
        item = QTreeWidgetItem([category.get('Name', ''), category.get('Description', '')])
        for child in self.children(category, 'Categories'):
            child_item = self.category_item(child)
            if child_item:
                item.addChild(child_item)
        for repository in self.children(category, 'Repositories'):
            entry = QTreeWidgetItem([repository.get('Name', ''), repository.get('Description', '')])
            entry.setCheckState(0, Qt.Unchecked)
            entry.setData(0, Qt.UserRole, repository.get('Address', ''))
            entry.setToolTip(1, repository.get('Description', ''))
            item.addChild(entry)
        return item if item.childCount() else None

    def selected(self):
        chosen = []
        pending = [self.choices.topLevelItem(i) for i in range(self.choices.topLevelItemCount())]
        while pending:
            item = pending.pop()
            pending.extend(item.child(i) for i in range(item.childCount()))
            if item.checkState(0) == Qt.Checked and item.data(0, Qt.UserRole):
                chosen.append((item.text(0), item.data(0, Qt.UserRole)))
        address = self.custom_address.text().strip()
        if address:
            chosen.append((self.custom_name.text().strip() or address.rsplit('/', 1)[-1], address))
        return chosen


class ImportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Import triggers')
        self.resize(640, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(hint('Paste the trigger XML someone shared, or open a file. It goes into Local triggers.'))
        self.text = QPlainTextEdit()
        self.text.setFont(QFont('monospace'))
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        open_button = QPushButton('Open file…')
        open_button.clicked.connect(self.open_file)
        row.addWidget(open_button)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('Import')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        layout.addLayout(row)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open triggers', os.path.expanduser('~'), 'Trigger files (*.xml *.txt);;All files (*)')
        if path:
            try:
                self.text.setPlainText(open(path, encoding='utf-8-sig').read())
            except (OSError, UnicodeDecodeError) as error:
                QMessageBox.warning(self, 'Import triggers', f'{path} could not be read: {error}')


class TriggernometryPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.last_counts = None
        self.filling = False
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Triggernometry'))

        self.enabled = QCheckBox('Run Triggernometry trigger packs')
        self.enabled.setChecked(bool(main_window.settings['triggernometry']['enabled']))
        self.enabled.toggled.connect(self.toggled)
        layout.addWidget(self.enabled)
        layout.addWidget(
            hint(
                'Triggernometry runs in the background without a window of its own and speaks through the Audio '
                'settings. Add repositories (trigger packs other players maintain) or import triggers someone '
                'shared, then tick what you want. Writing your own triggers is done in the advanced editor.'
            )
        )

        buttons = QHBoxLayout()
        self.add_button = QPushButton('Add repository…')
        self.add_button.clicked.connect(self.add_repositories)
        self.import_button = QPushButton('Import…')
        self.import_button.clicked.connect(self.import_triggers)
        self.update_button = QPushButton('Update repositories')
        self.update_button.clicked.connect(lambda: self.send('update', refresh=4000))
        self.editor_button = QPushButton('Advanced editor…')
        self.editor_button.clicked.connect(self.open_editor)
        for button in (self.add_button, self.import_button, self.update_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.editor_button)
        layout.addLayout(buttons)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['Trigger', 'Details'])
        self.tree.setColumnWidth(0, 420)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.context_menu)
        self.tree.itemChanged.connect(self.item_changed)
        layout.addWidget(self.tree, 1)

        self.state_label = QLabel()
        self.state_label.setWordWrap(True)
        layout.addWidget(self.state_label)
        self.timer = QTimer(self, interval=2000, timeout=self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.last_counts = None
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def toggled(self, enabled):
        self.main_window.put(('triggernometry', 'enabled'), enabled)
        self.main_window.flush()
        if enabled:
            problem = triggers.start()
            if problem:
                QMessageBox.warning(self, 'Triggernometry', problem)
        else:
            triggers.stop()
        self.last_counts = None
        QTimer.singleShot(500, self.refresh)

    def set_controls(self, usable):
        for widget in (self.add_button, self.import_button, self.update_button, self.editor_button, self.tree):
            widget.setEnabled(usable)

    def refresh(self):
        try:
            status = triggers.request('status', timeout=2)
        except RuntimeError as error:
            self.state_label.setText(f'Starting… ({error})')
            self.set_controls(False)
            return
        except (OSError, ValueError):
            self.show_stopped()
            return
        self.set_controls(True)
        connection = 'connected to the host' if status['connected'] else 'waiting for the host'
        self.state_label.setText(
            f"Running Triggernometry {status['version']}, {connection}. "
            f"{status['active']} of {status['triggers']} triggers active, "
            f"{status['repositories']} {'repository' if status['repositories'] == 1 else 'repositories'}."
        )
        counts = (status['triggers'], status['active'], status['repositories'])
        if counts != self.last_counts:
            self.last_counts = counts
            self.fill_tree()

    def show_stopped(self):
        self.set_controls(False)
        self.tree.clear()
        self.last_counts = None
        problem = triggers.missing()
        if problem:
            self.state_label.setText(problem[0].upper() + problem[1:] + ' (Updates page).')
        elif self.enabled.isChecked():
            self.state_label.setText(
                'Starting… The first start sets up its own Wine prefix and can take a minute. '
                'Details: logs/triggers.log'
            )
        else:
            self.state_label.setText('Off.')

    def fill_tree(self):
        try:
            nodes = triggers.request('tree', timeout=20)['nodes']
        except (OSError, ValueError, RuntimeError):
            return
        expanded = set()
        pending = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while pending:
            item = pending.pop()
            pending.extend(item.child(i) for i in range(item.childCount()))
            if item.isExpanded():
                expanded.add(item.data(0, Qt.UserRole)['id'])
        first_fill = self.tree.topLevelItemCount() == 0
        scroll = self.tree.verticalScrollBar().value()
        self.filling = True
        self.tree.clear()
        for node in nodes:
            item = self.make_item(node)
            if item:
                self.tree.addTopLevelItem(item)
        pending = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while pending:
            item = pending.pop()
            pending.extend(item.child(i) for i in range(item.childCount()))
            node = item.data(0, Qt.UserRole)
            if first_fill:
                item.setExpanded(item.parent() is None or node['kind'] == 'repository')
            else:
                item.setExpanded(node['id'] in expanded)
        self.tree.verticalScrollBar().setValue(scroll)
        self.filling = False

    def make_item(self, node):
        if node['kind'] in ('readme', 'other'):
            return None
        item = QTreeWidgetItem([node['name'], self.details(node)])
        item.setData(0, Qt.UserRole, {key: node[key] for key in ('id', 'kind', 'remote', 'enabled')})
        item.setCheckState(0, Qt.Checked if node['enabled'] else Qt.Unchecked)
        if node['enabled'] and not node['active']:
            item.setForeground(0, self.palette().brush(QPalette.PlaceholderText))
            item.setToolTip(0, 'Ticked, but a folder above it is off')
        for child in node.get('children', []):
            child_item = self.make_item(child)
            if child_item:
                item.addChild(child_item)
        return item

    @staticmethod
    def details(node):
        if node['kind'] == 'repository':
            if not node.get('available', True):
                return 'not downloaded yet'
            return 'checked ' + node['checked'] if node.get('checked') else ''
        if node['kind'] in ('folder', 'repositories'):
            count = 0
            pending = list(node.get('children', []))
            while pending:
                child = pending.pop()
                pending.extend(child.get('children', []))
                count += child['kind'] == 'trigger'
            return f'{count} triggers' if count != 1 else '1 trigger'
        return ''

    def item_changed(self, item, column):
        if self.filling or column != 0:
            return
        node = item.data(0, Qt.UserRole)
        enabled = item.checkState(0) == Qt.Checked
        if enabled == node['enabled']:
            return
        if self.send('enable', node=node['id'], enabled=enabled) is not None:
            node['enabled'] = enabled
            item.setData(0, Qt.UserRole, node)
        self.last_counts = None
        QTimer.singleShot(0, self.refresh)

    def context_menu(self, position):
        item = self.tree.itemAt(position)
        if not item:
            return
        node = item.data(0, Qt.UserRole)
        menu = QMenu(self)
        if node['kind'] == 'trigger':
            menu.addAction('Test (fire now)', lambda: self.send('fire', node=node['id']))
        if node['kind'] in ('repository', 'repositories'):
            menu.addAction('Update now', lambda: self.send('update', node=node['id'], refresh=4000))
        removable = node['kind'] == 'repository' or (not node['remote'] and item.parent() is not None)
        if removable:
            menu.addAction('Remove…', lambda: self.remove(item.text(0), node))
        if not menu.isEmpty():
            menu.exec(self.tree.viewport().mapToGlobal(position))

    def remove(self, name, node):
        answer = QMessageBox.question(self, 'Triggernometry', f'Remove "{name}"?')
        if answer == QMessageBox.Yes:
            self.send('remove', node=node['id'], refresh=0)

    def send(self, command, refresh=None, **arguments):
        try:
            reply = triggers.request(command, timeout=30, **arguments)
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, 'Triggernometry', f'That did not work: {error}')
            return None
        if refresh is not None:
            self.last_counts = None
            QTimer.singleShot(refresh, self.refresh)
        return reply

    def add_repositories(self):
        dialog = RepositoryDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        for name, address in dialog.selected():
            if self.send('add', name=name, address=address) is None:
                break
        self.last_counts = None
        for delay in (1500, 5000, 10000):
            QTimer.singleShot(delay, self.refresh)

    def import_triggers(self):
        dialog = ImportDialog(self)
        if dialog.exec() != QDialog.Accepted or not dialog.text.toPlainText().strip():
            return
        reply = self.send('import', xml=dialog.text.toPlainText(), refresh=0)
        if reply is None:
            return
        message = f"Imported \"{reply.get('name', '')}\" into Local triggers."
        warning = reply.get('warning', '').split('\n\n', 1)
        if len(warning) == 2 and warning[1].strip():
            message += '\n\n' + warning[1].strip()
            QMessageBox.warning(self, 'Triggernometry', message)
        else:
            QMessageBox.information(self, 'Triggernometry', message)

    def open_editor(self):
        problem = triggers.start(editor=True)
        if problem:
            QMessageBox.warning(self, 'Triggernometry', problem)


class SortItem(QTableWidgetItem):
    def __init__(self, text, key):
        super().__init__(text)
        self.key = key

    def __lt__(self, other):
        return self.key < getattr(other, 'key', 0)


def boss_hp(fight):
    boss = fight.get('boss')
    if not boss:
        return ''
    percent = 'killed' if boss.get('hp') == 0 else f"{boss.get('pct', 0):.1f}%"
    if boss.get('name') == fight.get('Encounter', {}).get('title'):
        return percent
    return f"{percent}  {boss.get('name', '')}"


class HistoryPage(QWidget):
    COLUMNS = [
        ('Name', 'name'),
        ('Job', 'Job'),
        ('DPS', 'ENCDPS'),
        ('Damage', 'damage'),
        ('Share', 'damage%'),
        ('Crit', 'crithit%'),
        ('Direct hit', 'DirectHitPct'),
        ('Crit DH', 'CritDirectHitPct'),
        ('HPS', 'ENCHPS'),
        ('Heal share', 'healed%'),
        ('Deaths', 'deaths'),
        ('Max hit', 'maxhit'),
    ]
    FIGHT_COLUMNS = ['When', 'Enemy', 'Zone', 'Duration', 'Boss HP', 'DPS', 'Deaths']

    def __init__(self, main_window):
        super().__init__()
        self.fights = []
        self.read_offset = 0
        layout = QVBoxLayout(self)
        layout.addWidget(heading('History'))
        top = QHBoxLayout()
        self.info = hint('')
        top.addWidget(self.info, 1)
        top.addWidget(QLabel('Day'))
        self.day_choice = QComboBox()
        self.day_choice.setMinimumWidth(180)
        self.day_choice.currentIndexChanged.connect(lambda: self.show_day())
        top.addWidget(self.day_choice)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Vertical)
        layout.addWidget(splitter, 1)
        self.fight_list = QTreeWidget()
        self.fight_list.setHeaderLabels(self.FIGHT_COLUMNS)
        self.fight_list.setRootIsDecorated(False)
        self.fight_list.currentItemChanged.connect(self.show_fight)
        splitter.addWidget(self.fight_list)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([title for title, _ in self.COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(True)
        splitter.addWidget(self.table)
        splitter.setSizes([300, 300])

        self.poll = QTimer(self, interval=2000, timeout=self.check)
        self.poll.start()
        self.load()

    def check(self):
        try:
            size = os.path.getsize(HISTORY_FILE)
        except OSError:
            return
        if size != self.read_offset:
            self.load()

    def read_new_lines(self):
        with open(HISTORY_FILE, 'rb') as file:
            if os.path.getsize(HISTORY_FILE) < self.read_offset:
                self.read_offset = 0
                self.fights = []
            file.seek(self.read_offset)
            raw = file.read()
        raw = raw[: raw.rfind(b'\n') + 1]
        self.read_offset += len(raw)
        return raw.decode('utf-8', 'replace').splitlines()

    @staticmethod
    def day_of(fight):
        return fight.get('start', '')[:10]

    def load(self):
        try:
            lines = self.read_new_lines()
        except OSError:
            self.info.setText('No fights yet. Finished fights show up here (and stay after a restart).')
            return
        added = []
        for line in lines:
            try:
                added.append(json.loads(line))
            except ValueError:
                pass
        if not added:
            return
        self.fights += added
        self.fights.sort(key=lambda fight: fight.get('start', ''))
        self.fill_days()

    def fill_days(self):
        counts = {}
        for fight in self.fights:
            day = self.day_of(fight)
            counts[day] = counts.get(day, 0) + 1
        days = sorted(counts, reverse=True)
        current = self.day_choice.currentData()
        follow_newest = current is None or self.day_choice.currentIndex() == 0
        self.day_choice.blockSignals(True)
        self.day_choice.clear()
        for day in days:
            label = 'Today' if day == time.strftime('%Y-%m-%d') else day
            self.day_choice.addItem(f'{label}  ({counts[day]} fights)', day)
        index = 0 if follow_newest else max(0, self.day_choice.findData(current))
        self.day_choice.setCurrentIndex(index)
        self.day_choice.blockSignals(False)
        self.show_day()

    def show_day(self):
        day = self.day_choice.currentData()
        selected = self.fight_list.currentItem()
        was_newest = selected is None or self.fight_list.indexOfTopLevelItem(selected) == 0
        selected_start = None if was_newest else selected.data(0, Qt.UserRole).get('start')
        fights = [fight for fight in self.fights if self.day_of(fight) == day]

        self.fight_list.clear()
        select = None
        for fight in reversed(fights):
            encounter = fight.get('Encounter', {})
            when = fight.get('start', '')[11:16]
            deaths = sum(int(number(c.get('deaths', 0))) for c in fight.get('Combatant', {}).values())
            columns = (
                when,
                encounter.get('title', ''),
                encounter.get('CurrentZoneName', ''),
                encounter.get('duration', ''),
                boss_hp(fight),
                encounter.get('ENCDPS', ''),
                str(deaths),
            )
            item = QTreeWidgetItem([str(text).strip() for text in columns])
            item.setData(0, Qt.UserRole, fight)
            self.fight_list.addTopLevelItem(item)
            if selected_start is not None and fight.get('start') == selected_start:
                select = item
        for column in range(len(self.FIGHT_COLUMNS)):
            self.fight_list.resizeColumnToContents(column)
        self.info.setText(
            f'{len(fights)} fights on this day, {len(self.fights)} saved in total (logs/encounters.jsonl). '
            'Who counts follows the parse filter (Parser page).'
        )
        self.fight_list.setCurrentItem(select or self.fight_list.topLevelItem(0))

    def show_fight(self, item, _previous=None):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        if item is None:
            return
        combatants = list(item.data(0, Qt.UserRole).get('Combatant', {}).values())
        self.table.setRowCount(len(combatants))
        for row, combatant in enumerate(combatants):
            for column, (_, key) in enumerate(self.COLUMNS):
                text = str(combatant.get(key, ''))
                sort_key = number(text) if column > 1 else text
                self.table.setItem(row, column, SortItem(text, sort_key))
        self.table.setSortingEnabled(True)
        self.table.sortItems(2, Qt.DescendingOrder)
        self.table.resizeColumnsToContents()


class MainWindow(QWidget):
    PAGES = (
        ('Overlays', OverlaysPage),
        ('History', HistoryPage),
        ('cactbot', CactbotPage),
        ('Triggernometry', TriggernometryPage),
        ('Audio', AudioPage),
        ('Connection', ConnectionPage),
        ('Parser', ParserPage),
        ('Anti-AFK', AntiAfkPage),
        ('Updates', UpdatesPage),
        ('Status', StatusPage),
        ('Console', ConsolePage),
        ('Notifications', NotificationsPage),
        ('About', AboutPage),
    )

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1080, 720)
        self.settings = load_settings()
        self.save_timer = QTimer(self, singleShot=True, interval=250, timeout=self.flush)
        self.quitting = False
        self.tray = None
        self.popups = []
        self.notification_count = 0

        layout = QHBoxLayout(self)
        self.navigation = QListWidget()
        self.navigation.setFixedWidth(170)
        self.navigation.setFrameShape(QFrame.NoFrame)
        self.stack = QStackedWidget()
        layout.addWidget(self.navigation)
        layout.addWidget(self.stack, 1)
        self.pages = {}
        for name, page_class in self.PAGES:
            page = page_class(self)
            self.pages[name] = page
            self.stack.addWidget(page)
            item = QListWidgetItem(name)
            item.setSizeHint(QSize(0, 34))
            self.navigation.addItem(item)
        self.navigation.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.navigation.setCurrentRow(0)

        self.ticker = QTimer(self, interval=2000, timeout=self.tick)
        self.ticker.start()
        self.tick()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.create_tray()

    def create_tray(self):
        self.tray = QSystemTrayIcon(app_icon(), self)
        self.tray.setToolTip(self.windowTitle())
        menu = QMenu(self)
        menu.addAction('Open settings', self.bring_up)
        self.host_action = menu.addAction('Start host', self.toggle_host)
        menu.addSeparator()
        menu.addAction(f'Quit {APP_NAME}', self.quit_all)
        menu.aboutToShow.connect(lambda: self.host_action.setText('Stop host' if host_pid() else 'Start host'))
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.tray_clicked)
        self.tray.show()

    def tray_clicked(self, reason):
        if reason != QSystemTrayIcon.Trigger:
            return
        if self.isVisible():
            self.hide()
        else:
            self.bring_up()

    def bring_up(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.check_notifications()

    def check_notifications(self):
        items = notifications.read()
        self.pages['Notifications'].refresh(items)
        self.notification_count = len(items)
        row = [name for name, _ in self.PAGES].index('Notifications')
        label = f'Notifications ({len(items)})' if items else 'Notifications'
        if self.navigation.item(row).text() != label:
            self.navigation.item(row).setText(label)
        new = [item for item in items if not item.get('shown')]
        if not new or not self.isVisible():
            return
        notifications.mark_shown({item.get('id') for item in new})
        for item in new[-3:]:
            self.popup(item)

    def popup(self, item):
        box = QMessageBox(self)
        box.setWindowTitle(item.get('title', APP_NAME))
        box.setText(f"<b>{html.escape(item.get('title', ''))}</b>")
        box.setInformativeText(item.get('text', ''))
        box.setIcon(QMessageBox.Information)
        box.setModal(False)
        restart_button = None
        if item.get('action') == 'restart':
            restart_button = box.addButton('Restart now', QMessageBox.AcceptRole)
            box.addButton('Later', QMessageBox.RejectRole)
        else:
            box.addButton(QMessageBox.Ok)

        def closed():
            if restart_button is not None and box.clickedButton() is restart_button:
                restart_actux(self, update=True)
            if box in self.popups:
                self.popups.remove(box)

        box.finished.connect(closed)
        self.popups.append(box)
        box.show()

    def toggle_host(self):
        host = host_pid()
        if host:
            os.kill(host, signal.SIGTERM)
        else:
            start_host()

    def quit_all(self):
        host = host_pid()
        if host:
            os.kill(host, signal.SIGTERM)
        try:
            triggers.request('quit', timeout=2)
        except (OSError, ValueError, RuntimeError):
            pass
        self.quitting = True
        self.close()

    def put(self, path, value):
        settings = self.settings
        for key in path[:-1]:
            settings = settings.setdefault(key, {})
        settings[path[-1]] = value
        self.save_timer.start()

    def flush(self):
        self.save_timer.stop()
        write_json(SETTINGS_FILE, self.settings)

    def tick(self):
        self.pages['Overlays'].status()
        self.pages['Status'].refresh()
        self.pages['Anti-AFK'].refresh()
        zone = ''
        if host_pid():
            try:
                zone = open(STATE + '/zone.txt').read().strip()
            except OSError:
                pass
        title = f'{APP_NAME} - {zone}' if zone else APP_NAME
        if self.windowTitle() != title:
            self.setWindowTitle(title)
        self.check_notifications()
        if self.tray:
            count = self.notification_count
            self.tray.setToolTip(title + (f' ({count} notification{"s" if count != 1 else ""})' if count else ''))

    def closeEvent(self, event):
        self.flush()
        overlays_page = self.pages['Overlays']
        if overlays_page.save_timer.isActive():
            overlays_page.save()
        if overlays_page.config.get('editing'):
            overlays_page.config['editing'] = False
            overlays_page.save()
        if self.tray and host_pid() and not self.quitting:
            event.ignore()
            self.hide()
            if not self.settings.get('trayHintShown'):
                self.put(['trayHintShown'], True)
                self.flush()
                self.tray.showMessage(
                    APP_NAME, 'Still running in the tray. Right-click the icon to quit.', app_icon(), 5000
                )
            return
        event.accept()
        QApplication.quit()


def main():
    os.makedirs(STATE, exist_ok=True)
    running = settings_pid()
    if running:
        os.kill(running, signal.SIGUSR1)
        raise SystemExit('settings window is already open: brought it up')
    open(PID_FILE, 'w').write(str(os.getpid()))

    QCoreApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    app.setApplicationName('ACTux')
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName('actux-settings')
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(app_icon())

    window = MainWindow()
    window.show()
    raise_requested = []
    quit_requested = []
    signal.signal(signal.SIGUSR1, lambda *_: raise_requested.append(True))
    signal.signal(signal.SIGTERM, lambda *_: quit_requested.append(True))

    def check_raise():
        if quit_requested:
            window.flush()
            window.quitting = True
            QApplication.quit()
            return
        if raise_requested:
            raise_requested.clear()
            window.bring_up()

    poll = QTimer(interval=300, timeout=check_raise)
    poll.start()
    exit_code = app.exec()
    try:
        os.unlink(PID_FILE)
    except OSError:
        pass
    sys.exit(exit_code)


if __name__ == '__main__':
    main()
