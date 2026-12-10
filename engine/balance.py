"""Full Sight - BALANCE: give an old PC some love.

  * FOREGROUND BOOST  the app you're using wins: background hogs drop to below-normal priority (and get their priority
                      back the moment you switch to them, or when you turn the boost off). Nothing permanent changes.
  * OLD-PC DOCTOR     the checks that matter on a 2016-era PC: hard drive vs SSD, memory sticks (dual channel?),
                      memory compression, power plan, Fast Startup, background apps, transparency, Game DVR,
                      startup load, free space, uptime - each with a plain-English verdict and an undoable fix.
"""
from __future__ import annotations

import ctypes
import itertools
import json
import os
import re
import threading
import time
from ctypes import wintypes

import psutil

from . import fixer as fxm
from . import kb
from .fixer import NEED_ADMIN, FixError, Fixer, fix, op, ps, run
from .winapi import HKCU, HKLM, reg_get, step_back

GUID = {"high": "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "balanced": "381b4222-f694-41f0-9685-ff5bb260df2e",
        "saver": "a1841308-3541-4fab-bc81-f71556f20b4a", "ultimate": "e9a42b02-d5df-448d-aa00-03f14749eb61"}

# ======================================================================= FOREGROUND BOOST
NEVER_TOUCH = {"audiodg.exe", "dwm.exe", "csrss.exe", "explorer.exe", "winlogon.exe", "lsass.exe", "services.exe", "smss.exe",
               "wininit.exe", "fontdrvhost.exe", "ctfmon.exe", "textinputhost.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
               "searchui.exe", "searchapp.exe", "sihost.exe", "taskmgr.exe",
               "obs64.exe", "obs32.exe", "discord.exe", "spotify.exe", "vlc.exe"}   # audio/voice/streaming apps keep their slot
NEVER_TOUCH |= kb.VPN_PROCS                  # VPN apps are hands-off
# Game launchers and clients, anti-cheat, and what streamers run beside a game: never slowed (2026-12-11).
# A LAUNCHER MATTERS MOST. Windows gives a program started by a Below-normal program the same Below-normal priority
# (CreateProcess: a child of an IDLE or BELOW_NORMAL parent inherits its class). Foreground Boost slowed the Riot Client
# while it patched in the background; the League client it then started was Below normal, and so was the match the client
# started after that, playing at Below normal against a stream encoder at normal priority. Booster also repairs any
# program that inherits its slowness (repair_inherited), so this list is the first guard, not the only one.
GAMING = {
    "riotclientservices.exe", "riotclientux.exe", "riotclientuxrender.exe", "leagueclient.exe", "leagueclientux.exe",
    "leagueclientuxrender.exe", "league of legends.exe", "vgc.exe", "vgtray.exe",                       # Riot, Vanguard
    "steam.exe", "steamservice.exe", "steamwebhelper.exe", "epicgameslauncher.exe", "epicwebhelper.exe",
    "battle.net.exe", "agent.exe", "eadesktop.exe", "eabackgroundservice.exe", "origin.exe", "upc.exe",
    "ubisoftconnect.exe", "galaxyclient.exe", "gamingservices.exe", "xboxpcapp.exe",                      # launchers
    "easyanticheat.exe", "easyanticheat_eos.exe", "beservice.exe", "faceitclient.exe", "faceit.exe",       # anti-cheat
    "streamlabs desktop.exe", "streamlabs obs.exe", "xsplit.core.exe", "twitch studio.exe", "nvidia broadcast.exe",
    "nvcontainer.exe", "streamdeck.exe", "wavelink.exe", "voicemeeter.exe", "voicemeeterpro.exe",
    "voicemeeter8.exe", "voicemeeter8x64.exe", "ts3client_win64.exe", "mumble.exe",                       # streaming, voice
}
NEVER_TOUCH |= GAMING
# Windows background workers that are safe to slow down (they already run at low priority on newer Windows)
BG_WORKERS = {"searchindexer.exe", "searchprotocolhost.exe", "searchfilterhost.exe", "tiworker.exe", "compattelrunner.exe", "mousocoreworker.exe",
              "usocoreworker.exe", "wsappx.exe", "sppsvc.exe", "musnotification.exe", "dismhost.exe", "msiexec.exe", "backgroundtaskhost.exe"}
HOG_PCT = 4.0          # smoothed CPU% that counts as a background hog

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]


def foreground_pid() -> int:
    hwnd = _user32.GetForegroundWindow()
    if not hwnd:
        return 0
    pid = wintypes.DWORD(0)
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


class Booster:
    """Lowers background hogs to BELOW_NORMAL while ON and restores exactly what it changed."""

    def __init__(self, self_pid: int, on_event) -> None:
        self.on = False
        self.self_pid = self_pid
        self.on_event = on_event
        self.lowered: dict[int, dict] = {}     # pid -> {ct, name, old, t}
        # Programs whose children may have inherited Below normal from Full Sight: everything it slowed (since when) and
        # everything it repaired (since it started). Kept until the program exits, because a launcher put back to normal
        # can still have started a child while it was slow.
        self.tainted: dict[int, tuple[float, float]] = {}  # pid -> (create time, slow since)
        self.checked: set[int] = set()                     # programs already looked at for an inherited priority
        self.repaired = 0
        self.fg = (0, "")
        self.lock = threading.Lock()
        self.last = 0.0
        try:
            self.me = psutil.Process().username()
        except Exception:
            self.me = None

    def set(self, on: bool) -> dict:
        with self.lock:
            self.on = bool(on)
            if not self.on:
                n = self._restore_all()
                self.on_event("prio", "info", f"Foreground Boost off - {n} background program{'s' if n != 1 else ''} back to normal priority")
                return {"ok": True, "msg": f"Foreground Boost is off. {n} program{'s' if n != 1 else ''} restored."}
        self.on_event("prio", "info", "Foreground Boost on - the app in front gets the CPU first")
        return {"ok": True, "msg": "Foreground Boost is on: background hogs drop to low priority while you use something else."}

    def _restore(self, pid: int, rec: dict) -> bool:
        try:
            p = psutil.Process(pid)
            if abs(p.create_time() - rec["ct"]) > 1:
                return False
            if p.nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS:
                p.nice(rec["old"])
            return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            return False

    def _restore_all(self) -> int:
        n = sum(1 for pid, rec in list(self.lowered.items()) if self._restore(pid, rec))
        self.lowered.clear()
        # tainted stays: a program started in the last two seconds may still hold the slow priority it inherited, and
        # the repair keeps running after the boost is off until every program Full Sight slowed has closed.
        return n

    def repair_inherited(self, meta: dict, parent_of) -> list[str]:
        """Put back to normal every program that inherited Below normal from a program Foreground Boost slowed.

        Windows hands a slowed program's priority to every program it starts, and on down the line: a slowed launcher
        starts a game client, which starts the match. Each new program is looked at once, oldest first so a parent is
        repaired before its child is judged, and only one that started after its parent was slowed, and is Below normal
        now, goes back to normal. Returns their names, for the kill feed."""
        fixed = []
        new = sorted((pid for pid in meta if pid not in self.checked), key=lambda p: meta[p].get("ct") or 0)
        for pid in new:
            self.checked.add(pid)
            par = parent_of(pid)
            t = self.tainted.get(par)
            if not t or pid in (0, 4, self.self_pid):
                continue
            try:
                p = psutil.Process(pid)
                ct = p.create_time()
                pp = psutil.Process(par)
                if abs(pp.create_time() - t[0]) > 1 or ct < t[1]:
                    continue  # a new program with an old one's number, or started before its parent was slowed
                if p.nice() != psutil.BELOW_NORMAL_PRIORITY_CLASS:
                    continue
                p.nice(psutil.NORMAL_PRIORITY_CLASS)
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue
            self.tainted[pid] = (ct, ct)
            self.repaired += 1
            m = meta.get(pid) or {}
            fixed.append(m.get("fn") or m.get("name") or f"PID {pid}")
        return fixed

    def tick(self, now: float, meta: dict, hog: dict, admin: bool, rows: dict | None = None) -> None:
        """Called from the engine tick (every ~2 s is plenty). `rows` is the engine's process snapshot (pid -> (row, ...),
        row[1] = the parent's pid), for the programs a slowed one started."""
        if (not self.on and not self.tainted) or now - self.last < 2:
            return
        self.last = now
        with self.lock:
            for pid in [p for p in self.tainted if p not in meta]:
                del self.tainted[pid]
            self.checked &= set(meta)
            if self.on:
                self._boost(meta, hog, admin, now)
            if rows is not None:
                for name in self.repair_inherited(meta, lambda pid: (rows.get(pid) or ((0, 0),))[0][1]):
                    self.on_event("prio", "info", f"{name} is back to normal priority: it was started by a program Foreground "
                                                  "Boost had slowed, and Windows passes that on")

    def _boost(self, meta: dict, hog: dict, admin: bool, now: float) -> None:
        """Slow the background hogs and give the app in front back what it lost. Under self.lock."""
        fg = foreground_pid()
        fm = meta.get(fg) or {}
        fg_name = (fm.get("name") or "").lower()
        self.fg = (fg, fm.get("fn") or fm.get("name") or "")
        # the app you switched to gets its priority back straight away (all its processes)
        for pid, rec in list(self.lowered.items()):
            if pid == fg or (fg_name and rec["name"].lower() == fg_name) or pid not in meta:
                self._restore(pid, rec)
                self.lowered.pop(pid, None)
        for pid, e in hog.items():
            if e < HOG_PCT or pid in self.lowered or pid in (0, 4, fg, self.self_pid):
                continue
            m = meta.get(pid)
            if not m:
                continue
            low = m["name"].lower()
            if low == fg_name or low in NEVER_TOUCH or m.get("safe") == "crit" or fxm.ROOT.lower() in (m.get("cmd") or "").lower():
                continue                                  # (the last one: another copy of Full Sight)
            mine = self.me and m.get("user") and m["user"].lower() == self.me.lower()
            if not (mine or (admin and low in BG_WORKERS)):
                continue                                  # other users' and system processes stay as they are
            try:
                p = psutil.Process(pid)
                old = p.nice()
                if old != psutil.NORMAL_PRIORITY_CLASS:
                    continue                              # someone chose its priority on purpose - leave it
                p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
                self.lowered[pid] = {"ct": p.create_time(), "name": m["name"], "fn": m.get("fn") or m["name"], "old": old, "t": now}
                self.tainted[pid] = (p.create_time(), now)
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue

    def view(self, rows: dict) -> dict:
        with self.lock:
            low = [{"pid": pid, "name": r["name"], "fn": r["fn"], "since": r["t"], "cpu": round(rows[pid][1], 1) if pid in rows else 0}
                   for pid, r in self.lowered.items()]
        low.sort(key=lambda x: -x["cpu"])
        return {"on": self.on, "fg": {"pid": self.fg[0], "name": self.fg[1]}, "lowered": low}


# ======================================================================= OLD-PC DOCTOR
PROBE = r"""
$ErrorActionPreference = 'SilentlyContinue'
$o = [ordered]@{}
$sysnum = $null
try { $sysnum = (Get-Partition -DriveLetter ($env:SystemDrive.TrimEnd(':')) -ErrorAction Stop | Get-Disk -ErrorAction Stop).Number } catch { }
$o.disks = @(Get-PhysicalDisk | ForEach-Object { @{ n = "$($_.FriendlyName)"; media = "$($_.MediaType)"; bus = "$($_.BusType)"; size = [int64]$_.Size;
  id = "$($_.DeviceId)"; sys = ("$($_.DeviceId)" -eq "$sysnum") } })
$o.ram = @(Get-CimInstance Win32_PhysicalMemory | ForEach-Object { @{ gb = [int64]($_.Capacity / 1GB); mhz = [int]$_.Speed; cfg = [int]$_.ConfiguredClockSpeed;
  slot = "$($_.DeviceLocator)"; bank = "$($_.BankLabel)" } })
try { $m = Get-MMAgent -ErrorAction Stop; $o.mma = @{ mc = [bool]$m.MemoryCompression; pc = [bool]$m.PageCombining } } catch { $o.mma = $null }
$cs = Get-CimInstance Win32_ComputerSystem
$o.hv = [bool]$cs.HypervisorPresent
$o.pf_auto = [bool]$cs.AutomaticManagedPagefile
$o.pagefile = @(Get-CimInstance Win32_PageFileUsage | ForEach-Object { @{ path = "$($_.Name)"; mb = [int]$_.AllocatedBaseSize; used = [int]$_.CurrentUsage; peak = [int]$_.PeakUsage } })
$p = Get-CimInstance Win32_Processor | Select-Object -First 1
$o.vtx = [bool]$p.VirtualizationFirmwareEnabled
$f = Get-CimInstance Win32_OptionalFeature -Filter "Name='Containers-DisposableClientVM'"
$o.sandbox = if ($f) { [int]$f.InstallState } else { 3 }
$o | ConvertTo-Json -Depth 4 -Compress
"""


def probe() -> dict:
    rc, out = ps(PROBE, timeout=60)
    m = re.search(r"\{.*\}\s*$", out, re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def power_plans() -> tuple[list[dict], str]:
    rc, out = run(["powercfg", "/list"], timeout=15)
    plans, active = [], ""
    for mm in re.finditer(r"([0-9a-f]{8}-[0-9a-f-]{27})\s+\((.+?)\)\s*(\*)?", out, re.I):
        plans.append({"guid": mm.group(1).lower(), "name": mm.group(2)})
        if mm.group(3):
            active = mm.group(1).lower()
    return plans, active


class Doctor:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.p: dict = {}
        self.t = 0.0
        self.busy = False

    def refresh(self, force: bool = False) -> None:
        if self.busy or (not force and time.time() - self.t < 600):
            return
        self.busy = True

        def work():
            step_back()
            try:
                p = probe()
                p["plans"], p["plan"] = power_plans()
                with self.lock:
                    self.p, self.t = p, time.time()
            finally:
                self.busy = False
        threading.Thread(target=work, daemon=True, name="fs-doctor").start()

    def checks(self, ctx: dict) -> list[dict]:
        """ctx: admin, ram_total, swap, autoruns, disks (sweep), uptime, svc (svc_by_name), cpu_avg, ram_avg"""
        with self.lock:
            p = dict(self.p)
        out = []

        def add(cid, label, state, detail, fixes=None, link=None):
            out.append({"id": cid, "label": label, "state": state, "detail": detail, "fixes": fixes or [], "link": link})

        admin = ctx["admin"]
        # 1. the system drive: spinning disk or SSD
        disks = p.get("disks") or []
        sysd = next((d for d in disks if d.get("sys")), None)
        if sysd:
            media = (sysd.get("media") or "").upper()
            nm = sysd.get("n") or "system drive"
            if media == "HDD":
                add("disk", "Windows drive", "bad", f"{nm} is a spinning hard drive - the #1 reason an old PC feels slow (boot, app starts, updates all wait on it). "
                    "A SATA SSD is the biggest upgrade you can give this PC; clone the drive and it feels new.")
            elif media == "SSD":
                add("disk", "Windows drive", "good", f"{nm} is an SSD{' (NVMe)' if (sysd.get('bus') or '').upper() == 'NVME' else ''} - fast storage, nice.")
            else:
                add("disk", "Windows drive", "info", f"{nm}: Windows doesn't say whether it's an SSD or a hard drive.")
        others = [d for d in disks if not d.get("sys") and (d.get("media") or "").upper() == "HDD"]
        if others:
            add("disk2", "Other drives", "info", f"{len(others)} hard drive{'s' if len(others) > 1 else ''} ({', '.join(d['n'] for d in others[:3])}). "
                "Fine for games and storage - keep Windows and your most-used apps on the fastest drive.")
        # 2. memory sticks: matched pairs run dual-channel
        ram = p.get("ram") or []
        if ram:
            sizes = sorted((r.get("gb") or 0 for r in ram), reverse=True)
            speed = min((r.get("cfg") or r.get("mhz") or 0) for r in ram) or None
            desc = " + ".join(f"{g} GB" for g in sizes) + (f" @ {speed} MHz" if speed else "")
            chan: dict[str, int] = {}
            for r in ram:  # "ChannelA-DIMM0" / "DIMM A1" / "BANK 0" - group the sticks by memory channel
                mm = re.search(r"channel\s*([a-d])|dimm\s*([a-d])\d|^([a-d])\d", (r.get("slot") or "") + " ", re.I)
                ch = (mm.group(1) or mm.group(2) or mm.group(3)).upper() if mm else None
                if ch:
                    chan[ch] = chan.get(ch, 0) + (r.get("gb") or 0)
            if len(ram) == 1:
                add("ram", "Memory sticks", "warn", f"{desc} - one stick runs single-channel (half the memory bandwidth). A matching second stick helps games a lot.")
            elif len(chan) >= 2:
                a, b = sorted(chan.values(), reverse=True)[:2]
                per = ", ".join(f"channel {k}: {v} GB" for k, v in sorted(chan.items()))
                if a == b:
                    add("ram", "Memory sticks", "good", f"{desc} ({per}) - both channels equal, all of it runs dual-channel.")
                else:
                    half = len(sizes) // 2
                    even = len(sizes) % 2 == 0 and any(sum(c) * 2 == sum(sizes) for c in itertools.combinations(sizes, half))
                    add("ram", "Memory sticks", "info", f"{desc} ({per}). {b * 2} GB runs dual-channel, the last {a - b} GB single-channel ('flex mode') - "
                        "fine for everyday use. " + (f"Moving the sticks so each channel holds {sum(sizes) // 2} GB would make all of it dual-channel."
                                                     if even else "With these stick sizes the channels can't be made equal - a hardware limit, nothing to fix in Windows."))
            elif len(set(sizes)) > 1 and len(ram) == 2:
                small = min(sizes)
                add("ram", "Memory sticks", "info", f"{desc} - mismatched sticks run in 'flex mode': {small * 2} GB dual-channel, {sum(sizes) - small * 2} GB single-channel.")
            else:
                add("ram", "Memory sticks", "good", f"{desc} - matched sticks, dual-channel.")
        # 3. memory compression: costs CPU, saves RAM - with lots of free RAM, the CPU matters more
        mma = p.get("mma")
        total_gb = ctx["ram_total"] / 1073741824
        if mma is None:
            add("mc", "Memory compression", "info", "Run Full Sight as admin to check it." if not admin else "Couldn't read the memory manager settings.")
        elif mma.get("mc") and total_gb >= 12 and ctx.get("ram_avg", 100) < 70:
            add("mc", "Memory compression", "warn", f"On. It squeezes RAM using CPU time - with {total_gb:.0f} GB and RAM mostly free, your 4-core CPU is the tighter resource. "
                "Switching it off gives that CPU time back.",
                [fix("mmagent", "Switch memory compression off", "Windows stops compressing RAM. Takes effect after a restart; undo switches it back on.",
                     "safe", True, True, feature="mc", on=False, label="Memory compression off")])
        else:
            add("mc", "Memory compression", "good", ("On" if mma.get("mc") else "Off") + " - right for how much RAM you use.")
        # 4. power plan
        plans, active = p.get("plans") or [], p.get("plan") or ""
        if plans:
            an = next((x["name"] for x in plans if x["guid"] == active), "?")
            high = next((x for x in plans if x["guid"] in (GUID["high"], GUID["ultimate"])), None)
            if active in (GUID["high"], GUID["ultimate"]):
                add("power", "Power plan", "good", f"{an} - the CPU stays at full speed.")
            elif high:
                add("power", "Power plan", "warn", f"{an}. On a desktop, High performance keeps the CPU clocked up instead of ramping up and down - less stutter, a few watts more.",
                    [fix("power_plan", f"Switch to {high['name']}", "Same as Control Panel > Power Options. Undo switches back.", "safe", True, guid=high["guid"],
                         label=f"Power plan: {high['name']}")])
            else:
                add("power", "Power plan", "warn", f"{an}. High performance isn't listed on this PC - Full Sight can add it.",
                    [fix("power_plan", "Add + switch to High performance", "Creates Windows' standard High performance plan and switches to it. Undo switches back.",
                         "safe", True, guid=GUID["high"], label="Power plan: High performance")])
        # 5. Fast Startup
        hb = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled")
        if hb == 1:
            add("fast", "Fast Startup", "warn", "On: 'Shut down' hibernates Windows' core, so drivers and leaks are never cleared (uptime keeps counting). "
                "Off: every shut down is a fresh start, boots are a few seconds slower.",
                [fix("reg_set", "Turn Fast Startup off", "Shut down really shuts down. Undo turns it back on.", "safe", True, key="hiberboot", value=0,
                     label="Turned off Fast Startup")])
        elif hb == 0:
            add("fast", "Fast Startup", "good", "Off - every shut down is a fresh start.")
        # 6. background apps (Store apps running when you're not using them)
        bg = reg_get(HKCU, r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled")
        if bg != 1:
            add("bgapps", "Background apps", "warn", "Store apps (Mail, Weather, Xbox, Phone Link...) may run in the background, waking up to sync.",
                [fix("reg_user", "Stop Store apps running in the background", "Same switch as Settings > Privacy > Background apps. Undo turns it back on.",
                     "safe", True, key="bgapps", value=1, label="Background apps off")])
        else:
            add("bgapps", "Background apps", "good", "Store apps don't run in the background.")
        # 7. transparency (the blur behind Start and the taskbar is drawn by the GPU, all the time)
        tr = reg_get(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency")
        if tr != 0:
            add("transp", "Transparency effects", "info", "On. The see-through Start menu and taskbar cost a little GPU and Desktop Window Manager time.",
                [fix("reg_user", "Turn transparency off", "Solid Start menu and taskbar, applied straight away. Undo turns it back on.", "safe", True,
                     key="transparency", value=0, label="Transparency off")])
        else:
            add("transp", "Transparency effects", "good", "Off.")
        # 8. Game DVR background recording (records the last minutes of every game, constantly)
        dvr = reg_get(HKCU, r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled")
        gdvr = reg_get(HKCU, r"System\GameConfigStore", "GameDVR_Enabled")
        if dvr == 1 or gdvr == 1:
            add("dvr", "Game DVR recording", "warn", "Xbox Game Bar can record in the background while you play - that costs FPS on an old CPU.",
                [fix("reg_user", "Turn background recording off", "Game Bar's background capture stops. Undo turns it back on.", "safe", True,
                     key="gamedvr", value=0, label="Game DVR off")])
        else:
            add("dvr", "Game DVR recording", "good", "Off.")
        # 9. visual effects
        vfx = reg_get(HKCU, r"Software\Microsoft\Windows\CurrentVersion\Explorer\VisualEffects", "VisualFXSetting")
        if vfx != 2:
            add("vfx", "Visual effects", "info", "Window animations, shadows and fades are on. 'Adjust for best performance' (keep 'Smooth edges of screen fonts' ticked) makes "
                "an old PC feel snappier.", [fix("open", "Open Performance Options", "Windows' own dialog - pick what you want to keep.", "safe", False, target="perfopts")])
        else:
            add("vfx", "Visual effects", "good", "Set for best performance.")
        # 10. what starts with Windows
        auto = [a for a in ctx.get("autoruns") or [] if a.get("enabled")]
        add("startup", "Starts with Windows", "warn" if len(auto) > 12 else "good",
            f"{len(auto)} startup entries are on." + (" Each one slows the boot - RECORDS shows which start every time." if len(auto) > 12 else ""),
            link="rec")
        # 11. free space on the Windows drive
        sysdrive = (os.environ.get("SystemDrive", "C:") + "\\").upper()
        d = next((x for x in ctx.get("disks") or [] if x.get("mount", "").upper() == sysdrive), None)
        if d:
            free = d["total"] - d["used"]
            pct = free / d["total"] * 100 if d["total"] else 100
            st = "bad" if pct < 8 else "warn" if pct < 15 else "good"
            add("space", f"Free space on {sysdrive[:2]}", st, f"{free / 1073741824:.0f} GB free ({pct:.0f}%)." +
                (" Windows slows down and updates fail when the system drive is nearly full - CLEANUP finds what to clear." if st != "good" else ""), link="clean")
        # 12. page file
        pf = p.get("pagefile") or []
        if pf:
            used = sum(x.get("used") or 0 for x in pf)
            peak = max((x.get("peak") or 0) for x in pf)
            add("pagefile", "Page file", "info" if peak > 2048 else "good",
                f"{', '.join(x['path'] for x in pf)} - {'managed by Windows' if p.get('pf_auto') else 'fixed size'}, {used} MB in use now, peak {peak} MB." +
                (" A busy page file on a hard drive means RAM ran out at some point." if peak > 2048 else ""))
        # 13. uptime
        up = ctx.get("uptime", 0)
        if up > 7 * 86400:
            add("uptime", "Last restart", "warn", f"{up / 86400:.0f} days ago. A restart clears memory leaks and finishes pending updates.")
        return out


# ======================================================================= fixes BALANCE adds
fxm.REG.update({
    "bgapps": (HKCU, r"Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", fxm.winreg.REG_DWORD),
    "transparency": (HKCU, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "EnableTransparency", fxm.winreg.REG_DWORD),
    "gamedvr": (HKCU, r"Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", fxm.winreg.REG_DWORD),
    "gamedvr2": (HKCU, r"System\GameConfigStore", "GameDVR_Enabled", fxm.winreg.REG_DWORD),
})
fxm.OPEN["perfopts"] = ["SystemPropertiesPerformance.exe"]


@op("reg_user", admin=False)
def op_reg_user(fx: Fixer, key: str, value, label: str = "") -> dict:
    """Your own (HKCU) Windows settings - no admin needed, undo puts the old value back."""
    if key not in fxm.REG or fxm.REG[key][0] != HKCU:
        raise FixError("That setting isn't one of your own (HKCU) settings.")
    keys = [key] + (["gamedvr2"] if key == "gamedvr" else [])
    undo = []
    for k in keys:
        root, path, name, typ = fxm.REG[k]
        old, _t = fxm._reg_read(root, path, name)
        fxm._reg_write(root, path, name, typ, int(value) if typ == fxm.winreg.REG_DWORD else str(value))
        undo.append({"key": k, "value": old, "existed": old is not None})
    e = fx.journal.add("reg_user", ", ".join(fxm.REG[k][2] for k in keys), label or f"Set {key} = {value}", {"op": "reg_user_back", "items": undo},
                       before={u["key"]: u["value"] for u in undo}, after={"value": value})
    return fx.done(e, (label or "Done") + ".")


def undo_reg_user(fx: Fixer, u: dict, e: dict) -> str:
    for it in u.get("items", []):
        root, path, name, typ = fxm.REG[it["key"]]
        if root != HKCU:
            continue
        if it.get("existed"):
            fxm._reg_write(root, path, name, typ, it["value"])
        else:
            fxm._reg_delete(root, path, name)
    return "Setting restored."


@op("power_plan", admin=False)
def op_power_plan(fx: Fixer, guid: str, label: str = "") -> dict:
    g = str(guid).lower()
    if not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", g):
        raise FixError("Bad power plan id.")
    plans, active = power_plans()
    if g not in {x["guid"] for x in plans}:
        if g not in GUID.values():
            raise FixError("That power plan isn't on this PC.")
        rc, out = run(["powercfg", "-duplicatescheme", g, g], timeout=20)   # restores Windows' standard plan under its usual id
        if rc != 0:
            raise FixError("Windows wouldn't add the plan: " + out[-160:])
    rc, out = run(["powercfg", "/setactive", g], timeout=20)
    if rc != 0:
        raise FixError("Windows refused: " + out[-160:])
    e = fx.journal.add("power_plan", g, label or "Power plan changed", {"op": "power_plan_back", "guid": active} if active else None, before={"guid": active},
                       after={"guid": g})
    return fx.done(e, (label or "Power plan changed") + ".")


def undo_power_plan(fx: Fixer, u: dict, e: dict) -> str:
    rc, out = run(["powercfg", "/setactive", u["guid"]], timeout=20)
    if rc != 0:
        raise FixError(out[-160:])
    return "Power plan switched back."


fxm.UNDO.update({"reg_user_back": undo_reg_user, "power_plan_back": undo_power_plan})
fxm.UNDO_NO_ADMIN.update({"reg_user_back", "power_plan_back"})
