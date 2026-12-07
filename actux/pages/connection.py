import os

from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from common import ORIGINS_FILE
from widgets import heading, hint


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
