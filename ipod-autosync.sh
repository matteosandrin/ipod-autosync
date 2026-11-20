#!/bin/bash
# Run by launchd on each volume mount. If the iPod is mounted, sync and
# eject. Guarded by a lock so overlapping runs do not stack.

set -u

LOCK="/tmp/ipod-autosync.lock"
LOG="$HOME/Library/Logs/ipod-autosync.log"
# The AppleScript is next to this script, in the repo.
SCRIPT="$(cd "$(dirname "$0")" && pwd)/ipod-autosync.applescript"
IPOD_DIR="/Volumes/iPod/iPod_Control"

# Most mounts are not the iPod. Exit before we write to the log.
if [ ! -d "$IPOD_DIR" ]; then
	exit 0
fi

exec >>"$LOG" 2>&1

# Non-blocking lock via mkdir (atomic on macOS).
if ! mkdir "$LOCK" 2>/dev/null; then
	exit 0
fi
trap 'rmdir "$LOCK"' EXIT

echo "[$(date '+%Y-%m-%d %H:%M:%S')] iPod mounted"
result=$(/usr/bin/osascript "$SCRIPT" 2>&1)
echo "[$(date '+%Y-%m-%d %H:%M:%S')] result: $result"
