# ship.md tray inventory watcher

![ship cover](cover.png)

ship.md is the macOS menu bar app name and routing document name for this project. It watches a root folder called `ship` (recommended: `~/ship`) and routes inventory files based on `ship.md` documents.

What it does:
- Watches a root folder called `ship`.
- Prompts for `location` and `email` when a new direct child folder is created.
- Treats any `ship.md` inside watched folders as routing context.
- Reads inventory filenames and contacts from `ship.md`.
- When a `.zip` file is dropped into a watched folder, it unzips it, inspects filenames, and moves matching inventory files.
- When images are dropped, it sends the image plus all `ship.md` context to the Nous inference API.
- If a text file says quantities like `we have 10 apples`, those quantities are indexed in SQLite and move with the file.
- Uses tool-style movement actions: `mv`, `sendUberDelivery`, `sendWhatsapp`, `sendEmail`, `makeCall`, `showToast`.
- Detects filesystem moves done by Finder or command line.
- Writes audit trails to JSON.
- Logs each configured email, WhatsApp, and call webhook as correlated `webhook_attempted`,
  `webhook_succeeded`, or `webhook_failed` audit events.
- Indexes `## Webhook` definitions from every `ship.md` in SQLite. Live file events invoke
  applicable webhooks from the root down to the nearest folder; startup backfills only index them.

Recommended paths:
- Watched root: `~/ship` (set `SHIP_ROOT_PATH=~/ship`; the legacy compatibility with `CP_ROOT_PATH` remains available)
- Support/config: `~/ship/.ship/`
- Audit trail: `~/ship/.ship/audit-trail.json`
- Inventory and webhook index: `~/ship/.ship/inventory.db`

## ship.md format

Example:

```md
# Warehouse ship.md

## Inventory
- laptop
- monitor
- contract

## Contacts
- email: ops@example.com
- whatsapp: +15551234567
- call: +15557654321
```

If an arriving file name matches one of the inventory items, ship.md can move it into that folder and notify contacts.

Webhook definitions may use `${ENV_VAR}` for secrets and `{{ context.* }}`, `{{ event.* }}`,
or `{{ inventory }}` templates. Authorization headers are redacted from audit logs.

## Setup

```bash
cd ship
export SHIP_ROOT_PATH=~/ship
python3 -m pip install -r requirements.txt
python3 -m ship bootstrap
python3 -m ship location-endpoint warehouse-a   --email-endpoint https://example.com/email   --whatsapp-endpoint https://example.com/whatsapp   --call-endpoint https://example.com/call
python3 -m ship add-subscriber warehouse-a   --email ops@example.com   --whatsapp +15551234567   --phone +15557654321
python3 -m ship run
```


## Build macOS installer

```bash
cd ship
make build
```

Useful targets:

```bash
make clean
make build
make reinstall
```

Artifacts:
- `dist/ship.md.app`
- `dist/ship-md-installer.pkg`
- `dist/ship-md-installer.dmg`
- `dist/Uninstall ship.md.command`

`make reinstall` will uninstall the current system app, install the freshly built package, and launch `ship.md`.

To distribute a disk image installer:
- run `make build`
- open `dist/ship-md-installer.dmg`
- inside the mounted image, use `Open Installer.command` for a one-click install/reinstall
- or double-click `ship-md-installer.pkg` directly
- `README.txt` inside the mounted image explains install, reinstall, legacy receipt cleanup, and uninstall flow
- `scripts/reinstall-ship-md.command` now prefers the DMG helper when `dist/ship-md-installer.dmg` is available

## Commands

- `python3 -m ship bootstrap`
- `python3 -m ship run`
- `python3 -m ship headless`
- `python3 -m ship show-config`
- `python3 -m ship show-audit`
- `python3 -m ship admin --host 127.0.0.1 --port 8765`
- `python3 -m ship location-endpoint <location> --email-endpoint URL --whatsapp-endpoint URL --call-endpoint URL`
- `python3 -m ship add-subscriber <location> --email you@example.com --whatsapp +1555... --phone +1555...`
- `python3 -m ship mv <from> <to> --message "operator requested move"`

## Environment

- `HERMES_PORTAL_API_KEY` for image recognition and movement-planning inference.
- `SHIP_ROOT_PATH` to set the watched root (for example `~/ship`). Legacy `CP_ROOT_PATH` is also still supported.
- `SHIP_SUPPORT_DIR` or `CP_SUPPORT_DIR` to override config storage. By default, state is stored in `.ship/` under the watched root.
- `SHIP_EMAIL_ENDPOINT` / `CP_EMAIL_ENDPOINT`
- `SHIP_WHATSAPP_ENDPOINT` / `CP_WHATSAPP_ENDPOINT`
- `SHIP_CALL_ENDPOINT` / `CP_CALL_ENDPOINT`
- `SHIP_VISION_MODEL` / `CP_VISION_MODEL`

## Audit trail

The audit JSON includes events like:
- `folder_registered`
- `ship_updated`
- `zip_extracted`
- `file_observed`
- `movement_executed`
- `service_started`
- `service_stopped`

## Admin portal

The project includes a lightweight admin portal for operators to inspect runtime state.

Run it with:

```bash
python3 -m ship admin --host 127.0.0.1 --port 8765
```

Then open `http://127.0.0.1:8765` in a browser.

Views:
- Dashboard with summary counts and recent activity
- Inventory table backed by `inventory.db`
- Audit log viewer backed by `audit-trail.json`
- Config viewer backed by `config.json`

JSON endpoints:
- `/api/summary`
- `/api/inventory`
- `/api/logs`
- `/api/config`

## Icons

The macOS app bundle and installer use:
- `ship/assets/ship-icon.icns` as the app icon
- `ship/assets/ship-icon.png` as the source render
- `ship/assets/trayTemplate.png` as the monochrome menu bar icon

The tray icon is configured as a macOS template image so it adapts to light/dark menu bar appearances.

## Uninstall

The macOS installer also ships an uninstaller:
- `/Applications/Uninstall ship.md.command`
- `dist/Uninstall ship.md.command`

Double-clicking it will:
- prompt for confirmation
- stop the running ship.md app if needed
- remove `/Applications/ship.md.app`
- forget the installer receipt `com.boskykode.shipmd.pkg`

It intentionally leaves support data in:
- `~/ship/.ship/`

That keeps audit logs and local state unless you remove them manually.
