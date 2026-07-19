#!/bin/bash
set -euo pipefail

TAG="${1:-}"
if [ -z "$TAG" ]; then
  echo "Usage: $0 <tag>" >&2
  echo "Example: $0 v0.1.0" >&2
  exit 1
fi

if ! command -v gh >/dev/null 2>&1; then
  echo "gh CLI is required to create a GitHub release." >&2
  exit 1
fi

for file in   dist/ship-md-installer.dmg   dist/ship-md-installer.pkg   "dist/Uninstall ship.md.command"
do
  if [ ! -f "$file" ]; then
    echo "Missing release asset: $file" >&2
    exit 1
  fi
done

gh release create "$TAG"   dist/ship-md-installer.dmg   dist/ship-md-installer.pkg   "dist/Uninstall ship.md.command"   --title "$TAG"   --generate-notes
