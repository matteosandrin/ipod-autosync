# ipod-autosync

Auto-syncs an iPod with iTunes when connected, then ejects it when done.
Targets macOS Mojave (10.14) with iTunes 12.

## Files

- `ipod-autosync.applescript` — finds an iPod source in iTunes, shows a
  5s dialog that lets you cancel, copies Apple Notes with `ipod-notes`,
  runs the `ipod-podcast-metadata` and `ipod-podcast-artwork` fixers,
  triggers `update`, waits for the sync to finish on the iPod filesystem,
  then `eject`. If a helper fails, the sync continues.
- `ipod-autosync.sh` — launchd entry point. Exits unless the volume
  `/Volumes/iPod` is mounted. Takes a lock so overlapping runs do not
  stack.
- `com.matteo.ipod-autosync.plist` — launchd agent, runs on every volume
  mount (`StartOnMount`) and at login.

## Install

```sh
./install.sh
```

On the first iPod connect, approve the Automation permission prompt for
`osascript` controlling iTunes (System Preferences → Security & Privacy →
Privacy → Automation).

## Uninstall

```sh
./uninstall.sh
```

## Verify

```sh
tail -f ~/Library/Logs/ipod-autosync.log
```

Plug in the iPod. Expect `iPod mounted` and eventually
`result: ejected <name> (synced after <n>s)`.

If iTunes is not running when the iPod mounts, the script opens it and
waits up to 120s for the iPod to show in iTunes.

## Tuning

- iTunes holds `iPod_Control/iTunes/iTunesLock` while it writes to the
  iPod, and rewrites `iTunesDB` at the end of a sync. The sync is done
  when the lock is gone and the `iTunesDB` mtime is later than it was
  just before the `update` call. The script does not compare with the
  clock, because a short sync can finish in the same second.
  The script polls these files every second, because iTunes does not
  reply to Apple events during a sync.
- If the lock stays released for `idleLimit` seconds (30) without a new
  `iTunesDB`, the sync is treated as a no-op and the iPod is ejected.
