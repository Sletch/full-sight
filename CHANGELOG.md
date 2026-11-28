# Changelog

Every Full Sight release gets a version number, `MAJOR.MINOR.PATCH` ([semantic versioning](https://semver.org)):

- PATCH for fixes;
- MINOR for new features;
- MAJOR for big changes.

The dashboard shows the running version next to the logo.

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
