# ship.md tray inventory watcher

ship.md is the macOS menu bar app name and routing document name for this project. It watches a root folder called `cp` (default: `~/cp`) and routes inventory files based on `ship.md` documents.

What it does:
- Watches a root folder called `cp`.
- Prompts for `location` and `email` when a new direct child folder is created.
- Treats any `ship.md` inside watched folders as routing context.
- Reads inventory filenames and contacts from `ship.md`.
- When a `.zip` file is dropped into a watched folder, it unzips it, inspects filenames, and moves matching inventory files.
- When images are dropped, it sends the image plus all `ship.md` context to the Nous inference API.
- If a text file says quantities like `we have 10 apples`, those quantities are indexed in SQLite and move with the file.
- Uses tool-style movement actions: `mv`, `sendWhatsapp`, `sendEmail`, `makeCall`, `showToast`.
- Detects filesystem moves done by Finder or command line.
- Writes audit trails to JSON.

Default paths:
- Watched root: `~/cp`
- Support/config: `~/Library/Application Support/ship-md/`
- Audit trail: `~/Library/Application Support/ship-md/audit-trail.json`
- Inventory index: `~/Library/Application Support/ship-md/inventory.db`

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

## Setup

```bash
cd cp
python3 -m pip install -r requirements.txt
python3 -m ship bootstrap
python3 -m ship location-endpoint warehouse-a   --email-endpoint https://example.com/email   --whatsapp-endpoint https://example.com/whatsapp   --call-endpoint https://example.com/call
python3 -m ship add-subscriber warehouse-a   --email ops@example.com   --whatsapp +15551234567   --phone +15557654321
python3 -m ship run
```


## Build macOS installer

```bash
cd cp
python3 build_macos_installer.py
```

Artifacts:
- `cp/dist/ship.md.app`
- `cp/dist/ship-md-installer.pkg`

## Commands

- `python3 -m ship bootstrap`
- `python3 -m ship run`
- `python3 -m ship headless`
- `python3 -m ship show-config`
- `python3 -m ship show-audit`
- `python3 -m ship location-endpoint <location> --email-endpoint URL --whatsapp-endpoint URL --call-endpoint URL`
- `python3 -m ship add-subscriber <location> --email you@example.com --whatsapp +1555... --phone +1555...`
- `python3 -m ship mv <from> <to> --message "operator requested move"`

## Environment

- `HERMES_PORTAL_API_KEY` for image recognition and movement-planning inference.
- `SHIP_ROOT_PATH` or `CP_ROOT_PATH` to override the watched root.
- `SHIP_SUPPORT_DIR` or `CP_SUPPORT_DIR` to override config storage.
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
