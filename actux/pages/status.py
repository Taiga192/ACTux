import os
import signal
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

import gamepath
from common import game_running, host_pid, overlays_pid, start_host
from paths import LOGS, ROOT
from widgets import heading, hint, monospace_log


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
