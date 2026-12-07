import fcntl
import json
import os
import time
from contextlib import contextmanager

ROOT = os.path.dirname(os.path.realpath(__file__))
FILE = ROOT + '/state/notifications.json'
LOCK = ROOT + '/state/notifications.lock'
KEEP = 100


@contextmanager
def locked():
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    with open(LOCK, 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def read():
    try:
        items = json.load(open(FILE))
        return items if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def write(items):
    temporary = FILE + '.tmp'
    with open(temporary, 'w') as output:
        json.dump(items[-KEEP:], output, indent=1)
    os.replace(temporary, FILE)


def add(title, text, action=None, key=None):
    with locked():
        items = [item for item in read() if not key or item.get('key') != key]
        items.append({
            'id': time.time_ns(),
            'time': time.time(),
            'title': title,
            'text': text,
            'action': action,
            'key': key,
            'shown': False,
        })
        write(items)


def change(keep=lambda item: True, update=None):
    with locked():
        items = [item for item in read() if keep(item)]
        if update:
            for item in items:
                update(item)
        write(items)


def dismiss(identifier):
    change(keep=lambda item: item.get('id') != identifier)


def dismiss_key(key):
    change(keep=lambda item: item.get('key') != key)


def dismiss_all():
    change(keep=lambda item: False)


def mark_shown(identifiers):
    change(update=lambda item: item.__setitem__('shown', item.get('shown') or item.get('id') in identifiers))
