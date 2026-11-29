# Changelog

Every Full Sight release gets a version number, `MAJOR.MINOR.PATCH` ([semantic versioning](https://semver.org)):

- PATCH for fixes;
- MINOR for new features;
- MAJOR for big changes.

The dashboard shows the running version next to the logo.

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
