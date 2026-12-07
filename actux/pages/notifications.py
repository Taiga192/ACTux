import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

import notifications
from widgets import heading, hint, restart_actux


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
