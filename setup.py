from pathlib import Path

from setuptools import setup

version_scope = {}
exec((Path(__file__).parent / 'ship' / 'version.py').read_text(encoding='utf-8'), version_scope)
APP_VERSION = version_scope['APP_VERSION']

ICON_FILE = 'ship/assets/ship-icon.icns'

APP = ['ship_menu.py']
DATA_FILES = [('ship/assets', ['ship/assets/ship-icon.icns', 'ship/assets/ship-icon.png', 'ship/assets/trayTemplate.png', 'ship/assets/trayTemplate@2x.png', 'ship/assets/spanish-jersey.txt', 'ship/assets/demo-seed.zip'])]
OPTIONS = {
    'argv_emulation': False,
    'packages': ['ship', 'rumps', 'watchdog'],
    'includes': ['rumps', 'watchdog', 'watchdog.events', 'watchdog.observers', 'AppKit', 'Foundation'],
    'iconfile': ICON_FILE,
    'plist': {
        'CFBundleName': 'ship.md',
        'CFBundleDisplayName': 'ship.md',
        'CFBundleIdentifier': 'com.boskykode.shipmd',
        'CFBundleVersion': APP_VERSION,
        'CFBundleShortVersionString': APP_VERSION,
        'LSUIElement': True,
        'NSHighResolutionCapable': True,
    },
}

setup(
    app=APP,
    name='ship.md',
    data_files=DATA_FILES,
    options={'py2app': OPTIONS},
    package_data={'ship': ['assets/*.png', 'assets/*.icns', 'assets/*.txt', 'assets/*.zip']},
    setup_requires=['py2app'],
)
