#!/usr/bin/python3
import json
import os
import signal
import sys
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.realpath(__file__))
CONFIG_FILE = os.environ.get('ACT_OVERLAYS') or ROOT + '/state/overlays.json'
CONFIG_DIR = os.path.dirname(CONFIG_FILE)
PID_FILE = CONFIG_FILE + '.pid'
RELOAD_FILE = os.path.join(CONFIG_DIR, 'reload-overlays')
ALLOWED_ORIGINS = os.path.join(CONFIG_DIR, 'allowed-origins.txt')
SETTINGS_FILE = ROOT + '/state/settings.json'
GEOMETRY = ('x', 'y', 'w', 'h')
DEFAULT_CONFIG = {
    'screen': '',
    'overlays': [
        {
            'name': 'mopimopi',
            'url': 'http://proxy.iinact.com/overlay/mopimopi/?HOST_PORT=ws://127.0.0.1:10601',
            'x': 40,
            'y': 500,
            'w': 520,
            'h': 320,
            'opacity': 1.0,
            'zoom': 1.0,
            'clickthrough': True,
            'enabled': True,
        },
        {
            'name': 'cactbot',
            'url': 'https://overlayplugin.github.io/cactbot/ui/raidboss/raidboss.html'
            '?alerts=1&timeline=1&OVERLAY_WS=ws://127.0.0.1:10601/ws',
            'x': 700,
            'y': 120,
            'w': 1100,
            'h': 300,
            'opacity': 1.0,
            'zoom': 1.0,
            'clickthrough': True,
            'enabled': True,
        },
    ],
}
OVERLAY_DEFAULTS = {
    'opacity': 1.0,
    'zoom': 1.0,
    'clickthrough': True,
    'enabled': True,
    'x': 0,
    'y': 0,
    'w': 400,
    'h': 300,
}


def log(*parts):
    print(*parts, flush=True)


def running_pid():
    try:
        pid = int(open(PID_FILE).read())
        return pid if b'overlays.py' in open(f'/proc/{pid}/cmdline', 'rb').read() else None
    except (OSError, ValueError):
        return None


def load_config():
    if not os.path.exists(CONFIG_FILE):
        save_config(DEFAULT_CONFIG)
    try:
        return json.load(open(CONFIG_FILE))
    except ValueError:
        return None


def save_config(config):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(CONFIG_FILE + '.tmp', 'w') as file:
        json.dump(config, file, indent=1)
    os.replace(CONFIG_FILE + '.tmp', CONFIG_FILE)


def modified(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


def use_audio_sink():
    try:
        sink = json.load(open(ROOT + '/state/settings.json')).get('audio', {}).get('sink')
    except (OSError, ValueError):
        return
    if sink:
        os.environ['PULSE_SINK'] = sink


def game_font_dirs():
    for entry in os.listdir('/proc'):
        try:
            if not open(f'/proc/{entry}/comm').read().startswith('ffxiv_dx11'):
                continue
            raw = open(f'/proc/{entry}/environ').read()
        except (OSError, ValueError):
            continue
        environment = dict(item.split('=', 1) for item in raw.split('\0') if '=' in item)
        folders = []
        if environment.get('WINEPREFIX'):
            folders.append(os.path.join(environment['WINEPREFIX'], 'drive_c/windows/Fonts'))
        loader = environment.get('WINELOADER', '')
        if '/files/bin/' in loader:
            folders.append(loader.split('/files/bin/')[0] + '/files/share/fonts')
        return folders
    return []


def use_game_fonts():
    folders = game_font_dirs()
    remembered = os.path.join(CONFIG_DIR, 'fonts-dirs.txt')
    if folders:
        open(remembered, 'w').write('\n'.join(folders))
    elif os.path.exists(remembered):
        folders = open(remembered).read().split()
    folders = [folder for folder in folders if os.path.isdir(folder)]
    if not folders:
        return
    config = os.path.join(CONFIG_DIR, 'fonts.conf')
    with open(config, 'w') as file:
        file.write(
            '<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n<fontconfig>\n'
            ' <include ignore_missing="yes">/etc/fonts/fonts.conf</include>\n'
            + ''.join(f' <dir>{folder}</dir>\n' for folder in folders)
            + ' <match target="pattern"><test name="family"><string>Arial Black</string></test>\n'
            '  <edit name="family" mode="assign" binding="strong"><string>Arial</string></edit>\n'
            '  <edit name="weight" mode="assign"><const>black</const></edit></match>\n'
            ' <cachedir>~/.cache/actux-fontconfig</cachedir>\n</fontconfig>\n'
        )
    os.environ['FONTCONFIG_FILE'] = config


if sys.argv[1:] in (['edit'], ['stop']):
    pid = running_pid()
    if not pid:
        raise SystemExit('overlays are not running')
    os.kill(pid, signal.SIGUSR1 if sys.argv[1] == 'edit' else signal.SIGTERM)
    sys.exit()
if running_pid():
    raise SystemExit('already running')

use_audio_sink()
use_game_fonts()
os.environ.setdefault('QT_QPA_PLATFORM', 'wayland')
os.environ['QT_WAYLAND_SHELL_INTEGRATION'] = 'layer-shell'
os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = (
    os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '') + ' --autoplay-policy=no-user-gesture-required'
)

from PySide6.QtCore import ClassInfo, Property, QFileSystemWatcher, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent
from PySide6.QtWebEngineQuick import QQuickWebEngineProfile, QtWebEngineQuick


class Controller(QObject):
    changed = Signal()
    reloadAll = Signal()

    def __init__(self, profile):
        super().__init__()
        self._profile = profile
        self._editing = False
        self._game_focused = True
        self._hide_unfocused = True

    @Property(bool, notify=changed)
    def editing(self):
        return self._editing

    @Property(bool, notify=changed)
    def hidden(self):
        return self._hide_unfocused and not self._game_focused and not self._editing

    @Property(QObject, constant=True)
    def profile(self):
        return self._profile

    def set_editing(self, editing):
        if editing != self._editing:
            self._editing = editing
            self.changed.emit()
            log('edit mode', editing)

    def set_game_focused(self, focused):
        if focused == self._game_focused:
            return
        self._game_focused = focused
        self.changed.emit()
        if focused:
            log('game focused')
        elif self._hide_unfocused:
            log('game not focused: overlays hidden')
        else:
            log('game not focused')

    def set_hide_unfocused(self, hide):
        if hide != self._hide_unfocused:
            self._hide_unfocused = hide
            self.changed.emit()

    def toggle_editing(self, *_):
        config = load_config()
        if config is not None:
            config['editing'] = not self._editing
            save_config(config)

    @Slot(str, str)
    def log(self, name, message):
        log(f'[{name}] {message[:300]}')

    @Slot(str, int, int, int, int)
    def moved(self, name, x, y, width, height):
        config = load_config()
        if config is None:
            return
        for overlay in config['overlays']:
            if overlay['name'] == name:
                overlay.update(x=x, y=y, w=width, h=height)
        save_config(config)

    @Slot(str, str)
    def navigated(self, name, url):
        parts = urlsplit(url)
        if parts.scheme == 'file':
            origin = 'file://'
        elif parts.scheme in ('http', 'https'):
            origin = f'{parts.scheme}://{parts.netloc}'
        else:
            return
        try:
            lines = open(ALLOWED_ORIGINS).read().splitlines()
        except OSError:
            lines = ['# websites allowed to connect; one per line']
        if origin in (line.strip() for line in lines):
            return
        with open(ALLOWED_ORIGINS + '.tmp', 'w') as file:
            file.write('\n'.join(lines + [origin]) + '\n')
        os.replace(ALLOWED_ORIGINS + '.tmp', ALLOWED_ORIGINS)
        log(f'[{name}] moved to {origin}: allowed it to connect')


@ClassInfo({'D-Bus Interface': 'org.actux.Overlays'})
class FocusWatch(QObject):
    SERVICE = 'org.actux.Overlays'
    SCRIPT_NAME = 'actux-focus'
    SCRIPT = '''
function report() {
  var window = workspace.activeWindow;
  var caption = window ? (window.caption || "") : "";
  var windowClass = window ? (window.resourceClass || "") : "";
  var game = caption.indexOf("FINAL FANTASY XIV") === 0 || windowClass.indexOf("ffxiv") >= 0;
  var settings = windowClass === "actux-settings";
  callDBus("org.actux.Overlays", "/", "org.actux.Overlays", "setFocus", game || settings);
}
workspace.windowActivated.connect(report);
report();
'''

    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.bus = QDBusConnection.sessionBus()
        self.loaded = False
        if not self.bus.isConnected() or not self.bus.registerService(self.SERVICE):
            log('focus: no D-Bus service, overlays always visible')
            return
        self.bus.registerObject('/', self, QDBusConnection.ExportAllSlots)
        scripting = self.kwin_scripting()
        if not scripting.isValid():
            log('focus: not KWin, overlays always visible')
            return
        scripting.call('unloadScript', self.SCRIPT_NAME)
        path = os.path.join(CONFIG_DIR, 'kwin-focus.js')
        open(path, 'w').write(self.SCRIPT)
        reply = scripting.call('loadScript', path, self.SCRIPT_NAME)
        script_id = reply.arguments()[0] if reply.arguments() else -1
        if not isinstance(script_id, int) or script_id < 0:
            log('focus: KWin refused the script, overlays always visible')
            return
        QDBusInterface('org.kde.KWin', f'/Scripting/Script{script_id}', 'org.kde.kwin.Script', self.bus).call('run')
        self.loaded = True
        log('focus: watching the active window (KWin)')

    def kwin_scripting(self):
        return QDBusInterface('org.kde.KWin', '/Scripting', 'org.kde.kwin.Scripting', self.bus)

    @Slot(bool)
    def setFocus(self, focused):
        self.controller.set_game_focused(bool(focused))

    def stop(self):
        if self.loaded:
            self.kwin_scripting().call('unloadScript', self.SCRIPT_NAME)


def host_port():
    if os.environ.get('ACT_PORT'):
        return int(os.environ['ACT_PORT'])
    try:
        return int(json.load(open(SETTINGS_FILE)).get('port', 10601))
    except (OSError, ValueError):
        return 10601


def listening(port):
    wanted = f':{port:04X}'
    for table in ('/proc/net/tcp', '/proc/net/tcp6'):
        try:
            lines = open(table).read().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) > 3 and fields[1].endswith(wanted) and fields[3] == '0A':
                return True
    return False


def move_old_storage():
    folder = os.path.expanduser('~/.local/share/overlays.py/QtWebEngine')
    old, new = folder + '/act-native', folder + '/ACTux'
    if os.path.isdir(old) and not os.path.exists(new):
        os.rename(old, new)


def without_geometry(overlay):
    return {key: value for key, value in overlay.items() if key not in GEOMETRY}


class Overlays:
    def __init__(self, app):
        self.app = app
        move_old_storage()
        profile = QQuickWebEngineProfile(app)
        profile.setStorageName('ACTux')
        profile.setOffTheRecord(False)
        self.controller = Controller(profile)
        self.engine = QQmlApplicationEngine()
        self.component = QQmlComponent(self.engine, QUrl.fromLocalFile(ROOT + '/overlay/Overlay.qml'))
        self.windows = {}
        self.applied = {}
        self.config_changed = None
        self.reload_changed = modified(RELOAD_FILE)
        self.port = host_port()
        self.host_up = listening(self.port)
        self.host_timer = QTimer()
        self.host_timer.setInterval(1000)
        self.host_timer.timeout.connect(self.check_host)
        self.host_timer.start()

        self.sync_later = QTimer()
        self.sync_later.setSingleShot(True)
        self.sync_later.setInterval(80)
        self.sync_later.timeout.connect(self.sync)
        self.watcher = QFileSystemWatcher([CONFIG_DIR])
        self.watcher.directoryChanged.connect(self.config_dir_changed)
        self.watcher.directoryChanged.connect(self.check_reload)

    def screen_named(self, name):
        screen = next((s for s in self.app.screens() if s.name() == name), None)
        if name and not screen:
            log('monitor', name, 'not found, using', self.app.primaryScreen().name())
        return screen or self.app.primaryScreen()

    def sync(self):
        config = load_config()
        if config is None:
            return
        self.controller.set_editing(bool(config.get('editing')))
        self.controller.set_hide_unfocused(config.get('hideUnfocused', True))
        default_screen = config.get('screen', '')

        wanted = {}
        for overlay in config.get('overlays', []):
            if not overlay.get('enabled', True) or not overlay.get('name'):
                continue
            if not str(overlay.get('url', '')).startswith(('http://', 'https://', 'file://')):
                log('skipping', overlay['name'])
                continue
            wanted[overlay['name']] = {**OVERLAY_DEFAULTS, **overlay}

        def identity(overlay):
            return overlay['url'], overlay.get('screen') or default_screen

        for name in list(self.windows):
            overlay = wanted.get(name)
            if overlay is None or self.windows[name][1] != identity(overlay):
                window = self.windows.pop(name)[0]
                window.close()
                window.deleteLater()
                log(f'[{name}] closed')

        for name, overlay in wanted.items():
            if name in self.windows:
                self.update_window(self.windows[name][0], name, overlay)
                continue
            screen = self.screen_named(overlay.get('screen') or default_screen)
            window = self.component.createWithInitialProperties(
                {'config': overlay, 'controller': self.controller, 'targetScreen': screen}
            )
            if window is None:
                log(self.component.errorString())
                continue
            window.setScreen(screen)
            window.show()
            log(f'[{name}] on {screen.name()}')
            self.windows[name] = (window, identity(overlay))
            self.applied[name] = overlay

    def update_window(self, window, name, overlay):
        if without_geometry(overlay) != without_geometry(self.applied.get(name, {})):
            window.setProperty('config', overlay)
        for key, prop in (('x', 'px'), ('y', 'py'), ('w', 'width'), ('h', 'height')):
            if window.property(prop) != overlay[key]:
                window.setProperty(prop, overlay[key])
        self.applied[name] = overlay

    def config_dir_changed(self, *_):
        changed = modified(CONFIG_FILE)
        if changed is not None and changed != self.config_changed:
            self.config_changed = changed
            self.sync_later.start()

    def check_reload(self, *_):
        changed = modified(RELOAD_FILE)
        if changed != self.reload_changed:
            self.reload_changed = changed
            log('reloading all overlays (cactbot settings changed)')
            self.controller.reloadAll.emit()

    def check_host(self):
        up = listening(self.port)
        if up and not self.host_up:
            log('host is up: reloading all overlays')
            self.controller.reloadAll.emit()
        self.host_up = up


def main():
    QtWebEngineQuick.initialize()
    app = QGuiApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    overlays = Overlays(app)

    config = load_config() or DEFAULT_CONFIG
    if config.get('editing'):
        config['editing'] = False
        save_config(config)
    overlays.sync()
    overlays.config_dir_changed()

    open(PID_FILE, 'w').write(str(os.getpid()))
    signal.signal(signal.SIGUSR1, overlays.controller.toggle_editing)
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    signal.signal(signal.SIGINT, lambda *_: app.quit())

    host = os.environ.get('ACT_HOST_PID')

    def quit_without_host():
        if host and not os.path.isdir('/proc/' + host):
            app.quit()

    timer = QTimer()
    timer.timeout.connect(quit_without_host)
    timer.start(200)
    focus = FocusWatch(overlays.controller)
    exit_code = app.exec()
    focus.stop()
    overlays.windows.clear()
    try:
        os.unlink(PID_FILE)
    except OSError:
        pass
    os._exit(exit_code)


main()
