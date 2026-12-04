#!/usr/bin/python3
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
PUBLIC_KEY_TOKEN = '50BCD605C50A749F'
USAGE = 'usage: tools/fixlog.py logs/Network_native_<date>.log [more logs…]'


def plugin_version():
    try:
        return json.load(open(ROOT + '/state/installed.json')).get('ravahn', '?')
    except (OSError, ValueError):
        return '?'


def checksum(body, number):
    return hashlib.sha256(f'{body}|{number}'.encode()).hexdigest()[:16]


def fix(source):
    target = source[:-4] + '-fixed.log' if source.endswith('.log') else source + '-fixed'
    lines = [line.rstrip('\r\n') for line in open(source, encoding='utf-8')]
    lines = [line for line in lines if line]
    if not lines:
        print(source, 'is empty')
        return

    stamp = lines[0].split('|')[1]
    version_line = f'253|{stamp}|FFXIV_ACT_Plugin Version: {plugin_version()} ({PUBLIC_KEY_TOKEN})|'
    if lines[0].startswith('253|') and 'This is act-native' in lines[0]:
        lines[0] = version_line
    elif not lines[0].startswith('253|'):
        settings_line = (
            f'249|{stamp}|Selected Language ID: English, Disable Damage Shield: False, Disable Combine Pets: False, '
            f'Parse Filter: Party, DoTCrits: False, RealDoTs: False|'
        )
        lines = [version_line, settings_line] + lines

    number = 0
    fixed = []
    added = 0
    for line in lines:
        body = line.rsplit('|', 1)[0]
        if body.split('|', 1)[0] == '01':
            number = 0
        number += 1
        line_sum = checksum(body, number)
        if not line.endswith('|' + line_sum):
            added += 1
        fixed.append(f'{body}|{line_sum}')

    with open(target, 'w', encoding='utf-8', newline='\n') as file:
        file.write('\n'.join(fixed) + '\n')
    print(f'{target}: {len(fixed)} lines, {added} checksums added')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(USAGE)
    for path in sys.argv[1:]:
        fix(path)
