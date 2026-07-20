from __future__ import annotations

import subprocess
from pathlib import Path

from .assets import tray_icon_path
from .service import build_service


def _open_in_finder(path: Path) -> None:
    resolved = path.expanduser()
    if resolved.is_dir():
        subprocess.run(['open', str(resolved)], check=False)
    else:
        subprocess.run(['open', '-R', str(resolved)], check=False)


def _open_url(url: str) -> None:
    subprocess.run(['open', url], check=False)


def run_tray(root_path=None, support_dir=None) -> None:
    try:
        import rumps
    except ImportError as exc:
        raise SystemExit('rumps is required for the tray app. Install dependencies with pip install -r requirements.txt') from exc

    service = build_service(root_path=root_path, support_dir=support_dir)

    class ShipTrayApp(rumps.App):
        def __init__(self):
            super().__init__('ship.md', title='ship.md', icon=str(tray_icon_path()), template=True, quit_button=None)
            self.menu = [
                rumps.MenuItem('Open Folder', callback=lambda _sender: _open_in_finder(service.root_path)),
                rumps.MenuItem('Open Database', callback=lambda _sender: _open_in_finder(service.support_dir / 'inventory.db')),
                rumps.MenuItem('Contact Bosky', callback=lambda _sender: _open_url('https://x.com/boskykode')),
                rumps.MenuItem('Quit', callback=self.quit_app),
            ]

        def quit_app(self, _sender=None):
            service.stop()
            rumps.quit_application()

    app = ShipTrayApp()
    service.start()
    app.run()
