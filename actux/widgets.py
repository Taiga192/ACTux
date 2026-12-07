from PySide6.QtGui import QFont, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPlainTextEdit, QStyle

import restart
from common import in_combat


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
