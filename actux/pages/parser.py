import os

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from common import log_folder, open_path
from paths import LOGS
from widgets import heading, hint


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
