#!/usr/bin/env python3
# Fix the tags of podcast episodes in the iTunes library, so the iPod lists
# each episode under its show name.
#
# - Move the host from Artist to Composer.
# - Write the show name (the Album tag) to Artist.

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path

from mutagen.id3 import ID3, TCOM, TPE1, ID3NoHeaderError

PODCASTS_DIR = Path.home() / "Music/iTunes/iTunes Media/Podcasts"
CACHE_DIR = Path.home() / "Library/Caches/ipod-podcast-metadata"
# Albums that iTunes must still refresh. Kept across runs.
PENDING_FILE = CACHE_DIR / "pending-refresh.json"

log = logging.getLogger("podcast-metadata")


def text(tags, key):
    return str(tags[key]).strip() if key in tags else ""


def process(path, dry_run):
    # Return the show name if the file was fixed, else None.
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        log.warning("no ID3 tags in %s", path)
        return None

    show = text(tags, "TALB")
    host = text(tags, "TPE1")
    if not show:
        log.warning("no album tag in %s", path)
        return None
    if host == show:
        return None

    log.info(
        "%sartist %r -> %r, composer %r -> %r in %s",
        "[dry run] " if dry_run else "",
        host,
        show,
        text(tags, "TCOM"),
        host or text(tags, "TCOM"),
        path,
    )
    if dry_run:
        return show

    # If there is no host, keep the composer that is there.
    if host:
        tags.setall("TCOM", [TCOM(encoding=3, text=tags["TPE1"].text)])
    tags.setall("TPE1", [TPE1(encoding=3, text=[show])])
    # Keep v2.4 files as v2.4. Write v2.2 and v2.3 files as v2.3.
    tags.save(path, v2_version=4 if tags.version >= (2, 4, 0) else 3)
    return show


def refresh_itunes(albums):
    # Make iTunes read the new tags from the files before the next sync.
    # Return the albums that were not refreshed.
    pending = set(albums)
    running = subprocess.run(["pgrep", "-x", "iTunes"], stdout=subprocess.DEVNULL)
    if not pending or running.returncode:
        return pending
    for album in sorted(albums):
        quoted = album.replace("\\", "\\\\").replace('"', '\\"')
        script = f"""
with timeout of 60 seconds
    tell application "iTunes"
        -- Get the list once. Refresh can change the sort order of the query.
        set ts to (every file track of library playlist 1 whose album is "{quoted}")
        repeat with t in ts
            refresh t
        end repeat
    end tell
end timeout
"""
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=90,
            )
        except subprocess.TimeoutExpired:
            log.warning("iTunes did not respond, retry refresh next run")
            return pending
        if result.returncode:
            log.warning("iTunes refresh failed for %r: %s", album, result.stderr.strip())
            # -1712 is an AppleEvent timeout. iTunes is busy, so stop.
            if "-1712" in result.stderr:
                return pending
        else:
            log.info("refreshed %r in iTunes", album)
            pending.discard(album)
    return pending


def load_pending():
    try:
        return set(json.loads(PENDING_FILE.read_text()))
    except (FileNotFoundError, ValueError):
        return set()


def save_pending(albums):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    PENDING_FILE.write_text(json.dumps(sorted(albums)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=PODCASTS_DIR)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    fixed_albums = set()
    checked = failed = 0
    for path in sorted(args.dir.rglob("*.mp3")):
        checked += 1
        try:
            album = process(path, args.dry_run)
        except Exception as e:
            log.error("failed on %s: %s", path, e)
            failed += 1
            continue
        if album is not None:
            fixed_albums.add(album)

    log.info("checked %d files, %d failed", checked, failed)
    if not args.dry_run:
        save_pending(refresh_itunes(load_pending() | fixed_albums))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
