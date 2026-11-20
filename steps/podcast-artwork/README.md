# podcast-artwork

Makes sure every podcast episode in the iTunes library has embedded
artwork, so the artwork shows on the iPod after a sync.

An iPod only shows artwork that is embedded in the episode file. Many
feeds publish MP3s with no artwork, or with corrupt artwork (image bytes
saved as UTF-8 text).

## What it does

For each `.mp3` under the podcasts folder (default
`~/Music/iTunes/iTunes Media/Podcasts`, override with `--dir`):

- Valid embedded JPEG/PNG: leave it alone.
- Corrupt embedded image: decode it back to the real image.
- No usable image: look up the show (album tag) in the iTunes Search
  API and embed its 600x600 artwork. Artwork is cached for 7 days in
  `~/Library/Caches/ipod-podcast-artwork`.

Then it tells iTunes to `refresh` the changed shows so iTunes reads the
new artwork before the next sync. If iTunes is not running or does not
respond, it keeps those shows in `pending-refresh.json` in the cache dir
and tries again next run.

The workflow calls it with `--dir /Volumes/Storage/Music/iTunes/Podcasts`.

## Files

- `fix_artwork.py` - the fixer. `--dry-run` shows what it would change.

## Run by hand

```sh
../../.venv/bin/python fix_artwork.py --dry-run
../../.venv/bin/python fix_artwork.py
../../.venv/bin/python fix_artwork.py --dir /Volumes/Storage/Music/iTunes/Podcasts
```

## Logs

```sh
tail -f ~/Library/Logs/ipod-podcast-artwork.log
```
