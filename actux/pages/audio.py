import json
import subprocess

from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from common import installed
from paths import APP
from widgets import heading, hint

LANGUAGES = [
    ('English', 'en'),
    ('English (UK)', 'en-GB'),
    ('English (Australia)', 'en-AU'),
    ('German', 'de'),
    ('French', 'fr'),
    ('Japanese', 'ja'),
]


def audio_sinks():
    try:
        result = subprocess.run(['pactl', '-f', 'json', 'list', 'sinks'], capture_output=True, text=True, timeout=5)
        return [(sink['name'], sink.get('description') or sink['name']) for sink in json.loads(result.stdout)]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


class AudioPage(QWidget):
    def __init__(self, main_window):
        super().__init__()
        self.main_window = main_window
        settings = main_window.settings
        layout = QVBoxLayout(self)
        layout.addWidget(heading('Audio and callouts'))
        form = QFormLayout()
        layout.addLayout(form)

        self.sink = QComboBox()
        self.sink.setMinimumWidth(320)
        refresh = QPushButton('Refresh')
        refresh.clicked.connect(self.load_sinks)
        sink_row = QHBoxLayout()
        sink_row.addWidget(self.sink, 1)
        sink_row.addWidget(refresh)
        form.addRow('Output device', sink_row)
        self.load_sinks()
        self.sink.currentIndexChanged.connect(lambda: main_window.put(('audio', 'sink'), self.sink.currentData()))

        self.volume = QSlider(Qt.Horizontal)
        self.volume.setRange(0, 130)
        self.volume.setValue(int(settings['audio']['volume']))
        self.volume_label = QLabel(f'{self.volume.value()}%')
        self.volume.valueChanged.connect(self.volume_changed)
        volume_row = QHBoxLayout()
        volume_row.addWidget(self.volume, 1)
        volume_row.addWidget(self.volume_label)
        form.addRow('Volume', volume_row)

        self.mute = QCheckBox('Mute callouts and sounds')
        self.mute.setChecked(settings['audio']['mute'])
        self.mute.toggled.connect(lambda value: main_window.put(('audio', 'mute'), value))
        form.addRow('', self.mute)

        layout.addSpacing(12)
        layout.addWidget(heading('Text to speech'))
        form = QFormLayout()
        layout.addLayout(form)

        self.engine = QComboBox()
        engines = (
            ('google', 'Google (online)', True, ''),
            ('espeak-ng', 'eSpeak NG (offline)', installed('espeak-ng'), ' (not installed: sudo pacman -S espeak-ng)'),
            ('piper', 'Piper (offline)', installed('piper', 'piper-tts'), ' (not installed: piper-tts-bin from the AUR)'),
        )
        for key, label, available, missing in engines:
            self.engine.addItem(label if available else label + missing, key)
            self.engine.model().item(self.engine.count() - 1).setEnabled(available)
        self.engine.setCurrentIndex(max(0, self.engine.findData(settings['tts']['engine'])))
        self.engine.currentIndexChanged.connect(self.engine_changed)
        form.addRow('Engine', self.engine)

        self.language = QComboBox()
        for label, code in LANGUAGES:
            self.language.addItem(label, code)
        self.language.setCurrentIndex(max(0, self.language.findData(settings['tts']['lang'])))
        self.language.currentIndexChanged.connect(
            lambda: main_window.put(('tts', 'lang'), self.language.currentData())
        )
        form.addRow('Language', self.language)

        self.voice = QLineEdit(settings['tts']['voice'])
        self.voice.setPlaceholderText('eSpeak voice, e.g. en-us (empty = language)')
        self.voice.editingFinished.connect(lambda: main_window.put(('tts', 'voice'), self.voice.text().strip()))
        form.addRow('Voice', self.voice)

        self.piper_model = QLineEdit(settings['tts']['piperModel'])
        self.piper_model.setPlaceholderText('/path/to/voice.onnx')
        self.piper_model.editingFinished.connect(
            lambda: main_window.put(('tts', 'piperModel'), self.piper_model.text().strip())
        )
        form.addRow('Piper voice model', self.piper_model)

        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.5, 2.5)
        self.speed.setSingleStep(0.05)
        self.speed.setSuffix('x')
        self.speed.setValue(float(settings['tts']['speed']))
        self.speed.valueChanged.connect(lambda value: main_window.put(('tts', 'speed'), round(value, 2)))
        form.addRow('Speed', self.speed)

        self.test_text = QLineEdit('Tankbuster on you')
        test = QPushButton('Test')
        test.clicked.connect(self.test)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test_text, 1)
        test_row.addWidget(test)
        form.addRow('Test', test_row)

        self.message = hint('')
        layout.addWidget(self.message)
        self.update_engine_fields()
        layout.addStretch(1)
        layout.addWidget(
            hint(
                'Callouts from cactbot (set its alert output to "TTS only" or "text and TTS") play here. '
                'Changes apply right away. Sounds played by the overlay pages themselves use the output device '
                'after "Restart overlays".'
            )
        )

    def load_sinks(self):
        current = self.main_window.settings['audio']['sink']
        self.sink.blockSignals(True)
        self.sink.clear()
        self.sink.addItem('System default', '')
        for name, description in audio_sinks():
            self.sink.addItem(description, name)
        index = self.sink.findData(current)
        if index < 0 and current:
            self.sink.addItem(f'{current} (not found)', current)
            index = self.sink.count() - 1
        self.sink.setCurrentIndex(max(0, index))
        self.sink.blockSignals(False)

    def volume_changed(self, value):
        self.volume_label.setText(f'{value}%')
        self.main_window.put(('audio', 'volume'), value)

    def engine_changed(self):
        self.main_window.put(('tts', 'engine'), self.engine.currentData())
        self.update_engine_fields()

    def update_engine_fields(self):
        engine = self.engine.currentData()
        self.voice.setEnabled(engine == 'espeak-ng')
        self.piper_model.setEnabled(engine == 'piper')
        self.language.setEnabled(engine != 'piper')
        if engine == 'google':
            self.message.setText('Google: each new callout text is sent to Google once, then played from state/tts-cache.')
        else:
            self.message.setText('')

    def test(self):
        self.main_window.flush()
        process = QProcess(self)
        process.setProcessChannelMode(QProcess.MergedChannels)

        def finished(code, _):
            if code == 0:
                self.message.setText('Test played.')
            else:
                output = bytes(process.readAll()).decode(errors='replace').strip()
                self.message.setText('Test failed: ' + output[-300:])

        process.finished.connect(finished)
        process.start('python3', ['-I', APP + '/tts.py', '--', self.test_text.text()])
        self.message.setText('Playing…')
