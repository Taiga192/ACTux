#!/usr/bin/python3
import os
import signal
import subprocess
import sys
import time

import gamepath
import notifications

ROOT = os.path.dirname(os.path.realpath(__file__))
STATE = ROOT + '/state'
PID_FILE = STATE + '/autoupdate.pid'
NOTIFIED = STATE + '/autoupdate-notified.txt'
LOG = ROOT + '/logs/autoupdate.log'

CHECK_EVERY = 30 * 60
CHECK_WHILE_BROKEN = 10 * 60
TICK = 30


def log(line):
    with open(LOG, 'a') as output:
        output.write(time.strftime('%Y-%m-%d %H:%M:%S ') + line + '\n')


def running_pid():
    try:
        pid = int(open(PID_FILE).read())
        return pid if pid != os.getpid() and b'autoupdate.py' in open(f'/proc/{pid}/cmdline', 'rb').read() else None
    except (OSError, ValueError):
        return None


def remembered():
    try:
        return open(NOTIFIED).read()
    except OSError:
        return ''


def remember(text):
    open(NOTIFIED, 'w').write(text)


def what_is_new(lines):
    names = []
    for line in lines:
        words = line.split()
        if 'installed' in words and 'latest' in words:
            installed = words[words.index('installed') + 1]
            latest = words[words.index('latest') + 1]
            if installed != latest:
                names.append({'ravahn': 'the parser'}.get(words[0], words[0]))
        elif 'new changes on GitHub' in line:
            names.append('ACTux')
    return names


def check():
    try:
        result = subprocess.run(
            [sys.executable, ROOT + '/update.py', '--check'],
            cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600,
        )
    except (OSError, subprocess.SubprocessError) as error:
        log(f'check failed: {error}')
        return None
    lines = result.stdout.splitlines()
    log(f'checked: {lines[-1] if lines else result.returncode}')
    if result.returncode != 10:
        return result.returncode
    found = '\n'.join(line.strip() for line in lines if ' latest ' in line or 'new changes on GitHub' in line)
    if found != remembered():
        remember(found)
        names = what_is_new(lines) or ['ACTux']
        notifications.add(
            'Update ready',
            'New version of ' + ', '.join(names) + '. Restart ACTux to install it, '
            'or it installs the next time you start ACTux.',
            action='restart',
            key='update',
        )
    return 10


def main():
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    if running_pid():
        return 0
    open(PID_FILE, 'w').write(str(os.getpid()))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    host = os.environ.get('ACT_HOST_PID')

    notifications.dismiss_key('update')
    remember('')
    version = gamepath.game_version()
    last_check = time.time()
    last_result = 0
    try:
        while not host or os.path.isdir('/proc/' + host):
            time.sleep(TICK)
            current = gamepath.game_version()
            patched = bool(current and version and current != version)
            interval = CHECK_WHILE_BROKEN if last_result == 3 else CHECK_EVERY
            if not patched and time.time() - last_check < interval:
                continue
            if patched:
                log(f'game version changed: {version} -> {current}')
            version = current or version
            last_check = time.time()
            last_result = check()
            if patched and last_result == 3:
                notifications.add(
                    'Game patched',
                    'The parser does not support this game version yet. ACTux checks every 10 minutes '
                    'and tells you here when an update is out.',
                    key='patch',
                )
            elif last_result in (0, 10):
                notifications.dismiss_key('patch')
    finally:
        try:
            if int(open(PID_FILE).read()) == os.getpid():
                os.unlink(PID_FILE)
        except (OSError, ValueError):
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
