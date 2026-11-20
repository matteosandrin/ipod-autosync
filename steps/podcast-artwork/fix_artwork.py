#!/usr/bin/env python3
# Find and fix podcast episodes in the iTunes library that have no usable
# embedded artwork, so the artwork syncs to the iPod.
#
# - Corrupt art (image bytes saved as UTF-8 text): decode back to the image.
# - Missing art: fetch the show artwork from the iTunes Search API and embed it.

import argparse
import json
import logging
import re
import ssl
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import certifi
from mutagen.id3 import APIC, ID3, ID3NoHeaderError, PictureType

PODCASTS_DIR = Path.home() / "Music/iTunes/iTunes Media/Podcasts"
CACHE_DIR = Path.home() / "Library/Caches/ipod-podcast-artwork"
CACHE_TTL = 7 * 24 * 3600
# Albums that iTunes must still refresh. Kept across runs.
PENDING_FILE = CACHE_DIR / "pending-refresh.json"
SEARCH_URL = "https://itunes.apple.com/search?"
SSL_CTX = ssl.create_default_context(cafile=certifi.where())

log = logging.getLogger("podcast-artwork")


def sniff(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


def repair(data):
    # Some feeds store the image bytes as UTF-8 text. Undo that encoding.
    try:
        fixed = data.decode("utf-8").encode("latin-1")
    except (UnicodeDecodeError, UnicodeEncodeError):
        return None
    return fixed if sniff(fixed) else None


def norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def http_get(url):
    with urllib.request.urlopen(url, timeout=30, context=SSL_CTX) as resp:
        return resp.read()


def fetch_artwork(show):
    cache = CACHE_DIR / (norm(show) + ".jpg")
    if cache.exists() and time.time() - cache.stat().st_mtime < CACHE_TTL:
        return cache.read_bytes()

    query = urllib.parse.urlencode(
        {"media": "podcast", "entity": "podcast", "limit": 10, "term": show}
    )
    results = json.loads(http_get(SEARCH_URL + query))["results"]
    match = next(
        (
            r
            for r in results
            if norm(r.get("collectionName", "")) == norm(show)
            and r.get("artworkUrl600")
        ),
        None,
    )
    if match is None:
        log.warning("no iTunes match for show %r", show)
        return None

    data = http_get(match["artworkUrl600"])
    if not sniff(data):
        log.warning("artwork for %r is not a JPEG or PNG", show)
        return None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return data


def process(path, artwork_for, dry_run):
    # Return the show name if the file was fixed, else None.
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    pics = tags.getall("APIC")
    if any(sniff(p.data) for p in pics):
        return None

    album = str(tags["TALB"]) if "TALB" in tags else ""
    show = album or path.parent.name

    art = next((fixed for p in pics if (fixed := repair(p.data))), None)
    action = "repaired"
    if art is None:
        art = artwork_for(show)
        action = "embedded show artwork in"
    if art is None:
        log.warning("no artwork found for %s", path)
        return None

    log.info("%s%s %s", "[dry run] " if dry_run else "", action, path)
    if dry_run:
        return album

    tags.delall("APIC")
    tags.add(
        APIC(
            encoding=0,
            mime=sniff(art),
            type=PictureType.COVER_FRONT,
            desc="",
            data=art,
        )
    )
    # Keep v2.4 files as v2.4. Write v2.2 and v2.3 files as v2.3.
    tags.save(path, v2_version=4 if tags.version >= (2, 4, 0) else 3)
    return album


def refresh_itunes(albums):
    # Make iTunes read the new artwork from the files before the next sync.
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
        repeat with t in (every file track of library playlist 1 whose album is "{quoted}")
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

    cache = {}

    def artwork_for(show):
        if show not in cache:
            try:
                cache[show] = fetch_artwork(show)
            except Exception as e:
                log.warning("could not fetch artwork for %r: %s", show, e)
                cache[show] = None
        return cache[show]

    fixed_albums = set()
    checked = failed = 0
    for path in sorted(args.dir.rglob("*.mp3")):
        checked += 1
        try:
            album = process(path, artwork_for, args.dry_run)
        except Exception as e:
            log.error("failed on %s: %s", path, e)
            failed += 1
            continue
        if album is not None:
            fixed_albums.add(album)

    log.info("checked %d files, %d failed", checked, failed)
    if not args.dry_run:
        save_pending(refresh_itunes((load_pending() | fixed_albums) - {""}))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
