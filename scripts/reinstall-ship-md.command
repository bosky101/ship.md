#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PKG_PATH="$ROOT/dist/ship-md-installer.pkg"
APP_PATH="/Applications/ship.md.app"
UNINSTALLER_PATH="/Applications/Uninstall ship.md.command"
RECEIPT_ID="com.aigrantsindia.shipmd.pkg"

if [ ! -f "$PKG_PATH" ]; then
  echo "Missing installer package: $PKG_PATH" >&2
  exit 1
fi

REINSTALL_COMMAND="/usr/bin/pkill -f '$APP_PATH' 2>/dev/null || true; /bin/rm -rf '$APP_PATH'; /bin/rm -f '$UNINSTALLER_PATH'; /usr/sbin/pkgutil --forget '$RECEIPT_ID' >/dev/null 2>&1 || true; /usr/sbin/installer -pkg '$PKG_PATH' -target /; /usr/bin/open '$APP_PATH'"
export REINSTALL_COMMAND
ESCAPED_COMMAND="$({ python3 - <<'PY'
import json, os
print(json.dumps(os.environ['REINSTALL_COMMAND']))
PY
} )"

osascript <<OSA
set confirmed to button returned of (display dialog "Reinstall ship.md?

This will uninstall the existing app, install the freshly built package, and start ship.md." buttons {"Cancel", "Reinstall"} default button "Reinstall" with icon note)
if confirmed is not "Reinstall" then
  error number -128
end if

do shell script $ESCAPED_COMMAND with administrator privileges
OSA
