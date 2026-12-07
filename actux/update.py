#!/usr/bin/python3
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

import gamepath
import notifications
from paths import APP, ROOT, SETTINGS_FILE, STATE

INSTALLED = STATE + '/installed.json'
PREVIOUS = STATE + '/previous'
STAGING = STATE + '/staging'

RAVAHN_RELEASE = 'https://api.github.com/repos/ravahn/FFXIV_ACT_Plugin/releases/latest'
UNSCRAMBLER_HEAD = 'https://api.github.com/repos/perchbirdd/Unscrambler/commits/HEAD'
DEUCALION_RELEASE = 'https://api.github.com/repos/ff14wed/deucalion/releases/latest'
TRIGGERNOMETRY_RELEASE = 'https://api.github.com/repos/paissaheavyindustries/Triggernometry/releases/latest'
EXTRA_OPCODES = (
    'https://raw.githubusercontent.com/OverlayPlugin/OverlayPlugin/main/OverlayPlugin.Core/resources/opcodes.jsonc'
)
MAX_DOWNLOAD = 80 << 20
AUTOMATIC = '--auto' in sys.argv


def download(url):
    if not url.startswith('https://'):
        raise SystemExit('refusing non-https ' + url)
    request = urllib.request.Request(url, headers={'User-Agent': 'actux-updater'})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read(MAX_DOWNLOAD + 1)
    if len(data) > MAX_DOWNLOAD:
        raise SystemExit('download too large')
    return data


def load_installed():
    return json.load(open(INSTALLED)) if os.path.exists(INSTALLED) else {}


def save_installed(installed):
    os.makedirs(os.path.dirname(INSTALLED), exist_ok=True)
    with open(INSTALLED + '.tmp', 'w') as file:
        json.dump(installed, file, indent=1)
    os.replace(INSTALLED + '.tmp', INSTALLED)


def run(*command, **options):
    return subprocess.run(command, capture_output=True, text=True, **options)


def ask(question, automatic_answer=False):
    if AUTOMATIC:
        print(question, 'yes' if automatic_answer else 'no')
        return automatic_answer
    return input(question + ' [y/N] ').strip().lower() == 'y'


def notify(text):
    print(text, flush=True)
    if not AUTOMATIC:
        return
    notifications.add('Updates', text)
    if shutil.which('notify-send'):
        run('notify-send', '--app-name=ACTux', '--icon=applications-games', 'ACTux', text)


def automatic_updates_enabled():
    if os.environ.get('ACT_UPDATE_NOW'):
        return True
    try:
        return bool(json.load(open(SETTINGS_FILE)).get('autoUpdate', True))
    except (OSError, ValueError):
        return True


def git(*arguments):
    environment = dict(os.environ, GIT_TERMINAL_PROMPT='0')
    return subprocess.run(['git', '-C', ROOT, *arguments], capture_output=True, text=True, env=environment, timeout=120)


def update_actux():
    if not os.path.isdir(ROOT + '/.git') or not shutil.which('git'):
        return False
    if git('status', '--porcelain', '--untracked-files=no').stdout.strip():
        print('ACTux: there are local changes, not updating it')
        return False
    if git('fetch', '--quiet').returncode:
        print('ACTux: GitHub not reachable, not updating it')
        return False
    head = git('rev-parse', 'HEAD').stdout.strip()
    upstream = git('rev-parse', '@{upstream}')
    if upstream.returncode:
        return False
    upstream = upstream.stdout.strip()
    if head == upstream:
        print('ACTux up to date')
        return False
    if git('merge-base', '--is-ancestor', 'HEAD', '@{upstream}').returncode:
        print('ACTux: this copy has commits that are not on GitHub, not updating it')
        return False
    result = git('merge', '--ff-only', '--quiet', '@{upstream}')
    if result.returncode:
        print('ACTux: update failed, staying on this version\n' + result.stdout + result.stderr)
        return False
    log = git('log', '--format=  %s', f'{head}..{upstream}').stdout.rstrip()
    print(f'ACTux updated {head[:7]} -> {upstream[:7]}:\n{log}')
    return True


def actux_changes_waiting():
    if not os.path.isdir(ROOT + '/.git') or not shutil.which('git'):
        return 0
    if git('status', '--porcelain', '--untracked-files=no').stdout.strip():
        return 0
    if git('fetch', '--quiet').returncode:
        return 0
    if git('merge-base', '--is-ancestor', 'HEAD', '@{upstream}').returncode:
        return 0
    count = git('rev-list', '--count', 'HEAD..@{upstream}')
    return int(count.stdout.strip() or 0) if count.returncode == 0 else 0


def host_outdated():
    built = ROOT + '/host/out-new/acthost.dll'
    if not os.path.exists(built) or os.path.exists(ROOT + '/host/out-next/acthost.dll'):
        return False
    folder = ROOT + '/host'
    sources = [os.path.join(folder, name) for name in os.listdir(folder) if name.endswith(('.cs', '.csproj'))]
    return bool(sources) and os.path.getmtime(built) < max(map(os.path.getmtime, sources))


def rebuild_after_update():
    ok, output = build(ROOT, 'out-next')
    if not ok:
        shutil.rmtree(ROOT + '/host/out-next', ignore_errors=True)
        notify('The ACTux update could not be built, the previous version keeps running. Details: logs/update.log')
        print(output)
        return
    for builder in (build_bridge, build_triggers):
        ok, output = builder()
        if not ok:
            print(output)
    notify('ACTux was updated to the latest version.')


def build(root, output='out-new'):
    if os.path.realpath(root) == os.path.realpath(ROOT):
        shutil.rmtree(root + '/host/out-next', ignore_errors=True)
    commands = [
        ['gcc', '-O2', '-shared', '-fPIC', '-o', root + '/native/libk32.so', root + '/native/k32.c'],
        ['gcc', '-O2', '-shared', '-fPIC', '-o', root + '/native/liboodle.so', root + '/native/oodle.c'],
        ['dotnet', 'build', root + '/host/host.csproj', '-v', 'q', '-nologo', '-o', root + '/host/' + output],
    ]
    for command in commands:
        result = run(*command, cwd=root)
        if result.returncode:
            return False, (result.stdout + result.stderr)[-1500:]
    return True, ''


def build_bridge():
    exe = ROOT + '/bridge/out/actbridge.exe'
    sources = [ROOT + '/bridge/Program.cs', ROOT + '/bridge/bridge.csproj']
    if os.path.exists(exe) and os.path.getmtime(exe) >= max(map(os.path.getmtime, sources)):
        return True, ''
    print('building the Deucalion bridge (bridge/out/actbridge.exe)…', flush=True)
    project = ROOT + '/bridge/bridge.csproj'
    result = run('dotnet', 'publish', project, '-c', 'Release', '-o', ROOT + '/bridge/out', '-v', 'q', '-nologo')
    return result.returncode == 0, (result.stdout + result.stderr)[-1500:]


def build_triggers():
    if not os.path.exists(ROOT + '/triggernometry/Triggernometry.dll'):
        return True, ''
    exe = ROOT + '/triggers/out/actux-triggers.exe'
    sources = [os.path.join(ROOT, 'triggers', name) for name in os.listdir(ROOT + '/triggers') if name.endswith(('.cs', '.csproj'))]
    if os.path.exists(exe) and os.path.getmtime(exe) >= max(map(os.path.getmtime, sources)):
        return True, ''
    print('building the Triggernometry runner (triggers/out/actux-triggers.exe)…', flush=True)
    project = ROOT + '/triggers/triggers.csproj'
    result = run('dotnet', 'build', project, '-c', 'Release', '-o', ROOT + '/triggers/out', '-v', 'q', '-nologo')
    return result.returncode == 0, (result.stdout + result.stderr)[-1500:]


def verify(root, exe):
    host = root + '/host/out-new/acthost.dll'
    if not os.path.exists(host):
        return False, 'not built yet'
    result = run('dotnet', host, 'check', exe, timeout=120)
    return result.returncode == 0, (result.stdout + result.stderr)[-1500:]


def unzip(data, destination, rename):
    archive = zipfile.ZipFile(io.BytesIO(data))
    inside = os.path.realpath(destination) + os.sep
    count = 0
    total = 0
    for entry in archive.infolist():
        name = rename(entry.filename)
        if name is None or entry.is_dir():
            continue
        path = os.path.normpath(os.path.join(destination, name))
        total += entry.file_size
        is_link = (entry.external_attr >> 16) & 0o170000 == 0o120000
        if not path.startswith(inside) or is_link or total > 4 * MAX_DOWNLOAD:
            raise SystemExit('unsafe zip entry ' + entry.filename)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, 'wb').write(archive.read(entry))
        count += 1
    return count


def host_running():
    for entry in os.listdir('/proc'):
        if not entry.isdigit():
            continue
        try:
            arguments = open(f'/proc/{entry}/cmdline').read().split('\0')
        except OSError:
            continue
        if len(arguments) > 2 and arguments[1].endswith('acthost.dll') and arguments[2] == 'live':
            return int(entry)
    return None


def swap_with(folder):
    for name in ('plugins', 'third_party/Unscrambler'):
        other = folder + '/' + name
        mine = ROOT + '/' + name
        parked = other + '.swap'
        os.makedirs(mine, exist_ok=True)
        os.rename(mine, parked)
        os.rename(other, mine)
        os.rename(parked, other)


def rollback():
    if not os.path.isdir(PREVIOUS):
        raise SystemExit('nothing to roll back to')
    if host_running():
        raise SystemExit('stop start.sh first')
    swap_with(PREVIOUS)
    installed = load_installed()
    previous_versions = PREVIOUS + '.json'
    if os.path.exists(previous_versions):
        older = json.load(open(previous_versions))
        json.dump(installed, open(previous_versions, 'w'))
        save_installed(older)
    ok, output = build(ROOT)
    print('rolled back' if ok else 'rolled back, but build failed:\n' + output)


def digest_note(asset, sha256):
    published = asset.get('digest')
    if not published:
        return '(GitHub publishes no digest)'
    return '(matches GitHub)' if published == 'sha256:' + sha256 else ''


def check_digest(asset, sha256, message):
    published = asset.get('digest')
    if published and published != 'sha256:' + sha256:
        raise SystemExit(message)


def install_deucalion(release):
    asset = next((a for a in release['assets'] if a['name'] == 'deucalion.dll'), None)
    if not asset:
        raise SystemExit('Deucalion release has no deucalion.dll')
    data = download(asset['browser_download_url'])
    sha256 = hashlib.sha256(data).hexdigest()
    check_digest(asset, sha256, 'Deucalion digest mismatch, aborting')
    print('deucalion sha256', sha256, digest_note(asset, sha256))
    folder = ROOT + '/deucalion'
    os.makedirs(folder, exist_ok=True)
    open(folder + '/deucalion.dll.tmp', 'wb').write(data)
    os.replace(folder + '/deucalion.dll.tmp', folder + '/deucalion.dll')
    json.dump({'version': release['tag_name'], 'sha256': sha256}, open(folder + '/version.json', 'w'))


def install_triggernometry(release):
    asset = next((a for a in release['assets'] if re.fullmatch(r'Triggernometry_[\d_]+\.zip', a['name'])), None)
    if not asset:
        raise SystemExit('Triggernometry release has no zip')
    data = download(asset['browser_download_url'])
    sha256 = hashlib.sha256(data).hexdigest()
    check_digest(asset, sha256, 'Triggernometry digest mismatch, aborting')
    print('triggernometry sha256', sha256, digest_note(asset, sha256))
    folder = ROOT + '/triggernometry'
    staging = folder + '/new'
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    if not unzip(data, staging, lambda name: name if name == 'Triggernometry.dll' else None):
        raise SystemExit('Triggernometry zip has no Triggernometry.dll')
    os.replace(staging + '/Triggernometry.dll', folder + '/Triggernometry.dll')
    shutil.rmtree(staging)
    json.dump({'version': release['tag_name'], 'sha256': sha256}, open(folder + '/version.json', 'w'))


def installed_triggernometry():
    if not os.path.exists(ROOT + '/triggernometry/Triggernometry.dll'):
        return None
    try:
        return json.load(open(ROOT + '/triggernometry/version.json')).get('version')
    except (OSError, ValueError):
        return None


def extra_opcodes(version, write):
    path = f'{ROOT}/opcodes/extra/{version}.txt'
    if os.path.exists(path):
        return 'present'
    try:
        text = download(EXTRA_OPCODES).decode('utf-8-sig')
        published = json.loads(re.sub(r'^\s*//.*$', '', text, flags=re.M))
    except Exception as error:
        return f'could not fetch ({error})'
    opcodes = published.get('Global', {}).get(version)
    if not opcodes:
        return 'not published for this game version yet (OverlayPlugin usually has them a day or two after a patch)'
    if not write:
        return 'available'
    lines = [f"{name}|{value['opcode']:X}\n" for name, value in opcodes.items() if isinstance(value, dict) and 'opcode' in value]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.tmp', 'w') as file:
        file.write(''.join(lines))
    os.replace(path + '.tmp', path)
    return f'downloaded ({len(opcodes)} opcodes)'


def installed_deucalion():
    if not os.path.exists(ROOT + '/deucalion/deucalion.dll'):
        return None
    try:
        return json.load(open(ROOT + '/deucalion/version.json')).get('version')
    except (OSError, ValueError):
        return None


def stage_ravahn(asset, staging):
    data = download(asset['browser_download_url'])
    sha256 = hashlib.sha256(data).hexdigest()
    print('ravahn sha256', sha256, digest_note(asset, sha256))
    check_digest(asset, sha256, 'digest mismatch, aborting')
    shutil.rmtree(staging + '/plugins')
    os.makedirs(staging + '/plugins')
    unzip(data, staging + '/plugins', lambda name: name if name == 'FFXIV_ACT_Plugin.dll' else None)
    plugin = staging + '/plugins/FFXIV_ACT_Plugin.dll'
    result = run('dotnet', 'run', '--project', staging + '/tools/extract', '--', plugin, staging + '/plugins')
    if result.returncode:
        raise SystemExit('extract failed\n' + result.stdout + result.stderr)
    return sha256


def stage_unscrambler(commit, staging):
    shutil.rmtree(staging + '/third_party/Unscrambler')
    archive = download(f'https://codeload.github.com/perchbirdd/Unscrambler/zip/{commit}')

    def rename(name):
        match = re.match(r'[^/]+/(Unscrambler/.+)', name)
        return match and match.group(1)

    if not unzip(archive, staging + '/third_party', rename):
        raise SystemExit('Unscrambler layout changed')
    project = staging + '/third_party/Unscrambler/Unscrambler.csproj'
    text = open(project).read()
    text = re.sub(r'.*(SourceLink|GeneratePackageOnBuild).*\n', '', text)
    open(project, 'w').write(text)


def main():
    if '--rollback' in sys.argv:
        return rollback()
    if AUTOMATIC:
        if not automatic_updates_enabled():
            return 0
        if '--rebuild' in sys.argv:
            rebuild_after_update()
        elif update_actux():
            os.execv(sys.executable, [sys.executable, APP + '/update.py', '--auto', '--rebuild'])
        elif host_outdated():
            print('the host sources are newer than its build: rebuilding', flush=True)
            rebuild_after_update()
    elif '--check' not in sys.argv and update_actux():
        rebuild_after_update()
        print('Restart ACTux to use the new version.')
    game = gamepath.game_dir()
    if not game:
        raise SystemExit(
            'FFXIV not found. Start the game once (the updater reads its folder from the running game), '
            'or run with FFXIV_EXE=/path/to/game/ffxiv_dx11.exe'
        )
    exe = game + '/ffxiv_dx11.exe'
    version = gamepath.game_version(game)
    installed = load_installed()
    os.makedirs(ROOT + '/plugins', exist_ok=True)

    ravahn = json.loads(download(RAVAHN_RELEASE))
    unscrambler = json.loads(download(UNSCRAMBLER_HEAD))
    deucalion = json.loads(download(DEUCALION_RELEASE))
    triggernometry = json.loads(download(TRIGGERNOMETRY_RELEASE))
    ravahn_tag = ravahn['tag_name']
    unscrambler_sha = unscrambler['sha']
    deucalion_tag = deucalion['tag_name']
    deucalion_installed = installed_deucalion()
    triggernometry_tag = triggernometry['tag_name']
    triggernometry_installed = installed_triggernometry()
    ravahn_zip = next(
        (a for a in ravahn['assets'] if re.fullmatch(r'FFXIV_ACT_Plugin_[\d.]+\.zip', a['name'])), None
    )
    commit = unscrambler['commit']
    commit_date = commit['committer']['date'][:10]
    commit_title = commit['message'].splitlines()[0][:60]

    print('game', version, 'in', game)
    print(f"ravahn       installed {installed.get('ravahn', 'none')}  latest {ravahn_tag} ({ravahn['published_at'][:10]})")
    print(
        f"Unscrambler  installed {installed.get('unscrambler', 'none')[:10]}  "
        f"latest {unscrambler_sha[:10]} ({commit_date}) {commit_title}"
    )
    print(f"Deucalion    installed {deucalion_installed or 'none'}  latest {deucalion_tag} ({deucalion['published_at'][:10]})")
    print(
        f"Triggernometry installed {triggernometry_installed or 'none'}  "
        f"latest {triggernometry_tag} ({triggernometry['published_at'][:10]})"
    )
    actux_waiting = actux_changes_waiting() if '--check' in sys.argv else 0
    if '--check' in sys.argv:
        print('ACTux       ', f'{actux_waiting} new changes on GitHub' if actux_waiting else 'up to date')
    print('extra opcodes', extra_opcodes(version, '--check' not in sys.argv))
    current_ok, output = verify(ROOT, exe)
    print('\ncurrent install:\n' + output)

    new_ravahn = bool(ravahn_zip) and installed.get('ravahn') != ravahn_tag
    new_unscrambler = installed.get('unscrambler') != unscrambler_sha
    new_deucalion = deucalion_installed != deucalion_tag
    new_triggernometry = triggernometry_installed != triggernometry_tag
    needs_host_build = new_ravahn or new_unscrambler
    if triggernometry_installed and '--check' not in sys.argv:
        ok, output = build_triggers()
        if not ok:
            print('Triggernometry runner build failed:\n' + output)
    if not (needs_host_build or new_deucalion or new_triggernometry):
        if actux_waiting:
            print('update available')
            return 10
        print('up to date' if current_ok else 'no update available yet')
        return 0 if current_ok else 3
    if '--check' in sys.argv:
        print('update available')
        return 10

    print('To install:')
    if new_ravahn:
        print('  ravahn', ravahn_tag, ravahn_zip['browser_download_url'], '(closed source, runs with your user rights)')
    if new_unscrambler:
        compare = f"{installed.get('unscrambler', unscrambler_sha)[:12]}...{unscrambler_sha[:12]}"
        print('  Unscrambler', 'https://github.com/perchbirdd/Unscrambler/compare/' + compare, '(source, built here)')
    if new_deucalion:
        print(
            '  Deucalion',
            deucalion_tag,
            f'https://github.com/ff14wed/deucalion/releases/tag/{deucalion_tag}',
            '(GPL-3, loaded into the game for the "Deucalion" packet source)',
        )
    if new_triggernometry:
        print(
            '  Triggernometry',
            triggernometry_tag,
            f'https://github.com/paissaheavyindustries/Triggernometry/releases/tag/{triggernometry_tag}',
            '(MIT, runs under Wine for trigger packs)',
        )
    if not sys.stdin.isatty() and '--gui' not in sys.argv and not AUTOMATIC:
        print('not a terminal: nothing installed')
        return 10
    if host_running() and needs_host_build:
        print('stop start.sh (the host) first, then install again')
        return 5
    if not ask('Download, build and test this in staging?', automatic_answer=True):
        return 0
    if AUTOMATIC:
        updates = (
            ('the parser', new_ravahn),
            ('Unscrambler', new_unscrambler),
            ('Deucalion', new_deucalion),
            ('Triggernometry', new_triggernometry),
        )
        notify('Installing updates for ' + ', '.join(name for name, new in updates if new) + '…')

    if new_deucalion:
        install_deucalion(deucalion)
    if new_triggernometry:
        install_triggernometry(triggernometry)
    ok, output = build_bridge()
    if not ok:
        print('bridge build failed (Deucalion source will not work):\n' + output)
    ok, output = build_triggers()
    if not ok:
        print('Triggernometry runner build failed:\n' + output)
    if not needs_host_build:
        notes = []
        if new_deucalion:
            notes.append('A game that already has Deucalion loaded keeps the old one until it restarts.')
        if new_triggernometry:
            notes.append('A running Triggernometry picks up the new version when ACTux restarts.')
        notify(' '.join(['Updates installed.'] + notes))
        return 0
    if host_running():
        raise SystemExit('stop start.sh first')

    shutil.rmtree(STAGING, ignore_errors=True)
    os.makedirs(STAGING)
    for name in ('host', 'native', 'opcodes', 'tools', 'plugins', 'third_party'):
        ignore = shutil.ignore_patterns('out', 'out-*', 'obj', 'bin')
        shutil.copytree(f'{ROOT}/{name}', f'{STAGING}/{name}', ignore=ignore)
    updated = dict(installed)
    if new_ravahn:
        sha256 = stage_ravahn(ravahn_zip, STAGING)
        updated.update(ravahn=ravahn_tag, ravahn_sha256=sha256)
    if new_unscrambler:
        stage_unscrambler(unscrambler_sha, STAGING)
        updated.update(unscrambler=unscrambler_sha)

    ok, output = build(STAGING)
    if not ok:
        print('staging build FAILED, nothing changed:\n' + output)
        notify('An update could not be built, ACTux keeps the current version.')
        return 4
    ok, output = verify(STAGING, exe)
    print('\nstaging check:\n' + output)
    if not ok and current_ok:
        print('new version is worse than the installed one: nothing changed')
        notify('An update failed its checks against your game, ACTux keeps the current version.')
        return 3
    if not ok and not ask('Checks still fail (see above). Install anyway?'):
        return 3

    shutil.rmtree(PREVIOUS, ignore_errors=True)
    swap_with(STAGING)
    os.rename(STAGING, PREVIOUS)
    json.dump(installed, open(PREVIOUS + '.json', 'w'))
    updated['time'] = time.strftime('%F %T')
    save_installed(updated)
    ok, output = build(ROOT)
    if not ok:
        print('final build failed, rolling back\n' + output)
        return rollback()
    notify('Updates installed. Undo with Roll back on the Updates page.')
    return 0


if __name__ == '__main__':
    if AUTOMATIC:
        try:
            sys.exit(main())
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print('update check failed:', error)
            notifications.add('Updates', f'Checking for updates failed: {error}')
            sys.exit(1)
    sys.exit(main())
