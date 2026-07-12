#!/bin/bash
set -euo pipefail

APP_PATH="/Applications/ship.md.app"
UNINSTALLER_PATH="/Applications/Uninstall ship.md.command"
RECEIPT_ID="com.boskykode.shipmd.pkg"
LEGACY_RECEIPT_ID="com.aigrantsindia.shipmd.pkg"
CURRENT_USER="$(stat -f%Su /dev/console)"
SUPPORT_DIR="/Users/${CURRENT_USER}/Library/Application Support/ship-md"

read -r -d '' UNINSTALL_SCRIPT <<'EOS' || true
set -euo pipefail
APP_PATH="/Applications/ship.md.app"
UNINSTALLER_PATH="/Applications/Uninstall ship.md.command"
RECEIPT_ID="com.boskykode.shipmd.pkg"
LEGACY_RECEIPT_ID="com.aigrantsindia.shipmd.pkg"
CURRENT_USER="$(stat -f%Su /dev/console)"
SUPPORT_DIR="/Users/${CURRENT_USER}/Library/Application Support/ship-md"

/usr/bin/pkill -f "$APP_PATH" 2>/dev/null || true
/bin/rm -rf "$APP_PATH"
/usr/sbin/pkgutil --forget "$RECEIPT_ID" >/dev/null 2>&1 || true
/usr/sbin/pkgutil --forget "$LEGACY_RECEIPT_ID" >/dev/null 2>&1 || true
/bin/chmod -R u+rwX "$SUPPORT_DIR" 2>/dev/null || true
if [ -d "$SUPPORT_DIR" ]; then
  /bin/echo "Support files left in: $SUPPORT_DIR"
fi
/bin/rm -f "$UNINSTALLER_PATH"
EOS

osascript <<OSA
set confirmed to button returned of (display dialog "Uninstall ship.md from this Mac?

This removes the app bundle and installer receipts.
It leaves your support data in ~/Library/Application Support/ship-md." buttons {"Cancel", "Uninstall"} default button "Uninstall" with icon caution)
if confirmed is not "Uninstall" then
  error number -128
end if

do shell script $(printf '%q' "$UNINSTALL_SCRIPT") with administrator privileges

display dialog "ship.md was removed.

Support data was left in:
$SUPPORT_DIR" buttons {"OK"} default button "OK"
OSA
