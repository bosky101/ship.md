#!/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DMG_PATH="$ROOT/dist/ship-md-installer.dmg"
PKG_PATH="$ROOT/dist/ship-md-installer.pkg"
APP_PATH="/Applications/ship.md.app"
UNINSTALLER_PATH="/Applications/Uninstall ship.md.command"
RECEIPT_ID="com.boskykode.shipmd.pkg"
LEGACY_RECEIPT_ID="com.aigrantsindia.shipmd.pkg"

cleanup_dmg_mounts() {
  shopt -s nullglob
  for mount_path in /Volumes/ship.md\ Installer*; do
    if [ -d "$mount_path" ]; then
      hdiutil detach "$mount_path" -force >/dev/null 2>&1 || true
    fi
  done
  shopt -u nullglob
}

fallback_pkg_install() {
  if [ ! -f "$PKG_PATH" ]; then
    echo "Missing installer package: $PKG_PATH" >&2
    exit 1
  fi

  REINSTALL_COMMAND="/usr/bin/pkill -f '$APP_PATH' 2>/dev/null || true; /bin/rm -rf '$APP_PATH'; /bin/rm -f '$UNINSTALLER_PATH'; /usr/sbin/pkgutil --forget '$RECEIPT_ID' >/dev/null 2>&1 || true; /usr/sbin/pkgutil --forget '$LEGACY_RECEIPT_ID' >/dev/null 2>&1 || true; /usr/sbin/installer -pkg '$PKG_PATH' -target /; /usr/bin/open '$APP_PATH'"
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
}

if [ -f "$DMG_PATH" ]; then
  cleanup_dmg_mounts
  ATTACH_OUTPUT="$(hdiutil attach "$DMG_PATH")"
  MOUNT_PATH="$(printf '%s
' "$ATTACH_OUTPUT" | awk -F '	' '/\/Volumes\/ship\.md Installer/ {print $NF}' | tail -1)"
  if [ -n "$MOUNT_PATH" ] && [ -x "$MOUNT_PATH/Open Installer.command" ]; then
    "$MOUNT_PATH/Open Installer.command"
    hdiutil detach "$MOUNT_PATH" -force >/dev/null 2>&1 || true
    exit 0
  fi
  cleanup_dmg_mounts
fi

fallback_pkg_install
