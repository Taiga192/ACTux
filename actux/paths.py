import os

APP = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.dirname(APP)
STATE = ROOT + '/state'
LOGS = ROOT + '/logs'
SETTINGS_FILE = STATE + '/settings.json'
