#!/usr/bin/python3
import html
import os
import signal
import sys

from PySide6.QtCore import QCoreApplication, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QSystemTrayIcon,
    QWidget,
)

import notifications
import triggers
from common import APP_NAME, PID_FILE, host_pid, load_settings, settings_pid, start_host, write_json
from pages.about import AboutPage
from pages.antiafk import AntiAfkPage
from pages.audio import AudioPage
from pages.cactbot import CactbotPage
from pages.connection import ConnectionPage
from pages.console import ConsolePage
from pages.history import HistoryPage
from pages.notifications import NotificationsPage
from pages.overlays import OverlaysPage
from pages.parser import ParserPage
from pages.status import StatusPage
from pages.triggernometry import TriggernometryPage
from pages.updates import UpdatesPage
from paths import SETTINGS_FILE, STATE
from widgets import app_icon, restart_actux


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
