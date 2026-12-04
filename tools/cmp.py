import datetime
import sys
from collections import Counter

IINACT_TAIL = 60_000_000


def load(path, types, tail=0):
    entries = []
    file = open(path, 'rb')
    if tail:
        file.seek(0, 2)
        file.seek(max(0, file.tell() - tail))
        file.readline()
    for raw in file:
        fields = raw.decode('utf8', 'replace').rstrip('\r\n').split('|')
        if not fields[0].isdigit() or int(fields[0]) not in types or len(fields) <= 6:
            continue
        stamp = fields[1]
        try:
            seconds = datetime.datetime.fromisoformat(stamp[:26] + stamp[-6:]).timestamp()
        except ValueError:
            continue
        entries.append((seconds, fields))
    return entries


def compare(mine, theirs, key, title):
    if not mine:
        print(title, 'mine: 0')
        return
    start, end = mine[0][0] - 0.5, mine[-1][0] + 0.5
    theirs = [entry for entry in theirs if start <= entry[0] <= end]
    counted_mine = Counter(key(fields) for _, fields in mine)
    counted_theirs = Counter(key(fields) for _, fields in theirs)
    both = sum((counted_mine & counted_theirs).values())
    print(
        f'{title}: mine {len(mine)} iinact {len(theirs)} identical {both} '
        f'only-mine {len(mine) - both} only-iinact {len(theirs) - both}'
    )
    for line, count in list((counted_mine - counted_theirs).items())[:3]:
        print('   only mine  ', count, line)
    for line, count in list((counted_theirs - counted_mine).items())[:3]:
        print('   only iinact', count, line)


def main(mine_path, iinact_path):
    checks = [
        ({21, 22}, lambda f: (f[2], f[4], f[5], f[6], *f[8:24]), 'abilities, all 8 effect pairs'),
        ({20}, lambda f: (f[2], f[4], f[6], f[8]), 'casts'),
        ({24}, lambda f: tuple(f[2:7]), 'dots'),
        ({26}, lambda f: (f[2], f[3], f[4], f[5], f[7]), 'buffs'),
        ({37}, lambda f: (f[2], f[4], f[5]), 'effect results'),
    ]
    for types, key, title in checks:
        compare(load(mine_path, types), load(iinact_path, types, IINACT_TAIL), key, title)


if __name__ == '__main__':
    main(*sys.argv[1:3])
