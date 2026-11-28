# FULL SIGHT

```
   ______      ____   _____ _       __    __
  / ____/_  __/ / /  / ___/(_)___ _/ /_  / /_
 / /_  / / / / / /   \__ \/ / __ `/ __ \/ __/
/ __/ / /_/ / / /   ___/ / / /_/ / / / / /_
/_/    \__,_/_/_/   /____/_/\__, /_/ /_/\__/
                          /____/   SOC + NOC for this PC
```

A real-time **security + network operations centre for one Windows PC**: Task Manager on super-buff mode, with a
game-HUD dashboard. It shows every process and what it *means*, every port and connection, live traffic, pings,
SSH activity, service changes and a threat level, all from one window. Then it helps you fix what it finds, and
most fixes can be undone with one click, and the few that can't are marked ONE-WAY before you confirm. It is built for old hardware: it is light on CPU, and needs no database and no cloud account.

Nothing leaves your PC. The engine listens on `127.0.0.1` only.

> **Windows 10 / 11 only, for now.** Full Sight talks to Windows directly (services, firewall, registry, event
> log), so it doesn't run on macOS or Linux. Linux support is planned, see the roadmap below.
>
> **Early days, built in public.** It runs every day on the PC it was built on, and is being tested on more.
> Issues and ideas are welcome.

## Install

**The easy way:** download **[FullSightSetup.exe](https://github.com/Sletch/full-sight/releases/latest/download/FullSightSetup.exe)**
(Windows 10/11, 64-bit) and run it. It brings its own Python, so there is nothing else to install.

- **"Windows protected your PC"?** The installer isn't code-signed yet, so SmartScreen warns about it. Click
  **More info**, then **Run anyway**. Each [release](https://github.com/Sletch/full-sight/releases) lists the
  file's SHA-256 if you want to check your download.
- **Start when I sign in** (ticked by default) starts the engine in the background when you sign in, with admin
  rights and no prompt. The **Full Sight** Start-menu shortcut then just opens the dashboard. Closing the
  dashboard leaves this engine running; **⏻** stops it until your next sign-in.
- **Uninstall** from Windows Settings > Apps. It removes the start-up task and Full Sight's own firewall rules,
  and asks before deleting your data (undo journal, backups, settings). **Undo any fixes you want back, in the
  CHANGES tab, before you uninstall.**

**From source:** install **Python 3.10+**, run `pip install -r requirements.txt`, then double-click
`FullSight.bat`.

**Versions:** the dashboard shows its version next to the logo, and [CHANGELOG.md](CHANGELOG.md) says what
changed in each one.

## Start / stop

| | |
|---|---|
| **Start** | Double-click **`FullSight.bat`** (installed: the **Full Sight** Start-menu shortcut). Windows asks *"Do you want to allow this app to make changes?"*: **Yes** = full sight (admin: packet radar, every process's details, fixes). **No** = LIMITED mode, which still works with fewer details. |
| **Use** | The dashboard opens as its own app window in your default browser. It is the **only** window. The engine runs without one. |
| **Stop** | Close the dashboard window and the engine stops by itself about a minute later. The **⏻** button stops it straight away. |
| **Re-open** | Double-click `FullSight.bat` again. If the engine is still running it just opens the window. |

Chrome, Edge, Brave or Vivaldi (as your *default* browser) opens Full Sight as an app window with no tabs and no
address bar. Any other browser gets a normal tab. Full Sight never opens a browser you don't use.

## The tabs

| Tab | What it does |
|---|---|
| **HQ** | The overview: the threat level (BOSS FIGHT), top hogs, alerts, the kill feed, RAM, incoming connections and ping. The **ONE BUTTON tune-up** lives here (see below). |
| **PROCS** | Every process with a plain-English meaning, a publisher and path check, CPU, RAM, I/O and network. Helper copies (Chrome tabs, WebView2, `dllhost`, `conhost`...) are told apart by role. Every `svchost.exe` is labelled with the service it hosts and checked for impostors. |
| **AVIARY** | Your network as a city: this PC is a tower (a floor per program, a window per port), each place it talks to is a building, and packets fly between them as pigeons. Click one to inspect its traffic live (packet headers only). |
| **PORTS** | Every door into this PC. **Fortress** shuts every door that isn't on your whitelist in one click, using Windows Firewall rules you can remove again. |
| **SECURITY** | Alerts, security posture, startup items, scheduled tasks, services, SSH keys and accounts. |
| **SERVICES** | The Service Advisor: answer a few questions ("do you use Bluetooth?") and it suggests which Windows services you can switch off, gently (stopped and set to Manual, never forced). |
| **CLEANUP** | Caches, leftover folders, unused apps and broken startup entries. Tick what you want gone. Everything goes to a same-drive quarantine first, so you can put it back. |
| **RECORDS** | 24 hours of CPU, boots and crashes, what starts with Windows, what came back after you ended it, and who caused each spike. |
| **BALANCE** | Foreground Boost (the app you're using gets the CPU first), the pressure map, and the Old-PC Doctor: one-click fixes for slow PCs. |
| **SAFE ROOM** | Open a sketchy website in Windows Sandbox, a throwaway Windows that is wiped when you close it. Needs Windows 10/11 Pro. |
| **CHANGES** | Every change Full Sight has made, with one-click undo. |

### ONE BUTTON tune-up

For when you just want your PC faster. It scans, then shows one checklist:
- safe caches;
- broken entries;
- Old-PC Doctor fixes;
- services you said you don't need;
- Foreground Boost.

Untick anything you want to keep, press go, and watch each step tick off. It skips the shader cache on purpose,
because games stutter while that rebuilds. Every step lands in CHANGES, so you can undo it.

## Safety design

- **Local only.** The engine binds `127.0.0.1`. It checks the `Host` and `Origin` headers (no DNS rebinding), and
  every action needs a per-run token.
- **The browser is never run elevated.** Only the engine gets admin.
- **Offered fixes only.** The engine applies a fix only if it offered that exact fix itself (same action, same
  target). Another program on your PC can't use the admin engine to change something Full Sight never found.
- **You confirm every fix, and every fix has an undo.** Each one is shown first, backed up first (registry export,
  task XML or the old values) and journaled in `data/changes.json` with the exact steps to reverse it.
- **VPN apps are hands-off.** WireGuard, Tailscale, ZeroTier, OpenVPN, NordVPN, Proton VPN, Mullvad and the other
  common VPN apps are never stopped, blocked, quarantined or uninstalled, so you can't lock yourself out of your
  own remote access. Firewall rules leave the mesh-VPN address range (`100.64.0.0/10`) alone. A program only gets
  this treatment if it runs from where VPNs install, so borrowing a VPN's file name doesn't work.
- **Antivirus is never removed.** Antivirus folders are never quarantined or called leftovers. Use the vendor's
  own removal tool, because antivirus leaves drivers behind that a plain delete can't remove safely.
- **Full Sight watches itself.** It measures its own CPU use. If it stays over its limit for a while, it steps
  down from TURBO to NORMAL to ECO. The dashboard does the same: if drawing gets busy, it slows its animations
  to half speed (CALM). The FOOTPRINT card in BALANCE shows what Full Sight costs.
- **Packet headers only.** The packet radar never stores, parses or sends payloads.
- **No telemetry, no accounts.** The only traffic Full Sight starts itself is pings (your router, `1.1.1.1` and
  `8.8.8.8`, for the latency heartbeat) and reverse-DNS lookups for addresses your PC is already talking to.
  VirusTotal only opens in your browser when you click it, and only the file's SHA-256 fingerprint goes there.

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

## Files

```
FullSight.bat      double-click launcher (runs launch.ps1 hidden)
launch.ps1         starts the engine (pythonw, admin prompt) and opens the dashboard
server.py          local web server: dashboard, live stream (SSE), actions
engine/
  collector.py     the engine: processes, services, ports, events, alerts, self-guard
  winapi.py        Windows calls via ctypes
  kb.py            knowledge base: what processes, ports and services mean
  sweep.py         slower sweeps: services, startup items, posture checks
  netintel.py      who is this IP (DNS cache, reverse DNS) and the latency heartbeat
  sniffer.py       packet radar (admin only, headers only)
  fixer.py         every change Full Sight makes: backups, undo journal, Fortress
  advisor.py       the Service Advisor
  cleanup.py       caches, leftovers, unused apps, broken entries, quarantine
  balance.py       Foreground Boost, pressure map, Old-PC Doctor
  records.py       the 24-hour diary behind RECORDS
  saferoom.py      Windows Sandbox launcher
web/               the dashboard (HTML/CSS/JS, no build step)
tests/             python tests/run_all.py
data/              created at run time: logs, undo journal, backups, quarantine list (never shared)
```

## Troubleshooting

- **"Engine offline" / splash says "not answering"**: double-click `FullSight.bat`. The page reconnects by itself.
- **Nothing happens on double-click**: read `data/engine.log`. If Python or psutil is missing, the launcher
  tells you in a pop-up.
- **A fix says "needs admin"**: close Full Sight, start it with `FullSight.bat` and click **Yes** on the
  Windows prompt.
- **Developer / console mode**: `python server.py --no-browser --port 1990 --data data-dev` runs a separate
  copy in a terminal with live output and its own data folder. It never interferes with the one
  `FullSight.bat` starts.

## Roadmap

- **Installer** (`FullSightSetup.exe`): bundles Python, puts Full Sight in Program Files, offers *Start with
  Windows*, and uninstalls cleanly (it offers to put back anything still in quarantine).
- **Code signing**, so Windows SmartScreen doesn't warn on download.
- **Linux support.**
- More tests, and more processes in the knowledge base.

## License

MIT. See `LICENSE`.
