import json
import os
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from common import HISTORY_FILE, number
from widgets import heading, hint


class SortItem(QTableWidgetItem):
    def __init__(self, text, key):
        super().__init__(text)
        self.key = key

    def __lt__(self, other):
        return self.key < getattr(other, 'key', 0)


def boss_hp(fight):
    boss = fight.get('boss')
    if not boss:
        return ''
    percent = 'killed' if boss.get('hp') == 0 else f"{boss.get('pct', 0):.1f}%"
    if boss.get('name') == fight.get('Encounter', {}).get('title'):
        return percent
    return f"{percent}  {boss.get('name', '')}"


class HistoryPage(QWidget):
    COLUMNS = [
        ('Name', 'name'),
        ('Job', 'Job'),
        ('DPS', 'ENCDPS'),
        ('Damage', 'damage'),
        ('Share', 'damage%'),
        ('Crit', 'crithit%'),
        ('Direct hit', 'DirectHitPct'),
        ('Crit DH', 'CritDirectHitPct'),
        ('HPS', 'ENCHPS'),
        ('Heal share', 'healed%'),
        ('Deaths', 'deaths'),
        ('Max hit', 'maxhit'),
    ]
    FIGHT_COLUMNS = ['When', 'Enemy', 'Zone', 'Duration', 'Boss HP', 'DPS', 'Deaths']

    def __init__(self, main_window):
        super().__init__()
        self.fights = []
        self.read_offset = 0
        layout = QVBoxLayout(self)
        layout.addWidget(heading('History'))
        top = QHBoxLayout()
        self.info = hint('')
        top.addWidget(self.info, 1)
        top.addWidget(QLabel('Day'))
        self.day_choice = QComboBox()
        self.day_choice.setMinimumWidth(180)
        self.day_choice.currentIndexChanged.connect(lambda: self.show_day())
        top.addWidget(self.day_choice)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Vertical)
        layout.addWidget(splitter, 1)
        self.fight_list = QTreeWidget()
        self.fight_list.setHeaderLabels(self.FIGHT_COLUMNS)
        self.fight_list.setRootIsDecorated(False)
        self.fight_list.currentItemChanged.connect(self.show_fight)
        splitter.addWidget(self.fight_list)

        self.table = QTableWidget(0, len(self.COLUMNS))
        self.table.setHorizontalHeaderLabels([title for title, _ in self.COLUMNS])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSortingEnabled(True)
        splitter.addWidget(self.table)
        splitter.setSizes([300, 300])

        self.poll = QTimer(self, interval=2000, timeout=self.check)
        self.poll.start()
        self.load()

    def check(self):
        try:
            size = os.path.getsize(HISTORY_FILE)
        except OSError:
            return
        if size != self.read_offset:
            self.load()

    def read_new_lines(self):
        with open(HISTORY_FILE, 'rb') as file:
            if os.path.getsize(HISTORY_FILE) < self.read_offset:
                self.read_offset = 0
                self.fights = []
            file.seek(self.read_offset)
            raw = file.read()
        raw = raw[: raw.rfind(b'\n') + 1]
        self.read_offset += len(raw)
        return raw.decode('utf-8', 'replace').splitlines()

    @staticmethod
    def day_of(fight):
        return fight.get('start', '')[:10]

    def load(self):
        try:
            lines = self.read_new_lines()
        except OSError:
            self.info.setText('No fights yet. Finished fights show up here (and stay after a restart).')
            return
        added = []
        for line in lines:
            try:
                added.append(json.loads(line))
            except ValueError:
                pass
        if not added:
            return
        self.fights += added
        self.fights.sort(key=lambda fight: fight.get('start', ''))
        self.fill_days()

    def fill_days(self):
        counts = {}
        for fight in self.fights:
            day = self.day_of(fight)
            counts[day] = counts.get(day, 0) + 1
        days = sorted(counts, reverse=True)
        current = self.day_choice.currentData()
        follow_newest = current is None or self.day_choice.currentIndex() == 0
        self.day_choice.blockSignals(True)
        self.day_choice.clear()
        for day in days:
            label = 'Today' if day == time.strftime('%Y-%m-%d') else day
            self.day_choice.addItem(f'{label}  ({counts[day]} fights)', day)
        index = 0 if follow_newest else max(0, self.day_choice.findData(current))
        self.day_choice.setCurrentIndex(index)
        self.day_choice.blockSignals(False)
        self.show_day()

    def show_day(self):
        day = self.day_choice.currentData()
        selected = self.fight_list.currentItem()
        was_newest = selected is None or self.fight_list.indexOfTopLevelItem(selected) == 0
        selected_start = None if was_newest else selected.data(0, Qt.UserRole).get('start')
        fights = [fight for fight in self.fights if self.day_of(fight) == day]

        self.fight_list.clear()
        select = None
        for fight in reversed(fights):
            encounter = fight.get('Encounter', {})
            when = fight.get('start', '')[11:16]
            deaths = sum(int(number(c.get('deaths', 0))) for c in fight.get('Combatant', {}).values())
            columns = (
                when,
                encounter.get('title', ''),
                encounter.get('CurrentZoneName', ''),
                encounter.get('duration', ''),
                boss_hp(fight),
                encounter.get('ENCDPS', ''),
                str(deaths),
            )
            item = QTreeWidgetItem([str(text).strip() for text in columns])
            item.setData(0, Qt.UserRole, fight)
            self.fight_list.addTopLevelItem(item)
            if selected_start is not None and fight.get('start') == selected_start:
                select = item
        for column in range(len(self.FIGHT_COLUMNS)):
            self.fight_list.resizeColumnToContents(column)
        self.info.setText(
            f'{len(fights)} fights on this day, {len(self.fights)} saved in total (logs/encounters.jsonl). '
            'Who counts follows the parse filter (Parser page).'
        )
        self.fight_list.setCurrentItem(select or self.fight_list.topLevelItem(0))

    def show_fight(self, item, _previous=None):
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        if item is None:
            return
        combatants = list(item.data(0, Qt.UserRole).get('Combatant', {}).values())
        self.table.setRowCount(len(combatants))
        for row, combatant in enumerate(combatants):
            for column, (_, key) in enumerate(self.COLUMNS):
                text = str(combatant.get(key, ''))
                sort_key = number(text) if column > 1 else text
                self.table.setItem(row, column, SortItem(text, sort_key))
        self.table.setSortingEnabled(True)
        self.table.sortItems(2, Qt.DescendingOrder)
        self.table.resizeColumnsToContents()
