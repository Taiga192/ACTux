#!/usr/bin/python3
import json
import os
import shutil
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.realpath(__file__))
STATE = ROOT + '/state'
SETTINGS_FILE = STATE + '/settings.json'
CONFIG = STATE + '/triggernometry/config'
PREFIX = STATE + '/triggernometry/prefix'
PLUGIN = ROOT + '/triggernometry/Triggernometry.dll'
RUNNER = ROOT + '/triggers/out/actux-triggers.exe'
LOG = ROOT + '/logs/triggers.log'
WINE_LOG = ROOT + '/logs/triggers-wine.log'
PORT = 10612

USAGE = '''usage: triggers.py start [--if-enabled] [--editor]
       triggers.py stop
       triggers.py status
       triggers.py editor'''


def read_settings():
    try:
        return json.load(open(SETTINGS_FILE))
    except (OSError, ValueError):
        return {}


def enabled():
    return bool(read_settings().get('triggernometry', {}).get('enabled', False))


def overlay_port():
    return int(read_settings().get('port', 10601))


def windows_path(path):
    return 'Z:' + path.replace('/', '\\')


def missing():
    if not os.path.exists(PLUGIN):
        return 'Triggernometry is not downloaded yet: run the updater'
    if not os.path.exists(RUNNER):
        return 'the Triggernometry runner is not built yet: run the updater'
    if not shutil.which('umu-run'):
        return 'umu-run is not installed'
    return None


def request(command, timeout=10, **arguments):
    message = json.dumps({'command': command, **arguments}) + '\n'
    with socket.create_connection(('127.0.0.1', PORT), timeout=timeout) as connection:
        connection.sendall(message.encode())
        data = b''
        while chunk := connection.recv(65536):
            data += chunk
    reply = json.loads(data.decode() or '{}')
    if 'error' in reply:
        raise RuntimeError(reply['error'])
    return reply


def running():
    try:
        request('status', timeout=2)
        return True
    except RuntimeError:
        return True
    except (OSError, ValueError):
        return False


def start(editor=False):
    if running():
        if editor:
            request('editor')
        return None
    problem = missing()
    if problem:
        return problem
    os.makedirs(CONFIG, exist_ok=True)
    os.makedirs(PREFIX, exist_ok=True)
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    environment = dict(
        os.environ,
        WINEPREFIX=PREFIX,
        GAMEID='umu-0',
        PROTON_USE_XALIA='0',
        WINEDEBUG='-all',
    )
    command = [
        'umu-run', RUNNER,
        '--plugin', windows_path(PLUGIN),
        '--config', windows_path(CONFIG),
        '--log', windows_path(LOG),
        '--overlay', f'ws://127.0.0.1:{overlay_port()}/ws',
        '--port', str(PORT),
    ]
    if editor:
        command.append('--editor')
    with open(WINE_LOG, 'w') as output:
        subprocess.Popen(
            command, env=environment, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return None


def stop():
    try:
        request('quit', timeout=5)
    except (OSError, ValueError, RuntimeError):
        return False
    for _ in range(20):
        if not running():
            return True
        time.sleep(0.5)
    return False


def main(arguments):
    command = arguments[0] if arguments else ''
    if command == 'start':
        if '--if-enabled' in arguments and not enabled():
            return 0
        problem = start(editor='--editor' in arguments)
        if problem:
            print(problem, file=sys.stderr)
            return 1
        return 0
    if command == 'stop':
        return 0 if stop() else 1
    if command == 'status':
        try:
            print(json.dumps(request('status'), indent=1))
        except (OSError, ValueError, RuntimeError) as error:
            print('not running', f'({error})')
            return 1
        return 0
    if command == 'editor':
        problem = start(editor=True)
        if problem:
            print(problem, file=sys.stderr)
            return 1
        return 0
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
