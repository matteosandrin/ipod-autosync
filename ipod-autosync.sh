#!/bin/bash
# Run by launchd on each volume mount. For each mounted iPod that has a
# config in ipods/, sync and eject. Guarded by a lock so overlapping runs
# do not stack.

set -u

LOCK="/tmp/ipod-autosync.lock"
LOG="$HOME/Library/Logs/ipod-autosync.log"
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
SCRIPT="$REPO_DIR/ipod-autosync.applescript"

log() {
	echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

# Print the ID of the iPod at mount point $1: the serial number in SysInfo.
# Some models do not have SysInfo. For them, use the volume UUID.
ipod_id() {
	local id
	id=$(sed -n 's/^pszSerialNumber: *//p' "$1/iPod_Control/Device/SysInfo" 2>/dev/null | tr -d '[:space:]')
	if [ -z "$id" ]; then
		id=$(diskutil info "$1" | sed -n 's/^ *Volume UUID: *//p')
	fi
	echo "$id"
}

# Each iPod can mount with the same volume name (the second one as "iPod 1").
shopt -s nullglob
ipods=(/Volumes/*/iPod_Control)
# Most mounts are not an iPod. Exit before we write to the log.
if [ ${#ipods[@]} -eq 0 ]; then
	exit 0
fi

exec >>"$LOG" 2>&1

# Non-blocking lock via mkdir (atomic on macOS).
if ! mkdir "$LOCK" 2>/dev/null; then
	exit 0
fi
trap 'rmdir "$LOCK"' EXIT

# An iPod can mount while we sync another, and its launchd run exits at the
# lock. So scan again after each iPod, until each mounted iPod had a turn.
seen=" "
while true; do
	mnt=""
	for d in /Volumes/*/iPod_Control; do
		m="${d%/iPod_Control}"
		case "$seen" in *" $m "*) continue ;; esac
		mnt="$m"
		break
	done
	[ -n "$mnt" ] || break
	seen="$seen$mnt "

	id=$(ipod_id "$mnt")
	# Use ipods/<id>.conf. If it does not exist, use ipods/default.conf.
	conf="$REPO_DIR/ipods/$id.conf"
	[ -f "$conf" ] || conf="$REPO_DIR/ipods/default.conf"
	log "iPod $id mounted at $mnt, config $(basename "$conf")"
	if [ ! -f "$conf" ]; then
		log "result: skipped, no config. Copy ipods/example.conf to ipods/$id.conf"
		continue
	fi

	# Read the config in a subshell, so that its values do not go to the next iPod.
	(
		LIBRARY="" STEPS="" PODCASTS_DIR="" NOTES_CONF=""
		. "$conf"
		result=$(/usr/bin/osascript "$SCRIPT" "$mnt" "$id" "$LIBRARY" "$STEPS" "$PODCASTS_DIR" "$NOTES_CONF" 2>&1)
		log "result: $result"
	)
done
