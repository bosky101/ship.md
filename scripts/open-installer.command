#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PKG_PATH="$SCRIPT_DIR/ship-md-installer.pkg"
APP_PATH="/Applications/ship.md.app"
UNINSTALLER_PATH="/Applications/Uninstall ship.md.command"
RECEIPT_ID="com.boskykode.shipmd.pkg"
LEGACY_RECEIPT_ID="com.aigrantsindia.shipmd.pkg"

if [ ! -f "$PKG_PATH" ]; then
  osascript -e 'display alert "ship.md installer" message "ship-md-installer.pkg was not found next to this helper." as critical'
  exit 1
fi

INSTALL_COMMAND="/usr/bin/pkill -f '$APP_PATH' 2>/dev/null || true; /bin/rm -rf '$APP_PATH'; /bin/rm -f '$UNINSTALLER_PATH'; /usr/sbin/pkgutil --forget '$RECEIPT_ID' >/dev/null 2>&1 || true; /usr/sbin/pkgutil --forget '$LEGACY_RECEIPT_ID' >/dev/null 2>&1 || true; /usr/sbin/installer -pkg '$PKG_PATH' -target /"
export INSTALL_COMMAND
ESCAPED_COMMAND="$({ python3 - <<'PY'
import json, os
print(json.dumps(os.environ['INSTALL_COMMAND']))
PY
} )"

osascript <<OSA
set confirmed to button returned of (display dialog "Install or reinstall ship.md?

This will replace any existing app in /Applications and then run the installer package from this disk image." buttons {"Cancel", "Install"} default button "Install" with icon note)
if confirmed is not "Install" then
  error number -128
end if

do shell script $ESCAPED_COMMAND with administrator privileges
OSA

if [ -d "$APP_PATH" ]; then
  open "$APP_PATH"
  osascript -e 'display notification "ship.md was installed to /Applications." with title "ship.md installer"'
else
  osascript -e 'display alert "ship.md installer" message "The installer finished but /Applications/ship.md.app was not found." as warning'
  exit 1
fi
