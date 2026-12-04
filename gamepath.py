import glob
import os

ROOT = os.path.dirname(os.path.realpath(__file__))
REMEMBERED = ROOT + '/state/gamedir.txt'
HOME = os.path.expanduser('~')
GAME_FOLDER = 'FINAL FANTASY XIV - A Realm Reborn/game'
STEAM_FOLDER = 'steamapps/common/FINAL FANTASY XIV Online/game'
CANDIDATES = [
    HOME + '/.xlcore/ffxiv/game',
    HOME + '/.local/share/xlcore/ffxiv/game',
    HOME + '/.var/app/dev.goats.xivlauncher/data/xlcore/ffxiv/game',
    HOME + '/.local/share/Steam/' + STEAM_FOLDER,
    HOME + '/.steam/steam/' + STEAM_FOLDER,
    HOME + '/.var/app/com.valvesoftware.Steam/data/Steam/' + STEAM_FOLDER,
    HOME + '/Games/final-fantasy-xiv-online/drive_c/Program Files (x86)/SquareEnix/' + GAME_FOLDER,
]
PROTON_PREFIXES = HOME + '/.local/share/Steam/steamapps/compatdata/*/pfx/drive_c/Program Files (x86)/SquareEnix/'


def is_game_dir(folder):
    if not folder:
        return False
    return os.path.isfile(os.path.join(folder, 'ffxiv_dx11.exe')) and os.path.isfile(
        os.path.join(folder, 'ffxivgame.ver')
    )


def running_game_dir():
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            if not open(f'/proc/{entry}/comm').read().startswith('ffxiv_dx11'):
                continue
            for line in open(f'/proc/{entry}/maps'):
                fields = line.split(None, 5)
                if len(fields) == 6 and fields[5].strip().endswith('/ffxiv_dx11.exe'):
                    return os.path.dirname(fields[5].strip())
        except OSError:
            pass
    return None


def remember(folder):
    try:
        os.makedirs(os.path.dirname(REMEMBERED), exist_ok=True)
        if not os.path.exists(REMEMBERED) or open(REMEMBERED).read().strip() != folder:
            open(REMEMBERED, 'w').write(folder + '\n')
    except OSError:
        pass


def game_dir():
    exe = os.environ.get('FFXIV_EXE')
    if exe:
        folder = os.path.dirname(exe)
        return folder if is_game_dir(folder) else None

    folder = running_game_dir()
    if is_game_dir(folder):
        remember(folder)
        return folder

    try:
        folder = open(REMEMBERED).read().strip()
        if is_game_dir(folder):
            return folder
    except OSError:
        pass

    for folder in CANDIDATES + glob.glob(PROTON_PREFIXES + GAME_FOLDER):
        if is_game_dir(folder):
            return folder
    return None


def game_version(folder=None):
    folder = folder or game_dir()
    if not folder:
        return None
    try:
        return open(os.path.join(folder, 'ffxivgame.ver')).read().strip()
    except OSError:
        return None
