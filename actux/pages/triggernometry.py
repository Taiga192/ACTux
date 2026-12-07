import os
import urllib.request
from xml.etree import ElementTree

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QPalette
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

import triggers
from widgets import heading, hint

REPOSITORY_LIST = 'https://raw.githubusercontent.com/paissaheavyindustries/Triggernometry/master/Repositories/manifest.xml'


class RepositoryDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Add trigger repositories')
        self.resize(640, 520)
        layout = QVBoxLayout(self)
        layout.addWidget(hint('Repositories are trigger packs that other players keep up to date. Tick the ones you want.'))
        self.choices = QTreeWidget()
        self.choices.setHeaderLabels(['Repository', 'Description'])
        self.choices.setColumnWidth(0, 260)
        layout.addWidget(self.choices, 1)
        form = QFormLayout()
        self.custom_name = QLineEdit()
        self.custom_address = QLineEdit()
        self.custom_address.setPlaceholderText('https://…/triggers.xml')
        form.addRow('Other repository', self.custom_address)
        form.addRow('Name', self.custom_name)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.load()

    def load(self):
        try:
            request = urllib.request.Request(REPOSITORY_LIST, headers={'User-Agent': 'actux-settings'})
            with urllib.request.urlopen(request, timeout=15) as response:
                root = ElementTree.fromstring(response.read())
        except (OSError, ElementTree.ParseError) as error:
            item = QTreeWidgetItem([f'The repository list could not be loaded ({error})'])
            self.choices.addTopLevelItem(item)
            return
        for category in self.children(root, 'Categories'):
            item = self.category_item(category)
            if item:
                self.choices.addTopLevelItem(item)
        self.choices.expandAll()

    @staticmethod
    def children(element, name):
        found = element.find(name)
        return list(found) if found is not None else []

    def category_item(self, category):
        item = QTreeWidgetItem([category.get('Name', ''), category.get('Description', '')])
        for child in self.children(category, 'Categories'):
            child_item = self.category_item(child)
            if child_item:
                item.addChild(child_item)
        for repository in self.children(category, 'Repositories'):
            entry = QTreeWidgetItem([repository.get('Name', ''), repository.get('Description', '')])
            entry.setCheckState(0, Qt.Unchecked)
            entry.setData(0, Qt.UserRole, repository.get('Address', ''))
            entry.setToolTip(1, repository.get('Description', ''))
            item.addChild(entry)
        return item if item.childCount() else None

    def selected(self):
        chosen = []
        pending = [self.choices.topLevelItem(i) for i in range(self.choices.topLevelItemCount())]
        while pending:
            item = pending.pop()
            pending.extend(item.child(i) for i in range(item.childCount()))
            if item.checkState(0) == Qt.Checked and item.data(0, Qt.UserRole):
                chosen.append((item.text(0), item.data(0, Qt.UserRole)))
        address = self.custom_address.text().strip()
        if address:
            chosen.append((self.custom_name.text().strip() or address.rsplit('/', 1)[-1], address))
        return chosen


class ImportDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('Import triggers')
        self.resize(640, 480)
        layout = QVBoxLayout(self)
        layout.addWidget(hint('Paste the trigger XML someone shared, or open a file. It goes into Local triggers.'))
        self.text = QPlainTextEdit()
        self.text.setFont(QFont('monospace'))
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        open_button = QPushButton('Open file…')
        open_button.clicked.connect(self.open_file)
        row.addWidget(open_button)
        row.addStretch(1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('Import')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)
        layout.addLayout(row)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open triggers', os.path.expanduser('~'), 'Trigger files (*.xml *.txt);;All files (*)')
        if path:
            try:
                self.text.setPlainText(open(path, encoding='utf-8-sig').read())
            except (OSError, UnicodeDecodeError) as error:
                QMessageBox.warning(self, 'Import triggers', f'{path} could not be read: {error}')


class TriggernometryPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        self.last_counts = None
        self.filling = False
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Triggernometry'))

        self.enabled = QCheckBox('Run Triggernometry trigger packs')
        self.enabled.setChecked(bool(main_window.settings['triggernometry']['enabled']))
        self.enabled.toggled.connect(self.toggled)
        layout.addWidget(self.enabled)
        layout.addWidget(
            hint(
                'Triggernometry runs in the background without a window of its own and speaks through the Audio '
                'settings. Add repositories (trigger packs other players maintain) or import triggers someone '
                'shared, then tick what you want. Writing your own triggers is done in the advanced editor.'
            )
        )

        buttons = QHBoxLayout()
        self.add_button = QPushButton('Add repository…')
        self.add_button.clicked.connect(self.add_repositories)
        self.import_button = QPushButton('Import…')
        self.import_button.clicked.connect(self.import_triggers)
        self.update_button = QPushButton('Update repositories')
        self.update_button.clicked.connect(lambda: self.send('update', refresh=4000))
        self.editor_button = QPushButton('Advanced editor…')
        self.editor_button.clicked.connect(self.open_editor)
        for button in (self.add_button, self.import_button, self.update_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.editor_button)
        layout.addLayout(buttons)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['Trigger', 'Details'])
        self.tree.setColumnWidth(0, 420)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.context_menu)
        self.tree.itemChanged.connect(self.item_changed)
        layout.addWidget(self.tree, 1)

        self.state_label = QLabel()
        self.state_label.setWordWrap(True)
        layout.addWidget(self.state_label)
        self.timer = QTimer(self, interval=2000, timeout=self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.last_counts = None
        self.refresh()
        self.timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.timer.stop()

    def toggled(self, enabled):
        self.main_window.put(('triggernometry', 'enabled'), enabled)
        self.main_window.flush()
        if enabled:
            problem = triggers.start()
            if problem:
                QMessageBox.warning(self, 'Triggernometry', problem)
        else:
            triggers.stop()
        self.last_counts = None
        QTimer.singleShot(500, self.refresh)

    def set_controls(self, usable):
        for widget in (self.add_button, self.import_button, self.update_button, self.editor_button, self.tree):
            widget.setEnabled(usable)

    def refresh(self):
        try:
            status = triggers.request('status', timeout=2)
        except RuntimeError as error:
            self.state_label.setText(f'Starting… ({error})')
            self.set_controls(False)
            return
        except (OSError, ValueError):
            self.show_stopped()
            return
        self.set_controls(True)
        connection = 'connected to the host' if status['connected'] else 'waiting for the host'
        self.state_label.setText(
            f"Running Triggernometry {status['version']}, {connection}. "
            f"{status['active']} of {status['triggers']} triggers active, "
            f"{status['repositories']} {'repository' if status['repositories'] == 1 else 'repositories'}."
        )
        counts = (status['triggers'], status['active'], status['repositories'])
        if counts != self.last_counts:
            self.last_counts = counts
            self.fill_tree()

    def show_stopped(self):
        self.set_controls(False)
        self.tree.clear()
        self.last_counts = None
        problem = triggers.missing()
        if problem:
            self.state_label.setText(problem[0].upper() + problem[1:] + ' (Updates page).')
        elif self.enabled.isChecked():
            self.state_label.setText(
                'Starting… The first start sets up its own Wine prefix and can take a minute. '
                'Details: logs/triggers.log'
            )
        else:
            self.state_label.setText('Off.')

    def fill_tree(self):
        try:
            nodes = triggers.request('tree', timeout=20)['nodes']
        except (OSError, ValueError, RuntimeError):
            return
        expanded = set()
        pending = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while pending:
            item = pending.pop()
            pending.extend(item.child(i) for i in range(item.childCount()))
            if item.isExpanded():
                expanded.add(item.data(0, Qt.UserRole)['id'])
        first_fill = self.tree.topLevelItemCount() == 0
        scroll = self.tree.verticalScrollBar().value()
        self.filling = True
        self.tree.clear()
        for node in nodes:
            item = self.make_item(node)
            if item:
                self.tree.addTopLevelItem(item)
        pending = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while pending:
            item = pending.pop()
            pending.extend(item.child(i) for i in range(item.childCount()))
            node = item.data(0, Qt.UserRole)
            if first_fill:
                item.setExpanded(item.parent() is None or node['kind'] == 'repository')
            else:
                item.setExpanded(node['id'] in expanded)
        self.tree.verticalScrollBar().setValue(scroll)
        self.filling = False

    def make_item(self, node):
        if node['kind'] in ('readme', 'other'):
            return None
        item = QTreeWidgetItem([node['name'], self.details(node)])
        item.setData(0, Qt.UserRole, {key: node[key] for key in ('id', 'kind', 'remote', 'enabled')})
        item.setCheckState(0, Qt.Checked if node['enabled'] else Qt.Unchecked)
        if node['enabled'] and not node['active']:
            item.setForeground(0, self.palette().brush(QPalette.PlaceholderText))
            item.setToolTip(0, 'Ticked, but a folder above it is off')
        for child in node.get('children', []):
            child_item = self.make_item(child)
            if child_item:
                item.addChild(child_item)
        return item

    @staticmethod
    def details(node):
        if node['kind'] == 'repository':
            if not node.get('available', True):
                return 'not downloaded yet'
            return 'checked ' + node['checked'] if node.get('checked') else ''
        if node['kind'] in ('folder', 'repositories'):
            count = 0
            pending = list(node.get('children', []))
            while pending:
                child = pending.pop()
                pending.extend(child.get('children', []))
                count += child['kind'] == 'trigger'
            return f'{count} triggers' if count != 1 else '1 trigger'
        return ''

    def item_changed(self, item, column):
        if self.filling or column != 0:
            return
        node = item.data(0, Qt.UserRole)
        enabled = item.checkState(0) == Qt.Checked
        if enabled == node['enabled']:
            return
        if self.send('enable', node=node['id'], enabled=enabled) is not None:
            node['enabled'] = enabled
            item.setData(0, Qt.UserRole, node)
        self.last_counts = None
        QTimer.singleShot(0, self.refresh)

    def context_menu(self, position):
        item = self.tree.itemAt(position)
        if not item:
            return
        node = item.data(0, Qt.UserRole)
        menu = QMenu(self)
        if node['kind'] == 'trigger':
            menu.addAction('Test (fire now)', lambda: self.send('fire', node=node['id']))
        if node['kind'] in ('repository', 'repositories'):
            menu.addAction('Update now', lambda: self.send('update', node=node['id'], refresh=4000))
        removable = node['kind'] == 'repository' or (not node['remote'] and item.parent() is not None)
        if removable:
            menu.addAction('Remove…', lambda: self.remove(item.text(0), node))
        if not menu.isEmpty():
            menu.exec(self.tree.viewport().mapToGlobal(position))

    def remove(self, name, node):
        answer = QMessageBox.question(self, 'Triggernometry', f'Remove "{name}"?')
        if answer == QMessageBox.Yes:
            self.send('remove', node=node['id'], refresh=0)

    def send(self, command, refresh=None, **arguments):
        try:
            reply = triggers.request(command, timeout=30, **arguments)
        except (OSError, ValueError, RuntimeError) as error:
            QMessageBox.warning(self, 'Triggernometry', f'That did not work: {error}')
            return None
        if refresh is not None:
            self.last_counts = None
            QTimer.singleShot(refresh, self.refresh)
        return reply

    def add_repositories(self):
        dialog = RepositoryDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        for name, address in dialog.selected():
            if self.send('add', name=name, address=address) is None:
                break
        self.last_counts = None
        for delay in (1500, 5000, 10000):
            QTimer.singleShot(delay, self.refresh)

    def import_triggers(self):
        dialog = ImportDialog(self)
        if dialog.exec() != QDialog.Accepted or not dialog.text.toPlainText().strip():
            return
        reply = self.send('import', xml=dialog.text.toPlainText(), refresh=0)
        if reply is None:
            return
        message = f"Imported \"{reply.get('name', '')}\" into Local triggers."
        warning = reply.get('warning', '').split('\n\n', 1)
        if len(warning) == 2 and warning[1].strip():
            message += '\n\n' + warning[1].strip()
            QMessageBox.warning(self, 'Triggernometry', message)
        else:
            QMessageBox.information(self, 'Triggernometry', message)

    def open_editor(self):
        problem = triggers.start(editor=True)
        if problem:
            QMessageBox.warning(self, 'Triggernometry', problem)
