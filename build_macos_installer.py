from __future__ import annotations

import shutil
import subprocess

from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = shutil.which('python3') or 'python3'
DIST = ROOT / 'dist'
BUILD = ROOT / 'build'
PAYLOAD_ROOT = BUILD / 'pkgroot'
APP_PATH = DIST / 'ship.md.app'
PKG_PATH = DIST / 'ship-md-installer.pkg'
UNINSTALLER_SOURCE = ROOT / 'scripts' / 'uninstall-ship-md.command'
UNINSTALLER_DIST = DIST / 'Uninstall ship.md.command'
UNINSTALLER_PAYLOAD_PATH = PAYLOAD_ROOT / 'Applications' / 'Uninstall ship.md.command'
APP_PAYLOAD_PATH = PAYLOAD_ROOT / 'Applications' / 'ship.md.app'


def run(cmd: list[str]) -> None:
    print('+', ' '.join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)


def prepare_payload() -> None:
    applications_dir = PAYLOAD_ROOT / 'Applications'
    applications_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(APP_PATH, APP_PAYLOAD_PATH, dirs_exist_ok=True)
    shutil.copy2(UNINSTALLER_SOURCE, UNINSTALLER_PAYLOAD_PATH)
    UNINSTALLER_PAYLOAD_PATH.chmod(0o755)
    shutil.copy2(UNINSTALLER_SOURCE, UNINSTALLER_DIST)
    UNINSTALLER_DIST.chmod(0o755)


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    if BUILD.exists():
        shutil.rmtree(BUILD)

    run([PYTHON, '-m', 'pip', 'install', '-r', 'requirements.txt', 'py2app'])
    run([PYTHON, 'setup.py', 'py2app'])

    if not APP_PATH.exists():
        raise SystemExit(f'Missing app bundle: {APP_PATH}')
    if not UNINSTALLER_SOURCE.exists():
        raise SystemExit(f'Missing uninstaller template: {UNINSTALLER_SOURCE}')

    prepare_payload()

    if PKG_PATH.exists():
        PKG_PATH.unlink()

    run([
        'pkgbuild',
        '--root', str(PAYLOAD_ROOT),
        '--install-location', '/',
        '--identifier', 'com.aigrantsindia.shipmd.pkg',
        '--version', '0.1.0',
        str(PKG_PATH),
    ])

    print(f'Built app bundle: {APP_PATH}')
    print(f'Built uninstaller: {UNINSTALLER_DIST}')
    print(f'Built installer: {PKG_PATH}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
