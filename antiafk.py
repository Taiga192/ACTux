#!/usr/bin/python3
import json
import os
import signal
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.realpath(__file__))
STATE = ROOT + '/state'
SETTINGS_FILE = STATE + '/settings.json'
PID_FILE = STATE + '/antiafk.pid'
HEARTBEAT_FILE = STATE + '/antiafk.beat'
STATUS_FILE = STATE + '/antiafk.status'
BRIDGE_EXE = ROOT + '/bridge/out/actbridge.exe'
WINE_VARIABLES = ('WINE', 'PROTON', 'UMU', 'STEAM_COMPAT')
WINE_NAMES = ('GAMEID', 'STORE')

status = {'state': 'starting', 'last': '', 'presses': 0}


def read_settings():
    try:
        settings = json.load(open(SETTINGS_FILE))
    except (OSError, ValueError):
        settings = {}
    enabled = bool(settings.get('antiAfk', False))
    seconds = int(settings.get('antiAfkSeconds', 120) or 120)
    return enabled, seconds


def running_pid():
    try:
        pid = int(open(PID_FILE).read())
        command_line = open(f'/proc/{pid}/cmdline', 'rb').read()
        return pid if b'antiafk.py' in command_line else None
    except (OSError, ValueError):
        return None


def game_pid():
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            if open(f'/proc/{entry}/comm').read().strip() == 'ffxiv_dx11.exe':
                return int(entry)
        except OSError:
            pass
    return None


def environment_of(pid):
    try:
        raw = open(f'/proc/{pid}/environ', 'rb').read().decode(errors='replace')
    except OSError:
        return {}
    return dict(item.split('=', 1) for item in raw.split('\0') if '=' in item)


def parent_of(pid):
    try:
        stat = open(f'/proc/{pid}/stat').read()
        return int(stat[stat.rindex(')') + 2 :].split(' ')[1])
    except (OSError, ValueError):
        return 0


def is_wine_variable(name):
    return name.startswith(WINE_VARIABLES) or name in WINE_NAMES


def game_environment(pid):
    current = pid
    for _ in range(30):
        if current <= 1:
            break
        try:
            command_line = open(f'/proc/{current}/cmdline', 'rb').read()
        except OSError:
            break
        if b'umu-run' in command_line:
            environment = environment_of(current)
            if 'WINEPREFIX' in environment:
                return environment
        current = parent_of(current)

    game = environment_of(pid)
    result = {'PROTON_VERB': 'runinprefix', 'STORE': 'none'}
    prefix = game.get('WINEPREFIX', '').rstrip('/')
    if prefix:
        result['WINEPREFIX'] = prefix[:-4] if prefix.endswith('/pfx') else prefix
    loader = game.get('WINELOADER', '')
    if '/files/bin/' in loader:
        result['PROTONPATH'] = loader[: loader.index('/files/bin/')]
    return result


def windows_path(path):
    return 'Z:' + path.replace('/', '\\')


def set_status(**values):
    status.update(values, time=time.time())
    try:
        with open(STATUS_FILE + '.tmp', 'w') as file:
            json.dump(status, file)
        os.replace(STATUS_FILE + '.tmp', STATUS_FILE)
    except OSError:
        pass


def log(line):
    with open(ROOT + '/logs/antiafk.log', 'a') as file:
        file.write(time.strftime('%Y-%m-%d %H:%M:%S ') + line + '\n')


def touch_heartbeat():
    with open(HEARTBEAT_FILE, 'a'):
        pass
    os.utime(HEARTBEAT_FILE)


def start_bridge(pid, seconds):
    game = game_environment(pid)
    if 'WINEPREFIX' not in game:
        set_status(state='error', last="can't find the game's Wine prefix")
        return None
    environment = {name: value for name, value in os.environ.items() if not is_wine_variable(name)}
    environment.update({name: value for name, value in game.items() if is_wine_variable(name)})
    environment.update(WINEDEBUG='-all', PROTON_LOG='0')
    process = subprocess.Popen(
        ['umu-run', BRIDGE_EXE, 'afk', windows_path(HEARTBEAT_FILE), str(seconds)],
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )

    def read_output():
        for raw in process.stdout:
            line = raw.decode(errors='replace').rstrip()
            if not line:
                continue
            log(line)
            if line.startswith('actbridge: '):
                message = line[len('actbridge: ') :]
                set_status(last=message, presses=status['presses'] + message.startswith('pressed'))

    threading.Thread(target=read_output, daemon=True).start()
    return process


def stop_bridge(process):
    try:
        os.unlink(HEARTBEAT_FILE)
    except OSError:
        pass
    if process and process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except OSError:
            pass


def main():
    os.makedirs(STATE, exist_ok=True)
    os.makedirs(ROOT + '/logs', exist_ok=True)
    if running_pid():
        return 0
    if not read_settings()[0]:
        set_status(state='off')
        return 0
    open(PID_FILE, 'w').write(str(os.getpid()))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))

    bridge = None
    bridge_seconds = None
    retry_at = 0.0
    try:
        while True:
            enabled, seconds = read_settings()
            if not enabled:
                set_status(state='off')
                log('switched off')
                return 0
            pid = game_pid()
            if not pid:
                if bridge:
                    stop_bridge(bridge)
                    bridge = None
                set_status(state='waiting', last='waiting for the game')
            else:
                touch_heartbeat()
                if bridge and bridge_seconds != seconds:
                    stop_bridge(bridge)
                    bridge = None
                    time.sleep(3)
                if bridge and bridge.poll() is not None:
                    log(f'actbridge ended ({bridge.returncode})')
                    bridge = None
                    retry_at = time.time() + 30
                if not bridge and time.time() >= retry_at:
                    if not os.path.exists(BRIDGE_EXE):
                        set_status(state='error', last='bridge/out/actbridge.exe missing (run ./update.py)')
                    else:
                        touch_heartbeat()
                        bridge = start_bridge(pid, seconds)
                        bridge_seconds = seconds
                        if bridge:
                            log(f'started (game pid {pid}, every {seconds} s)')
                            set_status(state='on')
            time.sleep(3)
    finally:
        stop_bridge(bridge)
        try:
            os.unlink(PID_FILE)
        except OSError:
            pass


if __name__ == '__main__':
    sys.exit(main())
