-- Sync one iPod: open its iTunes library, run its steps in steps/, sync it, wait for sync completion, eject.
-- iTunes holds iPod_Control/iTunes/iTunesLock while it writes to the iPod.
-- The sync is done when the lock is gone and iTunesDB changed after the update call.
--
-- Arguments (ipod-autosync.sh gets them from ipods/<id>.conf):
--   mount point, iPod ID, library (.itl file or its folder, "" = keep the open one),
--   steps (names separated by spaces), podcasts folder ("" = default), notes.conf ("" = default)

global itunesDir

-- Return {persistent ID, name} of the iPod source in iTunes whose free space is
-- nearest to volFree (bytes), or {} if iTunes does not show an iPod (or is still
-- loading and does not reply). The free space tells iPods with the same name apart.
on findIpod(volFree)
	set found to {}
	set bestDiff to -1
	try
		with timeout of 5 seconds
			tell application "iTunes"
				repeat with s in sources
					try
						if (kind of s) is iPod then
							set diff to (free space of s) - volFree
							if diff < 0 then set diff to -diff
							if bestDiff < 0 or diff < bestDiff then
								set bestDiff to diff
								set found to {persistent ID of s, (name of s) as string}
							end if
						end if
					end try
				end repeat
			end tell
		end timeout
	end try
	return found
end findIpod

-- Return "gone", "locked", "synced" (iTunesDB mtime later than t0) or "idle".
-- Use the filesystem, because iTunes does not reply to Apple events during a sync.
on ipodState(dir, t0)
	return do shell script "d=" & quoted form of dir & "
[ -d \"$d\" ] || { echo gone; exit 0; }
[ -e \"$d/iTunesLock\" ] && { echo locked; exit 0; }
m=$(stat -f %m \"$d/iTunesDB\" 2>/dev/null || echo 0)
[ \"$m\" -gt " & t0 & " ] && echo synced || echo idle"
end ipodState

-- Append a timestamped line to the agent log, with the iTunesDB mtime.
on logLine(msg)
	do shell script "db=$(stat -f %Sm -t %T " & quoted form of (itunesDir & "/iTunesDB") & " 2>/dev/null || echo none)
echo \"[$(date '+%Y-%m-%d %H:%M:%S')]   \"" & quoted form of msg & "\" (iTunesDB $db)\" >> \"$HOME/Library/Logs/ipod-autosync.log\""
end logLine

-- Run one step of the workflow: a Python script in steps/<stepName>.
-- The output goes to ipod-<stepName>.log. If the step fails, sync anyway.
on runStep(repoDir, stepName, args)
	logLine("step " & stepName & ": start")
	try
		do shell script "cd " & quoted form of (repoDir & "/steps/" & stepName) & " && ../../.venv/bin/python " & args & " >> \"$HOME/Library/Logs/ipod-" & stepName & ".log\" 2>&1"
		logLine("step " & stepName & ": done")
	on error errMsg
		logLine("step " & stepName & ": failed: " & errMsg)
	end try
end runStep

-- Return the path of the library that iTunes opens (or has open), from its prefs.
on currentLibrary(repoDir)
	return do shell script "osascript -l JavaScript " & quoted form of (repoDir & "/itunes-library.js")
end currentLibrary

-- Quit iTunes and set libPath as its library. The caller starts iTunes again.
on switchLibrary(repoDir, libPath)
	if application "iTunes" is running then
		tell application "iTunes" to quit
		repeat 60 times
			if application "iTunes" is not running then exit repeat
			delay 1
		end repeat
		if application "iTunes" is running then error "iTunes did not quit"
	end if
	do shell script "osascript -l JavaScript " & quoted form of (repoDir & "/itunes-library.js") & " " & quoted form of libPath
end switchLibrary

-- Split text at spaces. Empty items are removed.
on splitWords(txt)
	set oldDelims to AppleScript's text item delimiters
	set AppleScript's text item delimiters to " "
	set parts to text items of txt
	set AppleScript's text item delimiters to oldDelims
	set out to {}
	repeat with p in parts
		if (p as string) is not "" then set end of out to (p as string)
	end repeat
	return out
end splitWords

on run argv
	set {mountDir, ipodId, libPath, stepNames, podcastsDir, notesConf} to argv
	set itunesDir to mountDir & "/iPod_Control/iTunes"
	-- This script is in the root of the repo, next to steps/ and .venv/.
	set repoDir to do shell script "dirname " & quoted form of POSIX path of (path to me)
	set volName to do shell script "basename " & quoted form of mountDir

	-- The config can give the library folder. iTunes needs the .itl file in it.
	if libPath ends with "/" then set libPath to text 1 thru -2 of libPath
	if libPath is not "" and libPath does not end with ".itl" then set libPath to libPath & "/iTunes Library.itl"
	set mustSwitch to false
	if libPath is not "" then
		if (do shell script "test -f " & quoted form of libPath & " && echo yes || echo no") is "no" then return "no library at " & libPath
		set mustSwitch to (currentLibrary(repoDir) is not libPath)
	end if

	-- Read the free space before the steps change it. findIpod uses it.
	set volFree to (do shell script "df -k " & quoted form of mountDir & " | awk 'NR==2 {print $4}'") * 1024

	-- Give the user 5s to cancel. If nobody clicks, the dialog gives up and we continue.
	set msg to "Syncing and ejecting " & volName & " (" & ipodId & ") in 5 seconds."
	if mustSwitch then set msg to msg & return & return & "iTunes will quit and open " & libPath & "."
	try
		activate
		display dialog msg with title "iPod Autosync" buttons {"Cancel", "Sync Now"} default button "Sync Now" cancel button "Cancel" giving up after 5
	on error number -128
		logLine("cancelled by user")
		return "cancelled by user"
	end try

	if mustSwitch then
		logLine("switching iTunes library to " & libPath)
		try
			switchLibrary(repoDir, libPath)
		on error errMsg
			return "library-switch-failed: " & errMsg
		end try
	end if

	-- launchd starts us on mount, a few seconds before iTunes shows the iPod.
	-- If iTunes is not open, start it and allow more time for it to load.
	set findLimit to 30
	if application "iTunes" is not running then
		logLine("starting iTunes")
		do shell script "open -a iTunes"
		set findLimit to 120
	end if

	set found to {}
	repeat findLimit times
		set found to findIpod(volFree)
		if found is not {} then exit repeat
		delay 1
	end repeat
	if found is {} then return "no-ipod in iTunes"
	set {srcId, srcName} to found
	logLine("found " & srcName & " (" & srcId & ") in iTunes")

	-- iTunes also takes the lock and writes iTunesDB right after connect.
	-- Wait for that to finish, so that it is not mistaken for the end of the sync.
	set connectWait to 0
	repeat 60 times
		set curState to ipodState(itunesDir, 0)
		if curState is "gone" then return "source-gone"
		if curState is not "locked" then exit repeat
		delay 1
		set connectWait to connectWait + 1
	end repeat
	logLine("connect lock wait done after " & connectWait & "s, state " & curState)

	-- Run the steps before the update, so that iTunes syncs their changes.
	set dirArg to ""
	if podcastsDir is not "" then set dirArg to " --dir " & quoted form of podcastsDir
	repeat with stepRef in splitWords(stepNames)
		set stepName to stepRef as string
		if stepName is "notes" then
			-- Copy the Apple Notes listed in notes.conf to the iPod Notes folder.
			-- Keep a list of written files for each iPod.
			set notesArgs to " --ipod " & quoted form of mountDir & " --written " & quoted form of (POSIX path of (path to home folder) & "Library/Caches/ipod-notes/written-" & ipodId & ".json")
			if notesConf is not "" then
				if notesConf does not start with "/" then set notesConf to repoDir & "/" & notesConf
				set notesArgs to notesArgs & " --config " & quoted form of notesConf
			end if
			runStep(repoDir, "notes", "sync_notes.py" & notesArgs)
		else if stepName is "podcast-metadata" then
			-- Put the show name in Artist and the host in Composer, so that the iPod
			-- lists episodes by show. The step tells iTunes to read the new tags.
			runStep(repoDir, "podcast-metadata", "fix_metadata.py" & dirArg)
		else if stepName is "podcast-artwork" then
			-- Embed missing podcast artwork, so that new episodes sync with artwork.
			-- The step tells iTunes to read the new artwork.
			runStep(repoDir, "podcast-artwork", "fix_artwork.py" & dirArg)
		else
			logLine("step " & stepName & ": unknown, skipped")
		end if
	end repeat

	-- Use the iTunesDB mtime from before the update, not the clock. A short sync
	-- can write iTunesDB in the same second as the update call.
	set t0 to do shell script "stat -f %m " & quoted form of (itunesDir & "/iTunesDB") & " 2>/dev/null || echo 0"
	logLine("sending update")
	tell application "iTunes" to update (first source whose persistent ID is srcId)
	logLine("update returned")

	-- If the lock stays released without a new iTunesDB for this long,
	-- the sync had nothing to write (or did not start).
	set idleLimit to 30
	set maxWaitMinutes to 60
	set idleCount to 0
	set waited to 0
	set lastState to ""

	repeat
		delay 1
		set waited to waited + 1
		set curState to ipodState(itunesDir, t0)
		if curState is not lastState then
			logLine("state " & curState & " after " & waited & "s")
			set lastState to curState
		end if
		if curState is "gone" then return "source-gone"
		if curState is "synced" then exit repeat
		if curState is "locked" then
			set idleCount to 0
		else
			set idleCount to idleCount + 1
			if idleCount ≥ idleLimit then exit repeat
		end if
		if waited > (maxWaitMinutes * 60) then exit repeat
	end repeat

	try
		tell application "iTunes" to eject (first source whose persistent ID is srcId)
		return "ejected " & srcName & " (" & curState & " after " & waited & "s)"
	on error errMsg
		return "eject-failed: " & errMsg
	end try
end run
