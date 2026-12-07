import json

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QVBoxLayout, QWidget

from common import host_answers, host_pid
from widgets import hint

CACTBOT = 'https://overlayplugin.github.io/cactbot/ui/'

CACTBOT_DARK_CSS = '''
.overlay-header { background-color: #2f4558 !important; border-color: #555 !important; }
.trigger-expansion-header { background-color: #3b3f52 !important; border-color: #555 !important; }
.trigger-file-header { background-color: #4a4232 !important; border-color: #555 !important; }
.timeline-edit-header, .timeline-scroller { background-color: #33363a !important; border-color: #555 !important; }
#butter-bar { background-color: #5c5214 !important; border-color: #555 !important; }
.trigger-set-override-warning { background-color: #4a3d12 !important; color: #ffe08a !important; }
.overlay-header:before, .trigger-expansion-header:before, .trigger-file-header:before, .timeline-edit-header:before { border-top-color: #ccc !important; }
.collapsed .overlay-header:before, .collapsed .trigger-expansion-header:before, .collapsed .trigger-file-header:before,
.collapsed .timeline-edit-header:before { border-top-color: transparent !important; border-left-color: #ccc !important; }
.regex-text { color: #ddd !important; } .sound-text { color: #8ab4ff !important; }
'''


class CactbotPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.view = None
        self.host_up = None
        self.page_layout = QVBoxLayout(self)
        self.page_layout.setContentsMargins(0, 0, 0, 0)
        self.placeholder = hint('')
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.page_layout.addWidget(self.placeholder, 1)
        self.timer = QTimer(self, interval=1000, timeout=self.check)

    def port(self):
        return int(self.main_window.settings.get('port', 10601))

    def showEvent(self, event):
        super().showEvent(event)
        self.check()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def check(self):
        up = host_answers(self.port())
        if up == self.host_up:
            return
        self.host_up = up
        if not up:
            if host_pid():
                self.placeholder.setText('Waiting for the host…')
            else:
                self.placeholder.setText("Start the host (Status page) to change cactbot's settings. The host stores them.")
            self.placeholder.show()
            if self.view:
                self.view.hide()
            return
        if self.view is None:
            self.create_view()
        self.placeholder.hide()
        self.view.show()
        self.view.setUrl(QUrl(CACTBOT + f'config/config.html?OVERLAY_WS=ws://127.0.0.1:{self.port()}/ws'))

    def create_view(self):
        from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
        from PySide6.QtWebEngineWidgets import QWebEngineView

        self.view = QWebEngineView(self)
        self.page_layout.addWidget(self.view, 1)
        background = self.palette().color(QPalette.Window)
        self.view.page().setBackgroundColor(background)
        if background.lightness() >= 128:
            return
        self.view.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, True)
        script = QWebEngineScript()
        script.setName('dark')
        script.setInjectionPoint(QWebEngineScript.DocumentReady)
        script.setWorldId(QWebEngineScript.ApplicationWorld)
        script.setSourceCode(
            '(() => { const style = document.createElement("style"); style.textContent = %s; '
            'document.head.appendChild(style); })()' % json.dumps(CACTBOT_DARK_CSS)
        )
        self.view.page().scripts().insert(script)
