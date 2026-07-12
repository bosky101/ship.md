from __future__ import annotations

import shutil
import subprocess

from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = shutil.which('python3') or 'python3'
DIST = ROOT / 'dist'
BUILD = ROOT / 'build'
APP_PATH = DIST / 'ship.md.app'
PKG_PATH = DIST / 'ship-md-installer.pkg'


def run(cmd: list[str]) -> None:
    print('+', ' '.join(cmd))
    subprocess.run(cmd, cwd=ROOT, check=True)


def main() -> int:
    if DIST.exists():
        shutil.rmtree(DIST)
    if BUILD.exists():
        shutil.rmtree(BUILD)

    run([PYTHON, '-m', 'pip', 'install', 'py2app'])
    run([PYTHON, 'setup.py', 'py2app'])

    if not APP_PATH.exists():
        raise SystemExit(f'Missing app bundle: {APP_PATH}')

    if PKG_PATH.exists():
        PKG_PATH.unlink()

    run([
        'pkgbuild',
        '--component', str(APP_PATH),
        '--install-location', '/Applications',
        '--identifier', 'com.aigrantsindia.shipmd.pkg',
        '--version', '0.1.0',
        str(PKG_PATH),
    ])

    print(f'Built app bundle: {APP_PATH}')
    print(f'Built installer: {PKG_PATH}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
