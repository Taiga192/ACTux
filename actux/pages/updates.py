import os
import signal
import subprocess
import time

from PySide6.QtCore import QProcess, QProcessEnvironment
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget

from common import host_pid, read_json, wait_until_gone
from paths import APP, LOGS, ROOT, STATE
from widgets import heading, hint, monospace_log, restart_actux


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
        self.process.start('python3', [APP + '/update.py', *arguments])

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
