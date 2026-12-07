#!/usr/bin/python3
import os
import signal
import subprocess
import sys
import time

import triggers

ROOT = os.path.dirname(os.path.realpath(__file__))
STATE = ROOT + '/state'
LOG = ROOT + '/logs/restart.log'


def log(line):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, 'a') as output:
        output.write(time.strftime('%Y-%m-%d %H:%M:%S ') + line + '\n')


def processes():
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            yield int(entry), open(f'/proc/{entry}/cmdline', 'rb').read().split(b'\0')
        except OSError:
            pass


def working_folder(pid):
    try:
        return os.readlink(f'/proc/{pid}/cwd')
    except OSError:
        return ''


def host_pids():
    return [
        pid
        for pid, arguments in processes()
        if any(a.endswith(b'acthost.dll') for a in arguments) and b'live' in arguments
        and working_folder(pid) == ROOT + '/host'
    ]


def script_pids(name):
    wanted = os.path.join(ROOT, name)
    found = []
    for pid, arguments in processes():
        if pid == os.getpid() or len(arguments) < 2 or b'python' not in os.path.basename(arguments[0]):
            continue
        script = arguments[1].decode(errors='replace')
        if os.path.realpath(os.path.join(working_folder(pid), script)) == wanted:
            found.append(pid)
    return found


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        return open(f'/proc/{pid}/stat').read().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError:
        return False


def stop(pids, what, seconds=20):
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.time() + seconds
    while time.time() < deadline:
        if not any(alive(pid) for pid in pids):
            return
        time.sleep(0.25)
    for pid in pids:
        if alive(pid):
            log(f'{what} ({pid}) did not stop: killing it')
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def wait_for(pids, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline and any(alive(pid) for pid in pids):
        time.sleep(0.25)


def restart(reason, update=False):
    log('restarting ACTux: ' + reason)
    settings = script_pids('settings.py')
    overlays = script_pids('overlays.py')
    if not triggers.stop():
        log('Triggernometry was not running or did not answer')
    stop(script_pids('autoupdate.py'), 'update watcher', 5)
    stop(settings, 'settings')
    stop(script_pids('antiafk.py'), 'anti-AFK', 10)
    stop(host_pids(), 'host', 30)
    wait_for(overlays, 10)
    stop(overlays, 'overlays', 10)

    environment = dict(os.environ)
    environment.pop('ACT_HOST_PID', None)
    environment.pop('ACT_UPDATE_NOW', None)
    if update:
        environment['ACT_UPDATE_NOW'] = '1'
    if settings:
        environment.pop('ACT_NO_SETTINGS', None)
    else:
        environment['ACT_NO_SETTINGS'] = '1'
    subprocess.Popen(
        [ROOT + '/start.sh'],
        cwd=ROOT,
        env=environment,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    log('started again')


def detach(reason, update=False):
    subprocess.Popen(
        [sys.executable, os.path.realpath(__file__), *(['--update'] if update else []), reason],
        cwd=ROOT,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


if __name__ == '__main__':
    arguments = sys.argv[1:]
    update = '--update' in arguments
    reason = ' '.join(argument for argument in arguments if argument != '--update')
    restart(reason or 'asked to', update)
