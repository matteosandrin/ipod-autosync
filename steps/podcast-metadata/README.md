# podcast-metadata

Fixes the tags of every podcast episode in the iTunes library, so the
iPod lists each episode under the show name.

Feeds put the host (or the network) in the Artist tag. The iPod groups
by Artist, so one show shows up under many names.

## What it does

For each `.mp3` under the podcasts folder (default
`~/Music/iTunes/iTunes Media/Podcasts`, override with `--dir`):

- Artist already equals Album (the show name): leave it alone.
- No Album tag: leave it alone and log a warning.
- Else: move the Artist value to Composer, and write the Album value
  to Artist. If Artist is empty, keep the Composer that is there.

For example, an episode of "99% Invisible" with Artist "Roman Mars"
gets Artist "99% Invisible" and Composer "Roman Mars".

Then it tells iTunes to `refresh` the changed shows so iTunes reads the
new tags before the next sync. If iTunes is not running or does not
respond, it keeps those shows in
`~/Library/Caches/ipod-podcast-metadata/pending-refresh.json` and tries
again next run.

The workflow calls it with `--dir /Volumes/Storage/Music/iTunes/Podcasts`.

## Files

- `fix_metadata.py` - the fixer. `--dry-run` shows what it would change.

## Run by hand

```sh
../../.venv/bin/python fix_metadata.py --dry-run
../../.venv/bin/python fix_metadata.py
../../.venv/bin/python fix_metadata.py --dir /Volumes/Storage/Music/iTunes/Podcasts
```

## Logs

```sh
tail -f ~/Library/Logs/ipod-podcast-metadata.log
```
