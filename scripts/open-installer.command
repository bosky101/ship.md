#!/bin/bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PKG_PATH="$SCRIPT_DIR/ship-md-installer.pkg"

if [ ! -f "$PKG_PATH" ]; then
  osascript -e 'display alert "ship.md installer" message "ship-md-installer.pkg was not found next to this helper." as critical'
  exit 1
fi

open "$PKG_PATH"
