from setuptools import setup

ICON_FILE = 'ship/assets/ship-icon.icns'

APP = ['ship_menu.py']
DATA_FILES = [('ship/assets', ['ship/assets/ship-icon.icns', 'ship/assets/ship-icon.png', 'ship/assets/trayTemplate.png', 'ship/assets/trayTemplate@2x.png'])]
OPTIONS = {
    'argv_emulation': False,
    'packages': ['ship', 'rumps', 'watchdog'],
    'includes': ['rumps', 'watchdog', 'watchdog.events', 'watchdog.observers', 'AppKit', 'Foundation'],
    'iconfile': ICON_FILE,
    'plist': {
        'CFBundleName': 'ship.md',
        'CFBundleDisplayName': 'ship.md',
        'CFBundleIdentifier': 'com.aigrantsindia.shipmd',
        'CFBundleVersion': '0.1.0',
        'CFBundleShortVersionString': '0.1.0',
        'LSUIElement': True,
        'NSHighResolutionCapable': True,
    },
}

setup(
    app=APP,
    name='ship.md',
    data_files=DATA_FILES,
    options={'py2app': OPTIONS},
    package_data={'ship': ['assets/*.png', 'assets/*.icns']},
    setup_requires=['py2app'],
)
