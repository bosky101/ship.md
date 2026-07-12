from __future__ import annotations

import argparse
import json
from pathlib import Path

from .admin import run_admin_portal
from .service import build_service, default_paths
from .tray import run_tray


def main() -> int:
    default_root, default_support = default_paths()
    parser = argparse.ArgumentParser(description='ship.md tray inventory watcher')
    parser.add_argument('--root', default=str(default_root), help='Watched root path (default: ~/ship)')
    parser.add_argument('--support-dir', default=str(default_support), help='Config + audit storage directory')
    subparsers = parser.add_subparsers(dest='command', required=True)

    subparsers.add_parser('bootstrap')
    subparsers.add_parser('run')
    subparsers.add_parser('headless')
    subparsers.add_parser('show-config')
    subparsers.add_parser('show-audit')

    admin_parser = subparsers.add_parser('admin')
    admin_parser.add_argument('--host', default='127.0.0.1', help='Admin portal bind host')
    admin_parser.add_argument('--port', type=int, default=8765, help='Admin portal bind port')

    endpoint_parser = subparsers.add_parser('location-endpoint')
    endpoint_parser.add_argument('location')
    endpoint_parser.add_argument('--email-endpoint')
    endpoint_parser.add_argument('--whatsapp-endpoint')
    endpoint_parser.add_argument('--call-endpoint')

    subscriber_parser = subparsers.add_parser('add-subscriber')
    subscriber_parser.add_argument('location')
    subscriber_parser.add_argument('--email')
    subscriber_parser.add_argument('--whatsapp')
    subscriber_parser.add_argument('--phone')

    mv_parser = subparsers.add_parser('mv')
    mv_parser.add_argument('source')
    mv_parser.add_argument('destination')
    mv_parser.add_argument('--message', default='operator requested move')

    args = parser.parse_args()
    service = build_service(root_path=args.root, support_dir=args.support_dir)

    if args.command == 'bootstrap':
        config = service.bootstrap()
        print(json.dumps(config.to_dict(), indent=2))
        return 0
    if args.command == 'location-endpoint':
        cfg = service.config_store.set_location_endpoints(
            args.location,
            args.email_endpoint,
            args.whatsapp_endpoint,
            args.call_endpoint,
        )
        print(json.dumps(cfg.to_dict(), indent=2))
        return 0
    if args.command == 'add-subscriber':
        cfg = service.config_store.add_subscriber(args.location, args.email, args.whatsapp, args.phone)
        print(json.dumps(cfg.to_dict(), indent=2))
        return 0
    if args.command == 'mv':
        result = service.manual_move(Path(args.source), Path(args.destination), message=args.message)
        print(json.dumps(result, indent=2))
        return 0
    if args.command == 'show-config':
        print(json.dumps(service.config_store.all().to_dict(), indent=2))
        return 0
    if args.command == 'show-audit':
        print(json.dumps(service.audit_logger.read_all(), indent=2))
        return 0
    if args.command == 'headless':
        service.run_forever()
        return 0
    if args.command == 'admin':
        run_admin_portal(root_path=args.root, support_dir=args.support_dir, host=args.host, port=args.port)
        return 0
    if args.command == 'run':
        run_tray(root_path=args.root, support_dir=args.support_dir)
        return 0
    parser.error('unknown command')
    return 2


if __name__ == '__main__':
    raise SystemExit(main())
