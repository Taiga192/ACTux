import sys
from collections import Counter, defaultdict

EXTRA_TYPES = ('257', '263', '264', '266', '267', '268', '269', '270', '271', '272', '273', '274')


def load(path, start=None, end=None):
    lines = defaultdict(list)
    for raw in open(path, 'rb'):
        fields = raw.decode('utf8', 'replace').rstrip('\r\n').split('|')
        if fields[0] not in EXTRA_TYPES:
            continue
        stamp = fields[1][:23]
        if start is None or start <= stamp <= end:
            lines[fields[0]].append((stamp, tuple(fields[2:-1])))
    return lines


def main(mine_path, iinact_path):
    mine = load(mine_path)
    stamps = sorted(stamp for entries in mine.values() for stamp, _ in entries)
    if not stamps:
        print('no extra lines')
        return
    theirs = load(iinact_path, stamps[0], stamps[-1])
    print('window', stamps[0][11:], stamps[-1][11:])
    for kind in sorted(set(mine) | set(theirs)):
        counted_mine, counted_theirs = Counter(mine[kind]), Counter(theirs[kind])
        both = sum((counted_mine & counted_theirs).values())
        print(f'{kind}: mine {len(mine[kind])} iinact {len(theirs[kind])} identical (incl. timestamp) {both}')
        for side, only in (('mine', counted_mine - counted_theirs), ('iinact', counted_theirs - counted_mine)):
            for line in list(only)[:2]:
                print('   only', side, line)


if __name__ == '__main__':
    main(*sys.argv[1:3])
