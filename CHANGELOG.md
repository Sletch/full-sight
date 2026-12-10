# Changelog

Every Full Sight release gets a version number, `MAJOR.MINOR.PATCH` ([semantic versioning](https://semver.org)):

- PATCH for fixes;
- MINOR for new features;
- MAJOR for big changes.

The dashboard shows the running version next to the logo.

## 1.2.0 - not released yet

- **The eye in the tray.** While Full Sight runs, its eye sits in the tray by the clock.
  - Click it to open the dashboard. Right-click for **Open Full Sight**, **Keep running when the window closes** and
    **Stop Full Sight**.
  - Closing the dashboard now leaves Full Sight running in the tray, and the first time it says so. Untick **Keep
    running when the window closes** to have it stop with the window, as before.
  - With no window open, a new **high** alert shows as a Windows notification, at most one every two minutes.
  - The engine that starts when you sign in shows the eye too, so it never runs unseen.
- **A clean way out.** The power button and **Stop Full Sight** tell every open dashboard first: the window says
  **FULL SIGHT IS OFF** and closes itself, instead of sitting on ENGINE OFFLINE.
- **No more "double-click FullSight.bat".** Messages say how to get admin rights in words ("stop Full Sight, open it
  again and click Yes"), and the offline box points at the Start menu.
- **THEN AND NOW**, at the top of CHANGES: this PC when Full Sight first measured it, this PC now, and which way
  each measure went: typical System HP, Windows start-up time, start-up apps, services, free space, security and
  Old-PC Doctor checks, doors, alerts, typical CPU and memory. **SAVE REPORT** writes it, with what Full Sight
  changed, to one HTML file in `Documents\Full Sight\Reports`.
- **STREAM SETUP**, in BALANCE: dated backups of OBS Studio and Streamlabs Desktop, with the pictures, videos and
  sounds your scenes show, never your stream key. **PUT IT BACK** is a confirmed fix with UNDO. Optional automatic
  backups when the setup changes.
- **Games keep their frame rate.**
  - Windows gives a program started by a Below-normal program the same Below-normal priority. Foreground Boost slowed
    busy background programs, game launchers included, so a slowed launcher could start the game client, and the
    match, at Below normal. A League player lost frames that way while streaming.
  - Foreground Boost now never slows game launchers and clients, anti-cheat or streaming and voice apps (Riot Client,
    League, Vanguard, Steam, Epic, Battle.net, EA, Ubisoft, Streamlabs, XSplit, NVIDIA Broadcast and more).
  - Anything started by a program Boost slowed goes back to normal at once, child and grandchild, even after Boost
    is turned off.
  - Full Sight's own work (the engine, the packet radar, scans) runs one notch below normal priority, so it never wins
    the CPU from a game or a stream encoder. The program itself stays at normal, so what it opens isn't slowed.
- **Your real default browser.** Newer Windows 11 keeps the default browser in a new place and can leave an old
  choice in the old one, so Full Sight could open in Edge when Chrome was your default. It reads the new place first.
- **An admin engine opens the dashboard as you**, with the desktop's rights, so the tray's Open gets an app window.
- **Quarantine never takes a Python** install, at any depth: a per-user Python in
  `%LOCALAPPDATA%\Programs\Python` could slip past the old check.
- Tests: `test_tray.py` (the tray, and the real engine's goodbye and auto-stop), `test_streamkit.py`, and
  `test_gamefps.py` (on real processes: Windows passes Below normal on, and Boost repairs it), `test_report.py`.

## 1.1.0 - 2026-11-29

- **Copy-paste setup, for PCs that block installers they don't know** (Smart App Control), or if you'd rather not run
  one.
  - Paste one line into PowerShell. It needs no admin:
    `irm https://github.com/Sletch/full-sight/releases/latest/download/setup.ps1 | iex`
  - It installs Full Sight for you only, in `%LOCALAPPDATA%\Programs\Full Sight`, with a Start-menu shortcut and a
    Settings > Apps entry to uninstall it.
  - Paste it again to update. Your data stays.
- **Runs where Windows holds PowerShell in Constrained Language mode** (App Control, Smart App Control).
  - The launcher, the copy-paste setup and every fix's script stay within what that mode allows.
  - Where a message box isn't allowed, the message opens in Notepad.
  - A new test runs the fix header and the PC doctor's probe in that mode.
- **Priority both ways, with a way back.**
  - The KILL FEED shows UNDO on a priority change you made.
  - BOSS FIGHT, TOP HOGS and PROCS mark a changed priority SLOWED or RAISED, with a button back to where it was.
- **END SELECTED in PROCS.**
  - Tick several processes and end them all with one confirm.
  - SELECT SAFE TO END ticks ordinary apps only.
  - Windows' own processes, security software, VPNs and anything that runs a service are never picked. The engine
    skips them even if asked.
  - SLOW SELECTED lowers their priority instead.
  - New DISK column and sort.
- **Every part of the top bar is clickable.**
  - CPU, RAM, DISK, NETWORK, the counts, the health bar and the threat level each open the tab behind them.
  - The PC name opens This PC: hardware, Windows and network at a glance.
- **The packet radar, explained.**
  - It's Full Sight's packet counter, and it needs admin. It feeds the AVIARY, HQ's INCOMING card and the
    inspector.
  - Its status-bar item now says so and opens the AVIARY.
- **HQ:** the KILL FEED fills its column and makes room when alerts arrive, so the columns end level.
- **A calmer look:** flatter panels, no glows or scanlines. The name now reads "by Sletcher Systems".
- **Branded installer.**
  - It shows the Sletcher Systems keystone and a dark wizard.
  - Shortcuts get the Full Sight icon.
  - It has a terms page: TERMS.md, then the MIT License.
- **TERMS.md:** plain-language terms. They say what Full Sight does on your PC and the little that leaves it.
- **Build:** `build.ps1 -SignTool` signs every file once there's a code-signing certificate.

## 1.0.0 - 2026-11-29

First public release.

- **Windows installer, `FullSightSetup.exe`.**
  - It brings its own Python and psutil, and installs to Program Files.
  - It can start the engine in the background when you sign in, with no admin prompt each time.
  - The uninstaller removes the start-up task and Full Sight's firewall rules, and asks before deleting your
    data.
- **Version badge** next to the logo and on the loading screen, so you can tell which copy is running.
- **Priority you can read and change both ways.**
  - The process panel names the current priority: Low, Below normal, Normal, Above normal.
  - LOWER and RAISE buttons move it one step at a time.
  - Priority lasts until the program closes. Windows doesn't remember it.
- **Tidier layout:** cards side by side now line up on every tab.
- **Installed copies keep their data next to the program**, where only an admin can write, which protects the
  undo journal. Without admin, a copy falls back to a per-user folder.
- **Tabs:** HQ, PROCS, AVIARY, PORTS, SECURITY, SERVICES, CLEANUP, RECORDS, BALANCE, SAFE ROOM and CHANGES.
- **Safety:**
  - every fix is offered first and confirmed by you;
  - most fixes can be undone with one click, and the few that can't are marked ONE-WAY before you confirm;
  - VPN apps and antivirus are hands-off;
  - you can protect your own folders and apps with `data\keep.json`.
