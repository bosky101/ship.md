from __future__ import annotations

from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=1)
def package_assets_dir() -> Path:
    return Path(__file__).resolve().parent / 'assets'


def app_icon_path() -> Path:
    return package_assets_dir() / 'ship-icon.icns'


def app_icon_png_path() -> Path:
    return package_assets_dir() / 'ship-icon.png'


def tray_icon_path() -> Path:
    return package_assets_dir() / 'trayTemplate.png'
