#!/usr/bin/python3
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SETTINGS_FILE = ROOT + '/state/settings.json'
CACHE = ROOT + '/state/tts-cache'
DEFAULTS = {
    'audio': {'sink': '', 'volume': 100, 'mute': False},
    'tts': {'engine': 'google', 'lang': 'en', 'speed': 1.0, 'voice': '', 'piperModel': ''},
}


def read_settings():
    try:
        saved = json.load(open(SETTINGS_FILE))
    except (OSError, ValueError):
        saved = {}
    return {section: {**values, **saved.get(section, {})} for section, values in DEFAULTS.items()}


def play(sound, settings, speed=1.0):
    audio = settings['audio']
    volume = max(0, min(130, int(audio['volume'])))
    command = ['mpv', '--no-config', '--no-video', '--really-quiet', '--no-terminal']
    command += [f'--volume={volume}', f'--speed={speed}']
    if audio['sink']:
        command.append('--audio-device=pulse/' + audio['sink'])
    return subprocess.run(command + ['--', sound], stdin=subprocess.DEVNULL, timeout=30).returncode


def cached(name, create):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        return path
    handle, temporary = tempfile.mkstemp(dir=CACHE)
    os.close(handle)
    try:
        create(temporary)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return path


def espeak(text, tts):
    voice = tts['voice'] or tts['lang']

    def create(output):
        subprocess.run(['espeak-ng', '-v', voice, '-w', output, '--', text], check=True, timeout=10)

    return create


def piper(text, tts):
    if not tts['piperModel']:
        raise SystemExit('piper: no voice model set')
    exe = shutil.which('piper') or shutil.which('piper-tts')

    def create(output):
        command = [exe, '--model', tts['piperModel'], '--output_file', output]
        subprocess.run(command, input=text.encode(), check=True, timeout=20, capture_output=True)

    return create


def google(text, tts):
    def create(output):
        query = urllib.parse.urlencode({'ie': 'UTF-8', 'client': 'tw-ob', 'tl': tts['lang'], 'q': text[:200]})
        request = urllib.request.Request(
            'https://translate.google.com/translate_tts?' + query, headers={'User-Agent': 'Mozilla/5.0'}
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            data = response.read(2 << 20)
        if not data:
            raise OSError('empty answer')
        open(output, 'wb').write(data)

    return create


def synthesize(text, tts):
    key = f'{tts["engine"]}|{tts["lang"]}|{tts["voice"]}|{tts["piperModel"]}|{text}'
    name = hashlib.sha1(key.encode()).hexdigest()
    if tts['engine'] == 'espeak-ng':
        return cached(name + '.wav', espeak(text, tts))
    if tts['engine'] == 'piper':
        return cached(name + '.wav', piper(text, tts))
    return cached(name + '.mp3', google(text, tts))


def main(arguments):
    settings = read_settings()
    if settings['audio']['mute']:
        return 0
    if arguments[:1] == ['--file']:
        sound = arguments[1] if len(arguments) > 1 else ''
        if sound.startswith('file://'):
            sound = urllib.parse.unquote(urllib.parse.urlparse(sound).path)
        is_url = sound.startswith(('http://', 'https://'))
        if not (is_url or (os.path.isabs(sound) and os.path.isfile(sound))):
            raise SystemExit('not a sound file: ' + sound)
        return play(sound, settings)
    words = arguments[1:] if arguments[:1] == ['--'] else arguments
    text = ' '.join(words).strip()
    if not text:
        return 0
    return play(synthesize(text, settings['tts']), settings, float(settings['tts']['speed']))


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
