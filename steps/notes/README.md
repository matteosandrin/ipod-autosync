# notes

Copies chosen Apple Notes to the Notes folder of the iPod
(Extras > Notes).

## What it does

First, it gets the changes from iCloud. On Mojave, only Notes.app can do
this, and it does a full sync each time it starts. The script:

- Starts Notes.app hidden and in the background.
- Waits until Notes.app writes `Processed everything for full sync` to
  the system log (usually 3 seconds, 60 seconds maximum).
- Quits Notes.app. If Notes.app was open, the script restarts it instead
  and keeps it open.

If this step fails, the script logs a warning and uses the notes that are
in the database. `--no-refresh` skips this step.

Then, for each title in `notes.conf`:

- Finds the note in the Notes database
  (`~/Library/Group Containers/group.com.apple.notes/NoteStore.sqlite`).
  It reads the database directly, so Automation access is not necessary.
- Writes `/Volumes/iPod/Notes/<title>.txt` (`--ipod` changes the mount point) as UTF-8 with a BOM. The first
  line is `<TITLE>title</TITLE>`, which the iPod shows as the note name.
- Writes list items as `- `, `* `, `1. `, `[ ] ` or `[x] `, with 4 spaces
  for each indent level.
- Replaces characters that the iPod cannot show with ASCII (for example
  curly quotes, dashes, `x` for the multiply sign, `...`). It removes
  emoji, attachments and other characters with no ASCII equivalent. It
  keeps accented letters, Greek and Cyrillic.
- Writes a file only if its contents changed.
- Removes the file of a note that you remove from `notes.conf`. The list
  of files it wrote is in `~/Library/Caches/ipod-notes/written.json`, or in
  the file that `--written` gives. The workflow uses one file for each iPod.

Titles match without emoji or case, so `Gym Notes` finds
`<emoji> Gym Notes`. If two notes have the same title, it uses the newest.
Locked notes and notes in Recently Deleted are ignored.

The iPod note reader can show only the first 4 KB of a note. The script
logs a warning for a longer note.

## Files

- `sync_notes.py` - the script. No dependencies. `--dry-run` prints the
  notes and does not write. `--no-refresh` does not start Notes.app.
- `notes.conf` - note titles, one for each line. `#` starts a comment.
  Git ignores this file.

## Run by hand

```sh
../../.venv/bin/python sync_notes.py --dry-run
../../.venv/bin/python sync_notes.py
```

## Logs

```sh
tail -f ~/Library/Logs/ipod-notes.log
```
