import subprocess

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from common import APP_NAME
from paths import ROOT
from widgets import app_icon, heading, hint


class AboutPage(QWidget):
    GITHUB = 'https://github.com/Taiga192/ACTux'
    ISSUES = 'https://github.com/Taiga192/ACTux/issues'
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
            ('Source code', 'GitHub', self.GITHUB),
            ('Found a problem?', 'Report a bug', self.ISSUES),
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
