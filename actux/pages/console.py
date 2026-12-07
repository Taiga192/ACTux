import os

from PySide6.QtCore import QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from common import HOST_LOG, host_pid, open_path
from paths import LOGS
from widgets import heading, hint, monospace_log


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
