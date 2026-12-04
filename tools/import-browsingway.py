#!/usr/bin/python3
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
XLCORE_CANDIDATES = ('~/.xlcore', '~/.var/app/dev.goats.xivlauncher/data/xlcore')
XLCORE = next((p for p in map(os.path.expanduser, XLCORE_CANDIDATES) if os.path.isdir(p)), '')
BROWSINGWAY = XLCORE + '/pluginConfigs/Browsingway'
OUR_PROFILE = os.environ.get('ACT_WEBPROFILE') or os.path.expanduser(
    '~/.local/share/overlays.py/QtWebEngine/act-native'
)
FORCED_ORIGIN = os.environ.get('BW_ORIGIN')
USAGE = '''usage:
  tools/import-browsingway.py list              Browsingway overlays and what they stored
  tools/import-browsingway.py import <word>     copy into act-native's overlay matching <word> in its URL or name'''

READ_STORAGE = 'JSON.stringify(Object.fromEntries(Object.keys(localStorage).map(k => [k, localStorage.getItem(k)])))'
WRITE_STORAGE = '''(() => {
  const values = %s, old = {};
  for (const key of Object.keys(values)) {
    old[key] = localStorage.getItem(key);
    localStorage.setItem(key, values[key]);
  }
  const ok = Object.keys(values).every(key => localStorage.getItem(key) === values[key]);
  return JSON.stringify({old: old, ok: ok});
})()'''


def browsingway_overlays():
    try:
        return json.load(open(BROWSINGWAY + '.json')).get('Inlays', [])
    except (OSError, ValueError):
        raise SystemExit('Browsingway config not found: ' + BROWSINGWAY + '.json')


def origin_of(url):
    parts = urlsplit(url)
    return f'{parts.scheme}://{parts.netloc}'


def run_in_browser(storage, origin, script):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile

    app = QGuiApplication.instance() or QGuiApplication(['import'])
    profile = QWebEngineProfile(os.path.basename(storage))
    profile.setPersistentStoragePath(storage)
    profile.setHttpCacheType(QWebEngineProfile.NoCache)
    page = QWebEnginePage(profile)
    result = {}

    def finished(value):
        result.setdefault('value', value)
        QTimer.singleShot(1500, app.quit)

    page.loadFinished.connect(lambda ok: page.runJavaScript(script, 0, finished))
    page.setUrl(QUrl(origin + '/act-native-import-' + os.urandom(4).hex()))
    QTimer.singleShot(30000, app.quit)
    app.exec()
    del page
    del profile
    return result.get('value')


def read_storage(overlay):
    source = os.path.join(BROWSINGWAY, 'cef-cache', overlay['Name'], 'Local Storage')
    if not os.path.isdir(source):
        return {}
    copy = tempfile.mkdtemp(prefix='bw-')
    shutil.copytree(source, os.path.join(copy, 'Local Storage'))
    try:
        origin = FORCED_ORIGIN or origin_of(overlay['Url'])
        return json.loads(run_in_browser(copy, origin, READ_STORAGE) or '{}')
    finally:
        shutil.rmtree(copy, ignore_errors=True)


def pick(word):
    overlays = browsingway_overlays()
    matches = [o for o in overlays if o['Guid'] == word]
    if not matches:
        lower = word.lower()
        matches = [o for o in overlays if lower in o['Url'].lower() or lower in o['Name'].lower()]
    if len(matches) != 1:
        names = ', '.join(o['Name'] for o in matches)
        raise SystemExit(f'{len(matches)} Browsingway overlays match "{word}": ' + names)
    return matches[0]


def browser_step(*arguments):
    command = [sys.executable, os.path.realpath(__file__), *arguments]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    answers = [line for line in result.stdout.splitlines() if line.startswith('RESULT ')]
    if not answers:
        last_error = (result.stderr.strip().splitlines() or ['?'])[-1]
        raise SystemExit(f'browser step failed ({result.returncode}): ' + last_error)
    return json.loads(answers[-1][len('RESULT ') :])


def read_any_scheme(overlay):
    host = urlsplit(overlay['Url']).netloc
    best = {}
    for scheme in ('https', 'http'):
        os.environ['BW_ORIGIN'] = f'{scheme}://{host}'
        stored = browser_step('_read', overlay['Guid'])
        if len(stored) > len(best):
            best = stored
    os.environ.pop('BW_ORIGIN', None)
    return best


def overlays_pid():
    try:
        pid = int(open(ROOT + '/state/overlays.json.pid').read())
        return pid if b'overlays.py' in open(f'/proc/{pid}/cmdline', 'rb').read() else None
    except (OSError, ValueError):
        return None


def host_pid():
    for entry in os.listdir('/proc'):
        try:
            arguments = open(f'/proc/{entry}/cmdline', 'rb').read().split(b'\0')
            if any(a.endswith(b'acthost.dll') for a in arguments) and b'live' in arguments:
                return int(entry)
        except (OSError, ValueError):
            pass
    return None


def window_geometry(guid):
    try:
        lines = open(XLCORE + '/dalamudUI.ini').read().splitlines()
    except OSError:
        return None
    for index, line in enumerate(lines):
        if line.strip() != f'[Window][###{guid}]':
            continue
        geometry = {}
        for entry in lines[index + 1 : index + 6]:
            if entry.startswith('Pos='):
                geometry['x'], geometry['y'] = (max(0, int(v)) for v in entry[4:].split(','))
            if entry.startswith('Size='):
                geometry['w'], geometry['h'] = (int(v) for v in entry[5:].split(','))
        return geometry if len(geometry) == 4 else None
    return None


def stop_overlays(pid):
    print('stopping the overlays (their browser profile has to be free)…', flush=True)
    os.kill(pid, signal.SIGTERM)
    for _ in range(100):
        if not overlays_pid():
            break
        time.sleep(0.1)
    time.sleep(1)


def start_overlays():
    environment = dict(os.environ)
    for name in ('BW_ORIGIN', 'BW_DATA', 'QT_QPA_PLATFORM'):
        environment.pop(name, None)
    host = host_pid()
    if host:
        environment['ACT_HOST_PID'] = str(host)
    subprocess.Popen(
        [ROOT + '/overlays.py'],
        cwd=ROOT,
        env=environment,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=open(ROOT + '/logs/overlays.log', 'w'),
        stderr=subprocess.STDOUT,
    )
    print('overlays started again', flush=True)


def import_overlay(word):
    source = pick(word)
    stored = read_any_scheme(source)
    if not stored:
        raise SystemExit(f"Browsingway has nothing saved for {source['Name']}")
    config = json.load(open(ROOT + '/state/overlays.json'))
    lower = word.lower()
    matches = [o for o in config['overlays'] if lower in o.get('url', '').lower() or lower in o['name'].lower()]
    if len(matches) != 1:
        raise SystemExit(
            f'{len(matches)} act-native overlays match "{word}"; add the overlay first (Settings → Overlays)'
        )
    target = matches[0]
    origin = origin_of(target['url'])

    was_running = overlays_pid()
    if was_running:
        stop_overlays(was_running)
    os.environ['BW_ORIGIN'] = origin
    os.environ['BW_DATA'] = json.dumps(stored)
    previous = browser_step('_write')
    backup = ROOT + time.strftime('/state/import-backup-%Y%m%d_%H%M%S.json')
    json.dump({'origin': origin, 'localStorage': previous, 'overlay': dict(target)}, open(backup, 'w'), indent=1)

    geometry = window_geometry(source['Guid'])
    if geometry:
        target.update(geometry)
        json.dump(config, open(ROOT + '/state/overlays.json', 'w'), indent=1)

    entries = 'entry' if len(stored) == 1 else 'entries'
    message = f"copied {len(stored)} saved {entries} ({', '.join(stored)}) into {target['name']} ({origin})"
    if geometry:
        message += f", position {geometry['x']},{geometry['y']} size {geometry['w']}x{geometry['h']}"
    print(message + f'\nprevious values saved in {backup}')
    if was_running:
        start_overlays()


def list_overlays():
    for overlay in browsingway_overlays():
        stored = read_any_scheme(overlay)
        sizes = ', '.join(f'{key} ({len(value)} chars)' for key, value in stored.items())
        print(f"{overlay['Name']}: {overlay['Url']}\n   {len(stored)} saved entries: " + sizes)


def main(arguments):
    command = arguments[:1]
    if command == ['_read']:
        print('RESULT ' + json.dumps(read_storage(pick(arguments[1]))), flush=True)
        os._exit(0)
    if command == ['_write']:
        script = WRITE_STORAGE % os.environ['BW_DATA']
        result = json.loads(run_in_browser(OUR_PROFILE, os.environ['BW_ORIGIN'], script) or '{}')
        if not result.get('ok'):
            print('write failed', flush=True)
            os._exit(1)
        print('RESULT ' + json.dumps(result['old']), flush=True)
        os._exit(0)
    if command == ['import'] and len(arguments) > 1:
        import_overlay(arguments[1])
    elif command == ['list']:
        list_overlays()
    else:
        raise SystemExit(USAGE)


if __name__ == '__main__':
    main(sys.argv[1:])
