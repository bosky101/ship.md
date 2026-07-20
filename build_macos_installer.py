from __future__ import annotations

import shutil
import subprocess

from pathlib import Path

ROOT = Path(__file__).resolve().parent
version_scope = {}
exec((ROOT / 'ship' / 'version.py').read_text(encoding='utf-8'), version_scope)
APP_VERSION = version_scope['APP_VERSION']
PYTHON = shutil.which('python3') or 'python3'
DIST = ROOT / 'dist'
BUILD = ROOT / 'build'
PAYLOAD_ROOT = BUILD / 'pkgroot'
DMG_STAGING_ROOT = BUILD / 'dmgroot'
APP_PATH = DIST / 'ship.md.app'
PKG_PATH = DIST / 'ship-md-installer.pkg'
DMG_PATH = DIST / 'ship-md-installer.dmg'
DMG_VOLUME_NAME = 'ship.md Installer'
UNINSTALLER_SOURCE = ROOT / 'scripts' / 'uninstall-ship-md.command'
UNINSTALLER_DIST = DIST / 'Uninstall ship.md.command'
UNINSTALLER_PAYLOAD_PATH = PAYLOAD_ROOT / 'Applications' / 'Uninstall ship.md.command'
APP_PAYLOAD_PATH = PAYLOAD_ROOT / 'Applications' / 'ship.md.app'
DMG_PKG_PATH = DMG_STAGING_ROOT / PKG_PATH.name
DMG_HELPER_SOURCE = ROOT / 'scripts' / 'open-installer.command'
DMG_HELPER_PATH = DMG_STAGING_ROOT / 'Open Installer.command'
DMG_README_SOURCE = ROOT / 'assets' / 'dmg-readme.txt'
DMG_README_PATH = DMG_STAGING_ROOT / 'README.txt'


def run(cmd: list[str]) -> None:
    print('+', ' '.join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)


def prepare_pkg_payload() -> None:
    applications_dir = PAYLOAD_ROOT / 'Applications'
    applications_dir.mkdir(parents=True, exist_ok=True)
    shutil.copytree(APP_PATH, APP_PAYLOAD_PATH, dirs_exist_ok=True)
    shutil.copy2(UNINSTALLER_SOURCE, UNINSTALLER_PAYLOAD_PATH)
    UNINSTALLER_PAYLOAD_PATH.chmod(0o755)
    shutil.copy2(UNINSTALLER_SOURCE, UNINSTALLER_DIST)
    UNINSTALLER_DIST.chmod(0o755)


def prepare_dmg_payload() -> None:
    DMG_STAGING_ROOT.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PKG_PATH, DMG_PKG_PATH)
    shutil.copy2(DMG_HELPER_SOURCE, DMG_HELPER_PATH)
    DMG_HELPER_PATH.chmod(0o755)
    shutil.copy2(DMG_README_SOURCE, DMG_README_PATH)


def build_pkg() -> None:
    if PKG_PATH.exists():
        PKG_PATH.unlink()
    run([
        'pkgbuild',
        '--root', str(PAYLOAD_ROOT),
        '--install-location', '/',
        '--identifier', 'com.boskykode.shipmd.pkg',
        '--version', APP_VERSION,
        str(PKG_PATH),
    ])


def build_dmg() -> None:
    if DMG_PATH.exists():
        DMG_PATH.unlink()
    run([
        'hdiutil',
        'create',
        '-volname', DMG_VOLUME_NAME,
        '-srcfolder', str(DMG_STAGING_ROOT),
        '-format', 'UDZO',
        '-ov',
        str(DMG_PATH),
    ])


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
    if not DMG_HELPER_SOURCE.exists():
        raise SystemExit(f'Missing dmg helper template: {DMG_HELPER_SOURCE}')
    if not DMG_README_SOURCE.exists():
        raise SystemExit(f'Missing dmg readme template: {DMG_README_SOURCE}')

    prepare_pkg_payload()
    build_pkg()
    prepare_dmg_payload()
    build_dmg()

    print(f'Built app bundle: {APP_PATH}')
    print(f'Built uninstaller: {UNINSTALLER_DIST}')
    print(f'Built installer: {PKG_PATH}')
    print(f'Built dmg installer: {DMG_PATH}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
