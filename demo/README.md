# ship.md demo snapshot

This folder is a static snapshot of the current local admin portal state.

Source server:
- python3 -m ship admin --host 127.0.0.1 --port 8876

Captured files:
- index.html
- inventory.html
- logs.html
- config.html
- api/summary.json
- api/inventory.json
- api/logs.json
- api/config.json

Snapshot summary:
- root_path: /Users/bosky/cp
- support_dir: /Users/bosky/Library/Application Support/ship-md
- folder_count: 9
- location_count: 8
- inventory_row_count: 0
- audit_event_count: 224
- latest_event_type: service_stopped
- latest_event_timestamp: 2026-07-12T10:06:47.644751+00:00

Notes:
- There is no React app in this repo right now.
- This demo folder preserves the current Python admin portal output and current data as static files.
