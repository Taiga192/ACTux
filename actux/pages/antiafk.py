import subprocess
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QFormLayout, QLabel, QSpinBox, QVBoxLayout, QWidget

from common import read_json
from paths import APP, LOGS, STATE
from widgets import heading, hint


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
                [sys.executable, APP + '/antiafk.py'],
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
