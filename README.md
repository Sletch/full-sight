<p align="center">
  <img src="docs/img/banner.png" alt="Full Sight: real-time security and network dashboard for one Windows PC, by Sletcher Systems" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Sletch/full-sight/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/Sletch/full-sight?label=release&color=7FE3D8"></a>
  <img alt="Windows 10 and 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6">
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-9AA3AE"></a>
  <img alt="No telemetry" src="https://img.shields.io/badge/telemetry-none-2EA043">
</p>

Full Sight is a **security + network operations centre for one Windows PC**: Task Manager on super-buff mode,
with a game-HUD dashboard.

- **See everything, in plain English.** Every process and what it *means*, every open door and connection, live
  traffic, pings, start-up items, services and a threat level, all in one window.
- **Fix what it finds.** It changes nothing until you confirm. Every fix is backed up and logged, most can be undone
  with one click, and the few that can't are marked ONE-WAY before you confirm.
- **Light, local and free.** It's built for old hardware. There's no database, no account and no telemetry. The
  engine listens on `127.0.0.1` only, and nothing about you leaves your PC.

![HQ: the threat level, the program hitting the CPU hardest, alerts, the kill feed, CPU, RAM, incoming connections and ping](docs/img/hq.png)

> **Windows 10 / 11 only, for now.** Full Sight talks to Windows directly (services, firewall, registry, event log),
> so it doesn't run on macOS or Linux. Linux support is on the roadmap.
>
> **Built in public.** It runs every day on the PC it was built on, and is being tested on more. Issues and ideas
> are welcome.

## Install

There are two ways in. Both bring their own Python, so there's nothing else to install.

### The copy-paste way (any PC, no admin)

This one also works where Windows blocks installers it doesn't know (Smart App Control).

1. Press **Start**, type **PowerShell** and press **Enter**. A normal window is fine: you don't need *Run as
   administrator*.
2. Copy this line, paste it into the PowerShell window (right-click pastes) and press **Enter**:

   ```powershell
   irm https://github.com/Sletch/full-sight/releases/latest/download/setup.ps1 | iex
   ```

3. When it says **Done**, Full Sight opens. Windows asks whether Python may make changes:
   - **Yes** gives full sight (admin);
   - **No** starts it in LIMITED mode.

After that, open **Full Sight** from the Start menu.

- **To update,** paste the same line again. Your data stays.
- **To uninstall,** go to Settings > Apps > Full Sight > Uninstall.

<details>
<summary><b>What that line does</b></summary>

- `irm` downloads [`setup.ps1`](installer/setup.ps1) from the latest release, and `iex` runs it.
- It downloads `FullSight.zip` from the same release (Full Sight and its own Python, about 11 MB) with Windows' own
  `curl`. Windows' own `tar` unpacks it into `%LOCALAPPDATA%\Programs\Full Sight`.
- [`setup.py`](installer/setup.py), run by that Python, adds a Start-menu shortcut and a Settings > Apps entry, then
  opens Full Sight.
- It needs no admin, and nothing is set to start with Windows.
- Each [release](https://github.com/Sletch/full-sight/releases) lists the SHA-256 of every file.

</details>

### The installer

Download **[FullSightSetup.exe](https://github.com/Sletch/full-sight/releases/latest/download/FullSightSetup.exe)**
(Windows 10/11, 64-bit) and run it. It installs Full Sight in Program Files for everyone on the PC.

- **Start when I sign in** (ticked by default) starts the engine in the background when you sign in. It runs with
  admin rights, with no prompt each time.
  - The **Full Sight** Start-menu shortcut then just opens the dashboard.
  - Its eye sits in the tray by the clock while it runs. Closing the dashboard leaves it running there, and **⏻**
    (or **Stop Full Sight** on the eye's right-click menu) stops it until your next sign-in.
- **To uninstall,** go to Windows Settings > Apps.
  - It removes the start-up task and Full Sight's firewall rules.
  - It asks before deleting your data (undo journal, backups, settings).
  - **Undo any fixes you want back, in the CHANGES tab, before you uninstall.**

**If Windows warns you about the installer:** Full Sight isn't code-signed yet. Signing needs a paid certificate,
and it's on the roadmap.

- **"Windows protected your PC"** (SmartScreen): click **More info**, then **Run anyway**.
- **"Smart App Control blocked an app that may be unsafe"**: Smart App Control blocks unsigned installers and has
  no per-app override. Use the copy-paste way instead.

### From source

Install **Python 3.10+** and run `pip install -r requirements.txt`. Then double-click `FullSight.bat`.

**Versions:** the dashboard shows its version next to the logo, and [CHANGELOG.md](CHANGELOG.md) says what changed
in each one.

## A quick tour

*These screenshots come from a real PC running in LIMITED mode. Its name, addresses and hardware are anonymised.*

### PROCS: every process, in plain English

![PROCS: every process with its type, CPU, RAM, disk and a safety rating, and six ordinary apps ticked by SELECT SAFE TO END](docs/img/procs.png)

- **Every process gets a plain-English name,** a publisher and path check, and its CPU, RAM, disk and network use.
- **Helper copies are told apart by role.** That covers Chrome tabs, WebView2, `dllhost`, `conhost` and the rest.
  Every `svchost.exe` is labelled with the services it hosts and checked for impostors.
- **SLOW** lowers a process's priority, and **NORMAL** puts it back.
- **END SELECTED** ends everything you tick, after one confirm.
- **SELECT SAFE TO END** ticks the ordinary background apps for you.
  - Windows' own processes, security software, VPNs and anything that runs a service are never picked.
  - The engine skips them even if they were ticked.

### AVIARY: your network as a city

![AVIARY: this PC as a tower with a floor per program, the places it talks to as buildings, and the conversations underneath](docs/img/aviary.png)

- This PC is a tower, with a floor per program and a window per port.
- Each place it talks to is a building, and packets fly between them as pigeons.
- Click any pigeon, window, floor or building to inspect its traffic live (packet headers only).

### PORTS: every door into this PC

![PORTS: every program with an open door, Fortress, who is knocking, and the whitelist](docs/img/ports.png)

- Every door into this PC is listed under the program that opened it.
- **Fortress** shuts every door that isn't on your whitelist in one click, using Windows Firewall rules you can
  remove again.

### SECURITY: the checks that matter

![SECURITY posture: the hosts file, DNS servers, firewall, antivirus, Remote Desktop, SMBv1, UAC and the other checks](docs/img/security.png)

- **POSTURE** runs the checks that matter: firewall, antivirus, Remote Desktop, SMBv1, UAC, sign-in hijacks,
  accounts and more.
- Alerts, start-up items, scheduled tasks, services, SSH keys and accounts each get a tab of their own.

### SERVICES: switch off what you don't use

![SERVICES: questions about how you use this PC, then the Service Advisor's suggestions and the services already off](docs/img/services.png)

- **The Service Advisor asks how you use this PC,** for example "Do you print?" or "Do you use Bluetooth?".
- **It then suggests which Windows services you can switch off.** It does it gently: stopped and set to Manual,
  never forced.

## The tabs

| Tab | What it does |
|---|---|
| **HQ** | The overview: the threat level, BOSS FIGHT (the program hitting your CPU hardest), top hogs, alerts, the kill feed, CPU, RAM, incoming connections and ping. The **ONE BUTTON tune-up** lives here (see below). |
| **PROCS** | Every process, what it is and whether it's safe to end. END SELECTED ends several at once. |
| **AVIARY** | Your network as a city, live. |
| **PORTS** | Every door into this PC, and **Fortress** to shut the ones you don't need. |
| **SECURITY** | Alerts, security posture, start-up items, scheduled tasks, services, SSH keys and accounts. |
| **SERVICES** | The Service Advisor. |
| **CLEANUP** | Caches, leftover folders, unused apps and broken start-up entries. Tick what you want gone. Everything goes to a same-drive quarantine first, so you can put it back. |
| **RECORDS** | 24 hours of CPU, boots and crashes, what starts with Windows, what came back after you ended it, and who caused each spike. |
| **BALANCE** | Foreground Boost (the app you're using gets the CPU first), the pressure map, the Old-PC Doctor's one-click fixes for slow PCs, and **STREAM SETUP**: dated backups of OBS Studio and Streamlabs (see below). |
| **SAFE ROOM** | Opens a sketchy website in Windows Sandbox, a throwaway Windows that is wiped when you close it. It needs Windows 10/11 Pro. |
| **CHANGES** | **THEN AND NOW** (this PC when Full Sight first measured it, this PC now, and a report to save), then every change Full Sight has made, with one-click undo. |

**The top bar is all shortcuts.** Click any part of it to open the tab behind it:

- **CPU, RAM and DISK** open PROCS, sorted by that.
- **NETWORK and CONNS** open the AVIARY.
- **DOORS** opens PORTS, **SYSTEM HP** opens BALANCE and **THREAT** opens SECURITY.
- **The PC name** opens *This PC*: its hardware, Windows and network at a glance.

### ONE BUTTON tune-up

For when you just want your PC faster. It scans, then shows one checklist:
- safe caches;
- broken entries;
- Old-PC Doctor fixes;
- services you said you don't need;
- Foreground Boost.

Untick anything you want to keep, press go, and watch each step tick off. Every step lands in CHANGES, so you can
undo it. It skips the shader cache on purpose, because games stutter while that rebuilds.

## Questions

### What's the packet radar?

The packet radar is Full Sight's packet counter, and it needs admin.

- It reads the headers of the packets going in and out (who, which port, how big), never their contents.
- It has no screen of its own. It feeds the AVIARY's real traffic (UDP included), HQ's INCOMING card (who is
  knocking) and the inspector.
- In LIMITED mode it's off, and those show connections only.
- The status bar says whether it's on. Click it to open the AVIARY.

### Should I end the processes I don't need?

A normal Windows PC runs 150 to 250 processes, and most of them are small. Ending them frees a little memory, but
only for a while. Windows restarts its own processes, and apps' updaters and helpers come back at the next start.

These are what last:

- **SERVICES:** answer the questions and switch off the services you don't use. They stay off.
- **Start-up items** (SECURITY > STARTUP, and RECORDS): stop apps starting with Windows.
- **CLEANUP:** remove the apps you don't use at all.

END SELECTED is for right now, for example when a game needs the memory or something misbehaves.

### My game's frame rate dropped with Full Sight running. Is it Full Sight?

It can have been, through **Foreground Boost**, before 1.2.0. Windows gives a program started by a Below-normal
program the same Below-normal priority. Boost slowed busy background programs, game launchers included, so a launcher
slowed while it patched could start the game client, and the client the match, at Below normal. Against a stream
encoder at normal priority, the game then lost.

1.2.0 never slows a game launcher, game client, anti-cheat or streaming app, puts anything a slowed program starts back
to normal straight away, and runs Full Sight's own work one notch below normal. To check a PC:

1. **Task Manager > Details**, during a match: right-click the game (for League, `League of Legends.exe`) > **Set
   priority**. If it says **Below normal**, that was it.
2. In **BALANCE**, turn **Foreground Boost** off, then close and reopen the game's launcher. A launcher slowed before
   1.2.0 keeps handing Below normal on until it restarts.
3. Still slow? Stop Full Sight with **⏻** (closing the window isn't enough: it keeps running in the tray) and play a
   match. Same frame rate means it isn't Full Sight.
4. **CHANGES** lists everything Full Sight ever changed, with **UNDO**.
5. Streaming at the same time? A CPU encoder (x264) is the usual reason a game loses frames. A GPU encoder (NVENC,
   AMF or Quick Sync, in Streamlabs or OBS under Settings > Output) costs the game far less.

### Has Full Sight actually made my PC better?

CHANGES > **THEN AND NOW** says, with numbers. A few minutes after Full Sight first runs, once its first sweep is done,
it measures the PC once, and that measurement is **THEN** for good. **NOW** is measured when you look.

| Measure | Better is |
|---|---|
| Typical System HP (the top bar's number, from the last 24 hours' average CPU and memory, not one moment) | higher |
| Windows start-up time (Windows' own measurement of the last boot; needs admin) | lower |
| Apps that start with Windows, and services running | fewer |
| Free space on the Windows drive | more |
| Security checks passed, and Old-PC Doctor checks passed | more |
| Doors open to your network, and open alerts | fewer |
| Typical CPU load and memory in use | lower |

A row compares only when both ends were measured; otherwise it says "not measured". Something that got worse says so.

**SAVE REPORT** writes it all, with the PC's name, Windows, processor and memory and the changes Full Sight made, to
one HTML file in `Documents\Full Sight\Reports`. Open it in any browser to read, print or send. It has no scripts and
loads nothing from anywhere, and it stays on your PC until you send it. **NEW STARTING POINT** makes THEN today, after
a Windows reinstall, say.

A PC that ran Full Sight before 1.2.0 gets its THEN the first time 1.2.0 runs; the report says so, and gives the date
of Full Sight's first change beside it.

### Can Full Sight back up my OBS or Streamlabs setup?

Yes: BALANCE > **STREAM SETUP**, for OBS Studio and Streamlabs Desktop. It came from a streamer who reset both by
accident and lost every overlay.

- **BACK UP NOW** saves a dated `.zip` in `Documents\Full Sight\Stream backups`, outside the apps' own folders, so
  resetting or uninstalling them doesn't take the backups too. Tick **Back up by itself when the setup changes** and
  Full Sight checks every 10 minutes and keeps the last 10 of each.
- **In a backup:** every scene collection, OBS's profiles and settings, and the pictures, videos and sounds your scenes
  show (up to 200 MB a file, 2 GB in all; anything left out is listed).
- **Never in a backup:** your stream key, or any token or password in OBS's settings. After putting a backup back,
  paste your key again from your Twitch, YouTube or Kick dashboard. Alert and widget links do stay in, because the
  overlays need them, so keep the zips to yourself.
- **PUT IT BACK** works like every fix: it's confirmed first, it needs OBS and Streamlabs closed, and Full Sight backs
  up what's there now before it changes anything, so **UNDO** in CHANGES puts that back. Pictures and videos only go
  back where they're missing, never over a file that's there.
- **Signed in to Streamlabs?** Streamlabs also keeps your scene collections on its own servers, and signing in on a
  fresh install brings them back. The pictures and videos on your PC aren't there: these backups have them.
- Each zip has a READ ME saying how to put it back by hand, without Full Sight.

### Can I undo a priority change?

Yes:

- SLOW and RAISE are marked SLOWED or RAISED wherever that program shows. A button puts its priority back where it
  was.
- The kill feed shows **UNDO** next to a priority change you made, while it's still in effect.
- Windows forgets priority when the program closes anyway.

## Start / stop

| | |
|---|---|
| **Start** | Open **Full Sight** from the Start menu (from source: double-click **`FullSight.bat`**). Windows asks *"Do you want to allow this app to make changes?"*: **Yes** = full sight (admin: packet radar, every process's details, fixes). **No** = LIMITED mode, which still works with fewer details. |
| **Use** | The dashboard opens as its own app window in your default browser. The engine has no window of its own: while it runs, **its eye sits in the tray** by the clock. |
| **Close** | Close the dashboard window and Full Sight keeps watching from the tray. Click the eye to open the dashboard again. The first time, Full Sight tells you it's still there. |
| **Stop** | The **⏻** button, or **Stop Full Sight** on the eye's right-click menu. Every dashboard window closes with it and the eye leaves the tray. |
| **Re-open** | Click the eye, or open Full Sight from the Start menu again. If the engine is still running, it just opens the window. |

Rather it stopped when you close the window? Untick **Keep running when the window closes** on the eye's menu. Then
it stops by itself about a minute after the last window closes, as it did before 1.2.0. (The engine that **Start when
I sign in** starts always keeps running until you stop it.)

While no dashboard is open, a new **high** alert pops up as a Windows notification from the eye, at most one every two
minutes. Alerts that were already there when Full Sight started don't.

Chrome, Edge, Brave or Vivaldi (as your *default* browser) opens Full Sight as an app window with no tabs and no
address bar. Any other browser gets a normal tab. Full Sight never opens a browser you don't use.

## Safety design

- **Local only.** The engine binds `127.0.0.1`. It checks the `Host` and `Origin` headers (no DNS rebinding), and
  every action needs a per-run token.
- **The browser is never run elevated.** Only the engine gets admin.
- **Offered fixes only.** The engine applies a fix only if it offered that exact fix itself (same action, same
  target). Another program on your PC can't use the admin engine to change something Full Sight never found.
- **You confirm every fix.** Each one is shown first and backed up first (registry export, task XML or the old
  values). It's then journaled in `data/changes.json` with the exact steps to reverse it. Most fixes can be undone
  with one click, and the few that can't are marked ONE-WAY before you confirm.
- **Ending in bulk never takes what keeps Windows running.** END SELECTED skips Windows' own processes, security
  software, VPNs and anything that runs a service, even if they were ticked. The engine checks each one.
- **VPN apps are hands-off.** WireGuard, ZeroTier, OpenVPN, NordVPN, Proton VPN, Mullvad and the other common VPN
  apps are never stopped, blocked, quarantined or uninstalled.
  - That way you can't lock yourself out of your own remote access.
  - Firewall rules leave the mesh-VPN address range (`100.64.0.0/10`) alone.
  - A program only gets this treatment if it runs from where VPNs install, so borrowing a VPN's file name doesn't
    work.
- **Antivirus is never removed.** Antivirus folders are never quarantined or called leftovers. Use the vendor's own
  removal tool, because antivirus leaves drivers behind that a plain delete can't remove safely.
- **Full Sight watches itself.**
  - It measures its own CPU use. If that stays over its limit for a while, it steps down from TURBO to NORMAL to
    ECO.
  - If the dashboard gets busy drawing, it slows its animations to half speed (CALM).
  - The FOOTPRINT card in BALANCE shows what Full Sight costs.
- **Packet headers only.** The packet radar never stores, parses or sends payloads.
- **It works where Windows locks PowerShell down.** On PCs with App Control or Smart App Control, PowerShell can be
  held in Constrained Language mode. The launcher, the copy-paste setup and every fix's script stay within what
  that mode allows, and a test checks it.

### Your own keep list

CLEANUP never offers to remove VPN apps, antivirus, Python, Git, the NVIDIA driver, the VC++ runtimes or Full Sight
itself. To protect more, create `data/keep.json`:

```json
{
  "folders": ["D:\\MyApps"],
  "apps": ["blender"]
}
```

Apps installed in those folders, or whose name contains one of those words, are never offered for removal. The
file stays on your PC.

## Terms and privacy

[TERMS.md](TERMS.md) has the terms in plain language. In short:

- Full Sight is free: no account, adverts or telemetry.
- You use it at your own risk, under the MIT License.
- Only these leave your PC:
  - pings to your router, `1.1.1.1` and `8.8.8.8`, for the PING card;
  - reverse-DNS lookups for the addresses your PC already talks to;
  - VirusTotal, which opens in your browser only when you click it. It gets the file's SHA-256 fingerprint, never
    the file.
- STREAM SETUP's backups and THEN AND NOW's reports stay in your Documents folder. If OneDrive backs that folder up, OneDrive copies them online,
  as it does everything else there.

## Files

```
FullSight.bat      double-click launcher (runs launch.ps1 hidden)
launch.ps1         starts the engine (pythonw, admin prompt) and opens the dashboard
server.py          local web server: dashboard, live stream (SSE), actions, and the one way Full Sight stops
engine/
  collector.py     the engine: processes, services, ports, events, alerts, self-guard
  winapi.py        Windows calls via ctypes (read-only)
  desktop.py       the eye in the tray, and opening the dashboard window (never elevated)
  kb.py            knowledge base: what processes, ports and services mean
  sweep.py         slower sweeps: services, startup items, posture checks
  netintel.py      who is this IP (DNS cache, reverse DNS) and the latency heartbeat
  sniffer.py       packet radar (admin only, headers only)
  fixer.py         every change Full Sight makes: backups, undo journal, Fortress
  advisor.py       the Service Advisor
  cleanup.py       caches, leftovers, unused apps, broken entries, quarantine
  balance.py       Foreground Boost, pressure map, Old-PC Doctor
  streamkit.py     STREAM SETUP: OBS Studio and Streamlabs backups, and putting one back
  report.py        THEN AND NOW: the first measurement, now, and the report file
  records.py       the 24-hour diary behind RECORDS
  saferoom.py      Windows Sandbox launcher
web/               the dashboard (HTML/CSS/JS, no build step)
installer/
  setup.ps1        the copy-paste setup (irm ... | iex)
  setup.py         its second half: Start-menu shortcut, Settings > Apps entry, uninstall
  FullSight.iss    the installer (Inno Setup 6)
  build.ps1        builds FullSightSetup.exe, FullSight.zip and setup.ps1
  startup.ps1      the installer's start-at-sign-in task
  brand/           the installer's icon and pictures (make_images.py draws them)
docs/img/          the pictures in this README
tests/             python tests/run_all.py
data/              created at run time: logs, undo journal, backups, quarantine list (never shared)
TERMS.md           the terms, in plain language
```

## Troubleshooting

- **"Engine offline", or the splash says "not answering":** open Full Sight from the Start menu again (from source:
  `FullSight.bat`). The page reconnects by itself.
- **No eye in the tray:** Windows may have tucked it behind the **^** arrow by the clock. Drag it onto the taskbar to
  keep it in sight, or choose which icons show in Settings > Personalisation > Taskbar > Other system tray icons.
- **Nothing happens when you open it:** read `data/engine.log` (copy-paste install:
  `%LOCALAPPDATA%\Programs\Full Sight\data\engine.log`). If Python or psutil is missing, the launcher tells you.
- **A message opened in Notepad:** on PCs with App Control or Smart App Control, Windows doesn't allow PowerShell
  message boxes, so Full Sight's messages open in Notepad instead.
- **"Windows blocked part of Full Sight":** Smart App Control can still block a file Full Sight brings with it,
  because it isn't code-signed yet.
  1. Turn Smart App Control off: Windows Security > App & browser control > Smart App Control settings.
  2. Open Full Sight again.
  - On Windows 11 builds from April 2026 on, you can turn it back on later.
- **A fix says "needs admin":** stop Full Sight (⏻), open it again and click **Yes** on the Windows prompt.
- **Developer / console mode:** `python server.py --no-browser --port 1990 --data data-dev` runs a separate copy in
  a terminal, with live output and its own data folder. It never interferes with the copy the Start menu opens.

## Roadmap

- **Code signing,** so Windows stops warning about the installer and Smart App Control lets it run.
- **Linux support.**
- More tests, and more processes in the knowledge base.

## License

MIT, see [LICENSE](LICENSE). The Sletcher Systems name and keystone logo are the company's marks and aren't covered
by it, see [TERMS.md](TERMS.md).
