from __future__ import annotations

import subprocess

from .service import build_service


def run_tray(root_path=None, support_dir=None) -> None:
    try:
        import rumps
    except ImportError as exc:
        raise SystemExit('rumps is required for the tray app. Install dependencies with pip install -r requirements.txt') from exc

    service = build_service(root_path=root_path, support_dir=support_dir)

    class ShipTrayApp(rumps.App):
        def __init__(self):
            super().__init__('ship.md', quit_button=None)
            self.menu = ['Open CP Root', 'Open Config', 'Open Audit', 'Start Watcher', 'Stop Watcher', 'Quit']

        @rumps.clicked('Open CP Root')
        def open_root(self, _sender):
            subprocess.run(['open', str(service.root_path)], check=False)

        @rumps.clicked('Open Config')
        def open_config(self, _sender):
            service.bootstrap()
            subprocess.run(['open', str(service.support_dir / 'config.json')], check=False)

        @rumps.clicked('Open Audit')
        def open_audit(self, _sender):
            service.bootstrap()
            subprocess.run(['open', str(service.support_dir / 'audit-trail.json')], check=False)

        @rumps.clicked('Start Watcher')
        def start(self, _sender):
            if service.observer is None:
                service.start()

        @rumps.clicked('Stop Watcher')
        def stop(self, _sender):
            service.stop()

        @rumps.clicked('Quit')
        def quit_app(self, _sender):
            service.stop()
            rumps.quit_application()

    app = ShipTrayApp()
    service.start()
    app.run()
