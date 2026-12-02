#!/usr/bin/env python3
# Copy the Apple Notes named in notes.conf to the Notes folder of the iPod.
#
# - Start Notes.app hidden, so that it gets the changes from iCloud. Then quit it.
# - Read the notes from the Notes database. Automation access is not necessary.
# - Write each note as UTF-8 with a BOM, with the note title in a <TITLE> tag.
# - Replace characters that the iPod cannot show with ASCII, or remove them.

import argparse
import gzip
import json
import logging
import re
import sqlite3
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "notes.conf"
NOTES_DB = Path.home() / "Library/Group Containers/group.com.apple.notes/NoteStore.sqlite"
IPOD = Path("/Volumes/iPod")
CACHE_DIR = Path.home() / "Library/Caches/ipod-notes"
# Config title -> file name, for each file on the iPod that this script wrote.
WRITTEN_FILE = CACHE_DIR / "written.json"
# The iPod note reader can show only the first 4 KB of a note.
MAX_BYTES = 4096

# Notes.app writes this line to the system log when it has all the changes from iCloud.
SYNC_DONE = "Processed everything for full sync"
# Seconds to wait for that line. A sync usually takes less than 5 seconds.
SYNC_TIMEOUT = 60
# Quit Notes.app with NSRunningApplication. This does not use Apple events.
QUIT_NOTES = """
ObjC.import("AppKit");
var apps = $.NSRunningApplication.runningApplicationsWithBundleIdentifier("com.apple.Notes");
for (var i = 0; i < apps.count; i++) apps.objectAtIndex(i).terminate;
"""

# Paragraph style types in the Notes protobuf.
DOTTED, DASHED, NUMBERED, CHECKLIST = 100, 101, 102, 103
LIST_PREFIX = {DOTTED: "* ", DASHED: "- "}

# ASCII for characters that the iPod cannot show. This table has priority over is_renderable().
SUBSTITUTIONS = {
    **dict.fromkeys("‘’‚‛′‹›", "'"),
    **dict.fromkeys("“”„‟″«»", '"'),
    **dict.fromkeys("‐‑‒–⁃−", "-"),
    **dict.fromkeys("—―", "--"),
    **dict.fromkeys("•‣◦∙·▪●○", "*"),
    **dict.fromkeys("→⟶➔➜", "->"),
    **dict.fromkeys("✓✔☑✅", "[x]"),
    **dict.fromkeys("✗✘❌", "x"),
    "×": "x",
    "÷": "/",
    "⁄": "/",
    "∕": "/",
    "…": "...",
    "←": "<-",
    "↔": "<->",
    "⇒": "=>",
    "☐": "[ ]",
    "≤": "<=",
    "≥": ">=",
    "≠": "!=",
    "≈": "~",
    " ": " ",
    "­": "",
    "\t": "    ",
    " ": "\n",
}

log = logging.getLogger("ipod-notes")


def is_renderable(ch):
    # ASCII, Latin-1, Latin Extended-A, Greek and Cyrillic. Not emoji or symbols.
    o = ord(ch)
    return 0x20 <= o < 0x7F or ch == "\n" or 0xA1 <= o <= 0x17F or 0x370 <= o <= 0x4FF


def to_ascii(ch):
    if ch in SUBSTITUTIONS:
        return SUBSTITUTIONS[ch]
    if is_renderable(ch):
        return ch
    # Decompose (for example a ligature or a wide letter), then keep the parts that render.
    parts = unicodedata.normalize("NFKD", ch)
    return "".join(SUBSTITUTIONS.get(p, p if is_renderable(p) else "") for p in parts)


def sanitize(s):
    parts = [to_ascii(ch) for ch in s]
    out = "".join(parts)
    # Removed emoji leave extra spaces, for example "<emoji> Produce".
    if "" in parts:
        out = re.sub(" {2,}", " ", out).strip()
    return out


def varint(b, i):
    result = shift = 0
    while True:
        byte = b[i]
        i += 1
        result |= (byte & 0x7F) << shift
        shift += 7
        if byte < 0x80:
            return result, i


def fields(b):
    # Yield (field number, value) for each field of a protobuf message.
    i = 0
    while i < len(b):
        key, i = varint(b, i)
        wire_type = key & 7
        if wire_type == 0:
            value, i = varint(b, i)
        elif wire_type == 2:
            n, i = varint(b, i)
            value, i = b[i : i + n], i + n
        elif wire_type == 1:
            value, i = b[i : i + 8], i + 8
        elif wire_type == 5:
            value, i = b[i : i + 4], i + 4
        else:
            raise ValueError(f"unknown protobuf wire type {wire_type}")
        yield key >> 3, value


def field(b, number, default=b""):
    return dict(fields(b)).get(number, default)


def paragraphs(data):
    # Yield (text, style type, indent, checked) for each paragraph of a note.
    # NoteStoreProto.document(2).note(3) has the text(2) and the attribute runs(5).
    note = field(field(gzip.decompress(data), 2), 3)
    text = field(note, 2).decode("utf-8")
    # One paragraph style for each UTF-16 code unit, because run lengths count in UTF-16.
    styles = []
    for number, run in fields(note):
        if number != 5:
            continue
        style = field(run, 2)
        checklist = field(style, 5)
        styles += [(field(style, 1, None), field(style, 4, 0), field(checklist, 2, 0))] * field(run, 1, 0)
    pos = 0
    for para in text.split("\n"):
        kind, indent, checked = styles[pos] if pos < len(styles) else (None, 0, 0)
        yield para, kind, indent, checked
        pos += len(para.encode("utf-16-le")) // 2 + 1


def render(data):
    # Return (title, file contents) for a note.
    paras = list(paragraphs(data))
    title = sanitize(paras[0][0])
    lines = []
    # List numbers by indent level.
    numbers = {}
    for para, kind, indent, checked in paras[1:]:
        if kind not in (DOTTED, DASHED, NUMBERED, CHECKLIST):
            numbers = {}
            lines.append(sanitize(para))
            continue
        numbers = {i: n for i, n in numbers.items() if i < indent or (i == indent and kind == NUMBERED)}
        if kind == NUMBERED:
            numbers[indent] = numbers.get(indent, 0) + 1
            prefix = f"{numbers[indent]}. "
        elif kind == CHECKLIST:
            prefix = "[x] " if checked else "[ ] "
        else:
            prefix = LIST_PREFIX[kind]
        lines.append(("    " * indent + prefix + sanitize(para)).rstrip())
    body = "\n".join(lines).rstrip()
    return title, f"<TITLE>{title}</TITLE>\n{body}\n".encode("utf-8-sig")


def notes_is_running():
    return subprocess.run(["/usr/bin/pgrep", "-x", "Notes"], stdout=subprocess.DEVNULL).returncode == 0


def quit_notes():
    subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", QUIT_NOTES], stdout=subprocess.DEVNULL, check=True)
    for _ in range(100):
        if not notes_is_running():
            return
        time.sleep(0.1)
    raise RuntimeError("Notes.app did not quit")


def refresh_notes_db():
    # Only Notes.app gets the changes from iCloud, and it does a full sync when it starts.
    # Start it, wait for the sync, then quit it. If it was open, start it again and keep it open.
    was_running = notes_is_running()
    if was_running:
        quit_notes()
    # Read only the log lines from this start of Notes.app.
    log_show = ["/usr/bin/log", "show", "--debug", "--start", time.strftime("%Y-%m-%d %H:%M:%S")]
    log_show += ["--predicate", f'process == "Notes" AND eventMessage CONTAINS "{SYNC_DONE}"']
    t0 = time.monotonic()
    # -g: do not bring Notes.app to the front. -j: start it hidden.
    subprocess.run(["/usr/bin/open", "-g" if was_running else "-gj", "-a", "Notes"], check=True)
    try:
        while time.monotonic() - t0 < SYNC_TIMEOUT:
            time.sleep(0.5)
            if SYNC_DONE in subprocess.run(log_show, capture_output=True, text=True).stdout:
                log.info("Notes.app got the changes from iCloud in %.1fs", time.monotonic() - t0)
                return
        log.warning("no sync from Notes.app in %ds, the notes can be old", SYNC_TIMEOUT)
    finally:
        if not was_running:
            quit_notes()


def read_notes():
    # Return {matching key: (title, data)}. If two notes have the same key, keep the newest.
    con = sqlite3.connect(f"file:{NOTES_DB}?mode=ro", uri=True)
    rows = con.execute(
        """
        select n.ZTITLE1, d.ZDATA
        from ZICCLOUDSYNCINGOBJECT n
        join ZICNOTEDATA d on d.Z_PK = n.ZNOTEDATA
        left join ZICCLOUDSYNCINGOBJECT f on f.Z_PK = n.ZFOLDER
        where n.ZTITLE1 is not null and d.ZDATA is not null
          and coalesce(n.ZMARKEDFORDELETION, 0) = 0
          and coalesce(n.ZISPASSWORDPROTECTED, 0) = 0
          and coalesce(f.ZFOLDERTYPE, 0) != 1
        order by n.ZMODIFICATIONDATE1 asc
        """
    ).fetchall()
    con.close()
    return {key(title): (title, data) for title, data in rows}


def key(title):
    # Match titles without emoji and case, so "Gym Notes" finds "<emoji> Gym Notes".
    return sanitize(title).casefold()


def read_config(path):
    lines = (line.strip() for line in path.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def file_name(title):
    # Remove the characters that FAT32 does not allow in a file name.
    name = re.sub(r'[\\/:*?"<>|]', "", title).strip(" .")
    return f"{name or 'Untitled'}.txt"


def load_written(path):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def main():
    parser = argparse.ArgumentParser(description="Copy chosen Apple Notes to the iPod.")
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--ipod", type=Path, default=IPOD)
    # Use one file for each iPod, so that a sync does not remove notes of a different iPod.
    parser.add_argument("--written", type=Path, default=WRITTEN_FILE, help="list of the files that this script wrote")
    parser.add_argument("--dry-run", action="store_true", help="print the notes, do not write")
    parser.add_argument("--no-refresh", action="store_true", help="do not start Notes.app to get changes from iCloud")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    notes_dir = args.ipod / "Notes"
    if not args.dry_run and not (args.ipod / "iPod_Control").is_dir():
        log.error("no iPod at %s", args.ipod)
        return 1

    if not args.no_refresh:
        # If the refresh fails, use the notes that are in the database.
        try:
            refresh_notes_db()
        except Exception as e:
            log.warning("cannot refresh the Notes database, the notes can be old: %s", e)

    notes = read_notes()
    written = load_written(args.written)
    wanted = {}
    synced = failed = 0
    for wanted_title in read_config(args.config):
        k = key(wanted_title)
        if k not in notes:
            log.error("no note named %r", wanted_title)
            failed += 1
            # Keep the copy from an earlier run.
            if k in written:
                wanted[k] = written[k]
            continue
        try:
            title, data = render(notes[k][1])
        except Exception as e:
            log.error("cannot read note %r: %s", wanted_title, e)
            failed += 1
            if k in written:
                wanted[k] = written[k]
            continue
        name = file_name(title)
        wanted[k] = name
        synced += 1
        if len(data) > MAX_BYTES:
            log.warning("%s is %d bytes, the iPod can show only %d", name, len(data), MAX_BYTES)
        if args.dry_run:
            print(f"===== {name}")
            print(data.decode("utf-8-sig"))
            continue
        path = notes_dir / name
        if path.exists() and path.read_bytes() == data:
            log.info("%s unchanged", name)
            continue
        notes_dir.mkdir(exist_ok=True)
        path.write_bytes(data)
        log.info("wrote %s (%d bytes)", name, len(data))

    if args.dry_run:
        return 1 if failed else 0

    # Remove the files of notes that are no longer in the config.
    for k, name in written.items():
        if k not in wanted and name not in wanted.values():
            (notes_dir / name).unlink(missing_ok=True)
            log.info("removed %s", name)
    args.written.parent.mkdir(parents=True, exist_ok=True)
    args.written.write_text(json.dumps(wanted, indent=2, sort_keys=True))
    log.info("synced %d notes, %d failed", synced, failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
