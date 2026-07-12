from setuptools import setup

APP = ['ship_menu.py']
DATA_FILES = []
OPTIONS = {
    'argv_emulation': False,
    'packages': ['ship'],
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
    setup_requires=['py2app'],
)
