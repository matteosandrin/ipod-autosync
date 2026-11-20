#!/bin/bash
# Remove the ipod-autosync launchd agent, the venv and the step caches.
set -u

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
AGENTS_DIR="$HOME/Library/LaunchAgents"
PLIST="com.matteo.ipod-autosync.plist"

launchctl unload "$AGENTS_DIR/$PLIST" 2>/dev/null || true
rm -f "$AGENTS_DIR/$PLIST"
rm -rf "$SRC_DIR/.venv"
rm -rf "$HOME/Library/Caches/ipod-podcast-artwork"
rm -rf "$HOME/Library/Caches/ipod-podcast-metadata"
rm -rf /tmp/ipod-autosync.lock

echo "Uninstalled. Logs left in ~/Library/Logs/ipod-*.log (remove manually if desired)."
