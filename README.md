# ipod-autosync

Auto-syncs an iPod with iTunes when connected, then ejects it when done.
Before the sync, it runs a set of steps that prepare the iPod and the
iTunes library. Targets macOS Mojave (10.14) with iTunes 12.

## Workflow

1. launchd starts `ipod-autosync.sh` on each volume mount. The script
   exits unless `/Volumes/iPod` is mounted.
2. `ipod-autosync.applescript` finds the iPod in iTunes. If iTunes is not
   running, it opens it and waits up to 120s.
3. A 5s dialog lets you cancel.
4. The steps run in this order. If a step fails, the sync continues.

   | Step | What it does |
   | --- | --- |
   | [`notes`](steps/notes) | Copies chosen Apple Notes to the iPod Notes folder |
   | [`podcast-metadata`](steps/podcast-metadata) | Puts the show name in the Artist tag of podcast episodes |
   | [`podcast-artwork`](steps/podcast-artwork) | Embeds missing artwork in podcast episodes |

5. iTunes gets the `update` command. The script waits for the sync to
   finish on the iPod filesystem.
6. iTunes gets the `eject` command.

## Files

- `ipod-autosync.sh` - launchd entry point. Takes a lock so overlapping
  runs do not stack.
- `ipod-autosync.applescript` - the workflow. The path of the podcasts
  folder is at the top.
- `com.matteo.ipod-autosync.plist` - launchd agent, runs on every volume
  mount (`StartOnMount`) and at login.
- `steps/<name>/` - one folder for each step, with its script and README.
  You can run each script by hand.
- `requirements.txt` - Python packages for all the steps.

## Install

Needs python.org Python 3 at `/usr/local/bin/python3` (override with
`PYTHON=...`).

```sh
./install.sh
```

This makes the venv in `.venv` and loads the launchd agent. The agent
runs the scripts from this repo, so do not move the repo after install
(or run `./install.sh` again).

On the first iPod connect, approve the Automation permission prompt for
`osascript` controlling iTunes (System Preferences → Security & Privacy →
Privacy → Automation).

## Uninstall

```sh
./uninstall.sh
```

## Add a step

1. Put the script in `steps/<name>/`.
2. Add its packages to `requirements.txt` and run `./install.sh`.
3. Add a `runStep(repoDir, "<name>", "<script and arguments>")` line to
   `ipod-autosync.applescript`.

## Verify

```sh
tail -f ~/Library/Logs/ipod-autosync.log
```

Plug in the iPod. Expect `iPod mounted`, a `step <name>: done` line for
each step, and eventually `result: ejected <name> (synced after <n>s)`.

Each step writes its output to `~/Library/Logs/ipod-<name>.log`.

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
