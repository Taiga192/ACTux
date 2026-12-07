import json
import os
import socket
import subprocess
import time
from urllib.parse import urlsplit

from paths import LOGS, ROOT, SETTINGS_FILE, STATE

OVERLAYS_FILE = STATE + '/overlays.json'
ORIGINS_FILE = STATE + '/allowed-origins.txt'
PID_FILE = STATE + '/settings.pid'
HOST_LOG = LOGS + '/host.log'
HISTORY_FILE = LOGS + '/encounters.jsonl'
APP_NAME = 'ACTux'

DEFAULTS = {
    'audio': {'sink': '', 'volume': 100, 'mute': False},
    'tts': {'engine': 'google', 'lang': 'en', 'speed': 1.0, 'voice': '', 'piperModel': ''},
    'port': 10601,
    'encounterTimeout': 6,
    'recording': True,
    'keepCapturesDays': 0,
    'keepLogsDays': 0,
    'parseFilter': 'party',
    'antiAfk': False,
    'antiAfkSeconds': 120,
    'triggernometry': {'enabled': False},
    'autoUpdate': True,
}


def origin_of(url):
    parts = urlsplit(url)
    if parts.scheme == 'file':
        return 'file://'
    if parts.scheme in ('http', 'https'):
        return f'{parts.scheme}://{parts.netloc}'
    return None


def allow_origin(url):
    origin = origin_of(url)
    if not origin:
        return False
    if os.path.exists(ORIGINS_FILE):
        lines = open(ORIGINS_FILE).read().splitlines()
    else:
        lines = ['# websites allowed to connect; one per line']
    if origin in (line.strip() for line in lines):
        return False
    with open(ORIGINS_FILE + '.tmp', 'w') as file:
        file.write('\n'.join(lines + [origin]) + '\n')
    os.replace(ORIGINS_FILE + '.tmp', ORIGINS_FILE)
    return True


def read_json(path, default):
    try:
        return json.load(open(path))
    except (OSError, ValueError):
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(data, indent=1)
    with open(path + '.tmp', 'w') as file:
        file.write(text)
    os.replace(path + '.tmp', path)
    return text


def load_settings():
    settings = json.loads(json.dumps(DEFAULTS))
    for key, value in read_json(SETTINGS_FILE, {}).items():
        if isinstance(value, dict) and isinstance(settings.get(key), dict):
            settings[key].update(value)
        else:
            settings[key] = value
    return settings


def processes():
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            yield int(entry), open(f'/proc/{entry}/cmdline', 'rb').read().split(b'\0')
        except OSError:
            pass


def host_pid():
    for pid, arguments in processes():
        if any(a.endswith(b'acthost.dll') for a in arguments) and b'live' in arguments:
            return pid
    return None


def game_running():
    return any(any(a.lower().endswith(b'ffxiv_dx11.exe') for a in arguments) for _, arguments in processes())


def pid_from_file(path, script):
    try:
        pid = int(open(path).read())
        return pid if script.encode() in open(f'/proc/{pid}/cmdline', 'rb').read() else None
    except (OSError, ValueError):
        return None


def overlays_pid():
    return pid_from_file(OVERLAYS_FILE + '.pid', 'overlays.py')


def settings_pid():
    return pid_from_file(PID_FILE, 'settings.py')


def host_answers(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.3):
            return True
    except OSError:
        return False


def start_host():
    subprocess.Popen(
        [ROOT + '/start.sh'],
        cwd=ROOT,
        env={**os.environ, 'ACT_NO_SETTINGS': '1'},
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def log_folder(settings):
    folder = str(settings.get('logFolder') or '').strip()
    return os.path.expanduser(folder) if folder else LOGS


def open_path(path):
    subprocess.Popen(['xdg-open', path])


def installed(*names):
    folders = os.environ.get('PATH', '').split(':')
    return any(os.access(os.path.join(folder, name), os.X_OK) for name in names for folder in folders)


def number(value):
    try:
        return float(str(value).rstrip('%').replace(',', ''))
    except ValueError:
        return 0.0


def wait_until_gone(get_pid):
    for _ in range(50):
        if not get_pid():
            break
        time.sleep(0.1)


def in_combat():
    try:
        return host_pid() is not None and open(STATE + '/combat.txt').read().strip() == '1'
    except OSError:
        return False
