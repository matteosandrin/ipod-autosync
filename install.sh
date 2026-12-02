#!/bin/bash
# Install ipod-autosync for the current user: the venv for the steps and
# the launchd agent. The agent runs the scripts from this repo.
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHON="${PYTHON:-/usr/local/bin/python3}"
AGENTS_DIR="$HOME/Library/LaunchAgents"
PLIST="com.matteo.ipod-autosync.plist"

mkdir -p "$AGENTS_DIR" "$HOME/Library/Logs"

"$PYTHON" -m venv "$SRC_DIR/.venv"
"$SRC_DIR/.venv/bin/pip" install --quiet --upgrade -r "$SRC_DIR/requirements.txt"

launchctl unload "$AGENTS_DIR/$PLIST" 2>/dev/null || true
sed "s|__REPO_DIR__|$SRC_DIR|" "$SRC_DIR/$PLIST" > "$AGENTS_DIR/$PLIST"
# Earlier versions put copies of the scripts in ~/bin.
rm -f "$HOME/bin/ipod-autosync.sh" "$HOME/bin/ipod-autosync.applescript"
launchctl load "$AGENTS_DIR/$PLIST"

echo "Installed. Status:"
launchctl list | grep ipod-autosync || echo "(not listed - check Console for errors)"
echo
if ! ls "$SRC_DIR"/ipods/*.conf 2>/dev/null | grep -qv /example.conf; then
	echo "Note: no iPod is synced until you write ipods/<id>.conf or ipods/default.conf (see ipods/example.conf)."
fi
if [ ! -f "$SRC_DIR/steps/notes/notes.conf" ]; then
	echo "Note: write the note titles to copy in steps/notes/notes.conf."
fi
echo "Tail the log with: tail -f ~/Library/Logs/ipod-autosync.log"
echo "Note: on first run, approve the Automation prompt for iTunes."
