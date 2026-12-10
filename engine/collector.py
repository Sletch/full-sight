"""Full Sight - the engine.

Samples the machine every tick (processes, sockets, CPU/RAM/disk/network),
works out what changed, raises SOC alerts, and streams one compact JSON frame
per tick to every open dashboard over Server-Sent Events.
"""
from __future__ import annotations

import collections
import heapq
import ipaddress
import json
import math
import os
import queue
import socket
import subprocess
import threading
import time
import traceback

import psutil

from . import fixer as fxm
from . import kb, sweep, winapi
from .fixer import Fixer
from .advisor import Advisor
from .cleanup import Cleanup
from .records import Records
from .balance import Booster, Doctor
from .streamkit import StreamKit
from .report import Report, hp_from, last_boot_seconds
from .saferoom import FEATURE as SANDBOX_FEATURE, SafeRoom
from .netintel import DnsMapper, LatencyProbe
from .sniffer import PacketRadar

VERSION = "1.2.0"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
SYSROOT = os.environ.get("SystemRoot", r"C:\Windows").lower()
SYS32 = SYSROOT + "\\system32\\"
SYSWOW = SYSROOT + "\\syswow64\\"

MODES = {"turbo": 0.5, "normal": 1.0, "eco": 2.5}
PING_EVERY = {"turbo": 1.0, "normal": 2.0, "eco": 5.0}
# the self-guard: Full Sight's own engine, in % of the whole CPU (all cores), averaged over ~30 s. It normally sits
# around 0.5% - these only trip on a real problem (a runaway scan, a flood of new processes).
GUARD_LIMIT = {"turbo": 6.0, "normal": 4.0, "eco": 3.0}
RISKY_PORTS = {21: "FTP", 22: "SSH", 23: "Telnet", 623: "Intel AMT", 664: "Intel AMT", 1080: "SOCKS proxy", 3389: "Remote Desktop", 4444: "port 4444",
               5900: "VNC", 5985: "WinRM", 5986: "WinRM", 6667: "IRC", 16992: "Intel AMT", 16993: "Intel AMT",
               31337: "port 31337"}
CGNAT = ipaddress.ip_network("100.64.0.0/10")
PRIORITY = {"idle": psutil.IDLE_PRIORITY_CLASS, "below": psutil.BELOW_NORMAL_PRIORITY_CLASS,
            "normal": psutil.NORMAL_PRIORITY_CLASS, "above": psutil.ABOVE_NORMAL_PRIORITY_CLASS}
PRIORITY_NAME = {v: k for k, v in PRIORITY.items()}  # the class Windows reports -> Full Sight's level name
PRIORITY_LABEL = {"idle": "Low", "below": "Below normal", "normal": "Normal", "above": "Above normal"}  # Task Manager's names
# Who may start Windows' most-impersonated processes. The real ones never break these rules.
HOST_PARENTS = {"svchost.exe": ("services.exe",), "lsass.exe": ("wininit.exe",), "services.exe": ("wininit.exe",),
                "lsaiso.exe": ("wininit.exe",), "spoolsv.exe": ("services.exe",), "searchindexer.exe": ("services.exe",),
                "smss.exe": ("system", "smss.exe")}
ORPHAN_OK = {"csrss.exe", "wininit.exe", "winlogon.exe"}  # started by a copy of smss.exe that exits straight away
SINGLETONS = ("lsass.exe", "services.exe", "wininit.exe", "lsaiso.exe")


def ft_to_epoch(ft: int) -> float:
    return (ft - winapi.FILETIME_EPOCH) / 1e7 if ft > winapi.FILETIME_EPOCH else 0.0


_scope: dict[str, str] = {}


def ip_scope(ip: str) -> str:
    """lo = this PC, lan = your network, vpn = mesh-VPN / CGNAT range, net = the internet."""
    s = _scope.get(ip)
    if s is not None:
        return s
    try:
        a = ipaddress.ip_address(ip.split("%", 1)[0])
        if a.version == 6 and a.ipv4_mapped:
            a = a.ipv4_mapped
        if a.is_loopback or a.is_unspecified:
            s = "lo"
        elif a.version == 4 and a in CGNAT:
            s = "vpn"
        elif a.is_private or a.is_link_local or a.is_multicast:
            s = "lan"
        else:
            s = "net"
    except ValueError:
        s = "net"
    if len(_scope) > 50000:
        _scope.clear()
    _scope[ip] = s
    return s


def exposure(lip: str) -> str:
    if lip in ("0.0.0.0", "::", ""):
        return "all"
    if lip.startswith("127.") or lip == "::1":
        return "local"
    return "ip"


def fmt_dur(s: float) -> str:
    s = int(s)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h {s % 3600 // 60}m"
    return f"{s // 86400}d {s % 86400 // 3600}h"


class Engine:
    def __init__(self, mode: str = "normal", data_dir: str | None = None) -> None:
        self.data = data_dir or DATA_DIR  # a test/preview copy gets its own folder: it never touches your real journal
        os.makedirs(self.data, exist_ok=True)
        self.mode = mode if mode in MODES else "normal"
        self.interval = MODES[self.mode]
        self.admin = winapi.is_admin()
        self.ncpu = psutil.cpu_count() or 1
        self.ncores = psutil.cpu_count(logical=False) or self.ncpu
        self.pid = os.getpid()
        self.machine = winapi.machine_info()
        self.boot = psutil.boot_time()
        self.snapper = winapi.ProcessSnapshotter()
        self.lock = threading.RLock()
        self.subs: set[queue.Queue] = set()
        self.subs_lock = threading.Lock()
        self.running = True
        self.seq = 0
        self.prev: dict[int, tuple] = {}
        self.rows: dict[int, tuple] = {}
        self.last_t: float | None = None
        self.meta: dict[int, dict] = {}
        self.meta_dirty: set[int] = set()
        self.vinfo: dict[str, dict] = {}
        self.svc_by_pid: dict[int, list] = {}
        self.host_idle: dict[tuple, float] = {}  # (pid, start) of a Service Host -> when we first saw it host nothing
        self.svc_by_name: dict[str, dict] = {}
        self.svc_info: dict[str, dict] = {}       # lower-case service name -> registry facts (sweep.service_detail)
        self.svc_running: dict[str, dict] | None = None
        self.svc_soon = False                     # a new Service Host appeared: name it on the next slow pass
        self.pnames: dict[int, str] = {}
        self.split_kb = winapi.reg_get(winapi.HKLM, r"SYSTEM\CurrentControlSet\Control", "SvcHostSplitThresholdInKB")
        self.events: collections.deque = collections.deque(maxlen=800)
        self.new_events: list[dict] = []
        self.alerts: dict[str, dict] = {}
        self.alert_log = os.path.join(self.data, "alerts.log")
        self.snoozed: dict[str, dict] = self._load_json("snoozed.json", {})  # alert id -> {until, title, sev}
        # Priorities you changed, so the dashboard can offer the way back: pid -> {ct, level, was}. "was" is the
        # level before your first change; the entry goes when the program closes or is back where it started.
        self.prio_set: dict[int, dict] = {}
        self.conn_keys: dict | None = None   # live TCP conversation -> when Full Sight first saw it
        self.last_port_pid: dict = {}
        self.listen_keys: set | None = None
        self.last_conns: list = []
        self.last_listen: list = []
        self.announced: dict = {}
        self.hog: dict[int, float] = {}
        self.hog_cool: dict[int, float] = {}
        self.hist = {k: collections.deque(maxlen=240) for k in ("t", "cpu", "ram", "rx", "tx", "dr", "dw")}
        self.net_prev = None
        self.disk_prev = None
        self.stat_prev = None
        self.last_data: str | None = None
        self.slow: dict = {"watched": [], "posture": [], "ssh": {}, "accounts": [], "autoruns": [], "tp_services": [],
                           "tasks": None, "disks": [], "nics": [], "services_running": 0, "services_total": 0, "svchost": {}}
        self.slow_version = 0
        self.req_rescan = threading.Event()
        self.dns = DnsMapper()
        self.lat = LatencyProbe(PING_EVERY[self.mode])
        self.radar = PacketRadar()
        self.radar_wanted = self.admin
        self.icmp_seen: dict[str, float] = {}
        self.first_done = False
        self.tick_ms = 0.0
        self.t_start = time.time()
        self.guard = {"t": 0.0, "ema": 0.0, "ram": 0, "over": 0.0, "user": 0.0, "auto_t": 0.0, "auto": None}
        self.fixer = Fixer(self.data, self.admin, on_event=self._fix_event)
        self.advisor = Advisor(self.data)
        self.cleanup = Cleanup(self.fixer)
        self.records = Records(self.data, self.boot, self.pid)
        self.booster = Booster(self.pid, self._fix_event)
        self.doctor = Doctor()
        self.saferoom = SafeRoom(self.data, self.admin)
        # STREAM SETUP on BALANCE: OBS and Streamlabs backups. It asks the engine's own process list whether either app
        # is open, rather than taking another snapshot of its own.
        self.streamkit = StreamKit(self.fixer, self.data, names=lambda: {n.lower() for n in list(self.pnames.values())},
                                   version=VERSION)
        # THEN AND NOW at the top of CHANGES: the first measurement of this PC, now, and the report (engine/report.py).
        self.report = Report(self.data, self.report_facts, info=self.report_info, version=VERSION)
        psutil.cpu_percent(percpu=True)
        psutil.cpu_times_percent()

    # ================================================================= lifecycle
    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="fs-engine").start()
        threading.Thread(target=self._slow_loop, daemon=True, name="fs-slow").start()

    def stop(self) -> None:
        self.running = False
        self.radar.stop()
        self.records.save(force=True)
        if self.booster.on:
            self.booster.set(False)  # give every program its priority back

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=8)
        with self.subs_lock:
            self.subs.add(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.subs_lock:
            self.subs.discard(q)

    def _publish(self, ev: str, data: str) -> None:
        with self.subs_lock:
            subs = list(self.subs)
        for q in subs:
            try:
                q.put_nowait((ev, data))
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait((ev, data))
                except (queue.Empty, queue.Full):
                    pass

    def bye(self) -> None:
        """Full Sight is stopping: tell every open dashboard, so each one closes its own window instead of waiting
        for an engine that is not coming back."""
        self._publish("bye", "{}")

    def _loop(self) -> None:
        winapi.step_back()  # the engine never wins the CPU from the program you're using
        while self.running:
            t0 = time.perf_counter()
            try:
                self.tick()
            except Exception:
                traceback.print_exc()
            el = time.perf_counter() - t0
            self.tick_ms = el * 1000
            try:
                self._self_guard()
            except Exception:
                traceback.print_exc()
            interval = self.interval if self.subs else max(self.interval, 3.0)  # nobody watching -> idle pace
            time.sleep(max(0.05, interval - el))

    # ================================================================= files in the data folder
    def _load_json(self, name: str, default):
        try:
            with open(os.path.join(self.data, name), encoding="utf-8-sig") as f:
                d = json.load(f)
            return d if isinstance(d, type(default)) else default
        except (OSError, ValueError):
            return default

    def _save_json(self, name: str, obj) -> None:
        path = os.path.join(self.data, name)
        try:
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(obj, f, indent=1, default=str)
            os.replace(path + ".tmp", path)
        except OSError:
            pass

    def _fix_event(self, kind: str, sev: str, msg: str) -> None:
        with self.lock:
            self._event(kind, sev, msg)

    # ================================================================= events & alerts
    def _event(self, kind: str, sev: str, msg: str, pid: int | None = None, **kw) -> None:
        ev = {"t": round(time.time(), 2), "k": kind, "s": sev, "m": msg}
        if pid is not None:
            ev["p"] = pid
        if kw:
            ev.update(kw)
        self.events.append(ev)
        self.new_events.append(ev)

    def _alert(self, key: str, sev: str, title: str, detail: str, fix: str = "", pid: int | None = None,
               kind: str = "sec", ttl: float | None = None, fixes: list | None = None) -> None:
        """fix = advice in words; fixes = buttons the dashboard can offer (see fixer.fix)."""
        now = time.time()
        a = self.alerts.get(key)
        if a is not None:
            a["last"] = now
            if fixes is not None:
                a["fixes"] = fixes
            return
        z = self.snoozed.get(key)
        if z and z.get("until", 0) > now:
            return
        self.alerts[key] = {"id": key, "sev": sev, "title": title, "detail": detail, "fix": fix, "pid": pid,
                            "kind": kind, "since": round(now, 1), "last": now, "ttl": ttl, "fixes": fixes or []}
        self._event("alert", sev, title, pid, aid=key, ak=kind)
        try:
            with open(self.alert_log, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  [{sev.upper():4}] [{kind}] {title} - {detail}\n")
        except OSError:
            pass

    def _expire_alerts(self, now: float) -> None:
        for key, a in list(self.alerts.items()):
            gone = False
            pid = a.get("pid")
            if pid is not None and a["ttl"] is None and pid not in self.meta:
                gone = True
            if a["ttl"] is not None and now - a["last"] > a["ttl"]:
                gone = True
            if gone:
                del self.alerts[key]
                self._event("resolved", "info", f"Cleared: {a['title']}", pid, aid=key)

    # ================================================================= fix offers
    def _proc_fixes(self, m: dict | None, end: bool = True) -> list:
        if not m:
            return []
        out = []
        exe = m.get("exe")
        if exe:
            out.append(fxm.fix("scan_file", f"Scan {os.path.basename(exe)} for malware",
                               "Your antivirus checks just this file. Nothing is changed unless it finds a threat.", "safe", False, path=exe))
            out.append(fxm.fix("vt_lookup", "Check it on VirusTotal",
                               "Opens VirusTotal in your browser with the file's SHA-256 fingerprint. The file itself never leaves this PC.",
                               "safe", False, path=exe))
        if end and m.get("safe") != "crit" and m.get("pid") != self.pid:
            out.append(fxm.fix("kill", f"End {m.get('fn') or m.get('name')} (PID {m.get('pid')})",
                               "Closes this one process. If it comes straight back, something keeps restarting it - RECORDS shows what.",
                               "careful", False, pid=m.get("pid"), ct=m.get("ct")))
        return out

    def _hog_fixes(self, pid: int, m: dict) -> list:
        out = [fxm.fix("priority", "Slow it down (low priority)",
                       "It keeps running, but gives way to whatever you are doing. Resets when it restarts.", "safe", False,
                       pid=pid, ct=m.get("ct"), level="below")]
        if m.get("safe") in ("ok", "hog") and pid != self.pid:
            out.append(fxm.fix("kill", "End it", "Closes it - save your work in it first.", "careful", False, pid=pid, ct=m.get("ct")))
        return out

    def _door(self, pid: int, proto: str, port: int, lip: str) -> tuple[str, list]:
        """(state, fix offers) for one listening socket - the door's state comes from the Fortress."""
        m = self.meta.get(pid) or {}
        name = m.get("name") or ""
        svcs = [x["n"] for x in m.get("svcs") or ()]
        st = self.fixer.fort.state(proto, port, name, m.get("exe"), svcs, exposure(lip))
        return st, fxm.port_fixes(proto, port, name, m.get("exe"), svcs, st)

    def _fortress_fix(self) -> list:
        if self.fixer.fort.s.get("on"):
            return []
        return [fxm.fix("fortress_on", "Turn Fortress on",
                        "Closes every open door to your network and the internet in one go. VPN apps, devices on your VPN and "
                        "your whitelist keep working; apps can still go online as normal.", "careful")]

    # ================================================================= process identity
    def _in_windows_dir(self, lname: str, lexe: str) -> bool:
        if lname == "explorer.exe":
            return lexe in (SYSROOT + "\\explorer.exe", SYSWOW + "explorer.exe")
        return lexe.startswith(SYS32) or lexe.startswith(SYSWOW) or lexe.startswith(SYSROOT + "\\winsxs\\")

    def _classify(self, lname: str, exe: str | None, vi: dict):
        co = (vi.get("CompanyName") or "").strip()
        fd = (vi.get("FileDescription") or "").strip()
        prod = (vi.get("ProductName") or "").strip()
        nm = fd or lname
        if not exe:
            return ("other", nm, "Protected process - Windows hides its details from non-admins. Run Full Sight as admin to identify it.", "unknown")
        low = exe.lower()
        col = co.lower()
        ms = "microsoft" in col
        if low.startswith(SYSROOT + "\\") and ms:
            return ("svc", nm, f"Windows component: {fd or lname}.", "sys")
        if "\\windowsapps\\" in low:
            return ("app", nm, f"Microsoft Store app{(' by ' + co) if co else ''}.", "ok")
        if ms:
            return ("app", nm, f"Microsoft software ({prod or fd or lname}).", "ok")
        if any(v in col for v in ("nvidia", "intel", "realtek", "advanced micro", "amd ", "logitech", "corsair", "razer")):
            return ("svc", nm, f"Hardware / driver helper by {co}.", "ok")
        where = ("Program Files" if "\\program files" in low else
                 "your user profile (AppData)" if "\\appdata\\" in low else os.path.dirname(exe))
        by = f" by {co}" if co else " - no publisher info in the file"
        return ("app" if co else "other", nm, f"{fd or 'Program'}{by}. Installed in {where}.", "ok")

    def _build_meta(self, r: tuple, first: bool) -> dict:
        pid, name = r[0], r[2]
        lname = name.lower()
        exe = winapi.process_image_path(pid) if pid > 4 else None
        vi: dict = {}
        if exe:
            vi = self.vinfo.get(exe)
            if vi is None:
                vi = self.vinfo[exe] = winapi.file_version_info(exe)
        user = cmd = argv = None
        if pid > 4:
            try:
                p = psutil.Process(pid)
                try:
                    user = p.username()
                except psutil.Error:
                    pass
                try:
                    argv = p.cmdline()
                    cmd = subprocess.list2cmdline(argv)[:2000]
                except (psutil.Error, OSError):
                    pass
            except psutil.Error:
                pass
        ent = kb.P.get("system idle process") if pid == 0 else kb.lookup(lname)
        if pid == self.pid:
            ent = ("dev", "Full Sight engine", "This dashboard's engine (Python). It watches everything else - lightly.", "ok")
        cat, fn, desc, safe = ent if ent else self._classify(lname, exe, vi)
        flags = []
        if lname in kb.SSH_TOOLS:
            flags.append("ssh")
        if lname in kb.REMOTE_ACCESS:
            flags.append("rat")
        if lname in kb.VPN_TOOLS:
            flags.append("vpn")
        if lname in kb.LOLBINS:
            flags.append("lol")
        if pid == self.pid:
            flags.append("self")
        susp = None
        lexe = (exe or "").lower()
        if lexe:
            if lname in kb.MASQUERADE and not self._in_windows_dir(lname, lexe):
                flags.append("masq")
            for part, sev, label in kb.SUSPICIOUS_DIRS:
                if part in lexe:
                    flags.append("susp")
                    susp = (sev, label)
                    break
        elif pid > 4:
            flags.append("nopath")
        if not user and r[5] == 0 and pid > 4:
            user = "SYSTEM / service (session 0)"
        m = {"pid": pid, "name": name, "ct": int(ft_to_epoch(r[7])), "exe": exe, "fn": fn, "d": desc, "cat": cat,
             "safe": safe, "co": vi.get("CompanyName"), "fd": vi.get("FileDescription"), "prod": vi.get("ProductName"),
             "user": user, "cmd": cmd, "flags": flags, "svc": [], "svcs": [], "role": kb.role(lname, argv, self.pnames.get(r[1]))}
        self._apply_svc(m, self.svc_by_pid.get(pid, []))
        if lname == "svchost.exe" and not m["svcs"]:
            self.svc_soon = True
        if "masq" in flags:
            self._alert(f"masq:{pid}:{m['ct']}", "high", f"Impostor? {name} is running from the wrong folder",
                        f"{name} should only run from {SYSROOT}\\System32, but this one runs from {exe}. Malware often borrows system names.",
                        "Inspect it, scan the file with Defender (right-click > Scan), and end it if you don't recognise it.", pid,
                        fixes=self._proc_fixes(m))
        if susp and susp[0] != "info":
            self._alert(f"susp:{pid}:{m['ct']}", susp[0], f"{name} is running from {susp[1]}",
                        f"Programs rarely run from {susp[1]}: {exe}", "Check what it is before trusting it. Scan it with Defender.", pid,
                        fixes=self._proc_fixes(m))
        if "rat" in flags:
            self._alert(f"rat:{lname}", "low", f"Remote-access tool running: {fn}",
                        f"{fn} lets someone control this PC remotely. Fine if YOU set it up - on a second-hand PC it may be a leftover.",
                        "If you don't use it, uninstall it (Settings > Apps).", pid,
                        fixes=[fxm.fix("kill_name", f"End every {name}", "Closes it now. It may come back at the next start-up until you uninstall it.",
                                       "careful", False, name=name),
                               fxm.fix("open", "Uninstall it (Settings > Apps)", "Opens Windows' app list - find it there and click Uninstall.",
                                       "safe", False, target="apps")])
        return m

    # ================================================================= services, by the process that hosts them
    def _apply_svc(self, m: dict, names: list) -> bool:
        """Attach the services a process hosts. A Service Host is named after the service it runs, so 76
        svchost.exe read as 76 different jobs (DNS Client, Windows Audio...) instead of 76 identical rows."""
        rich = []
        for n in names:
            i = self.svc_info.get(n.lower()) or {}
            s = self.svc_by_name.get(n.lower()) or {}
            rich.append({"n": n, "d": i.get("display") or s.get("display") or n, "acct": i.get("acct"), "grp": i.get("grp"),
                         "dll": i.get("dll"), "desc": i.get("desc"), "start": i.get("start"),
                         "st": winapi.SERVICE_STATES.get(s.get("state"), "?")})
        if rich == m.get("svcs"):
            return False
        m["svcs"] = rich
        m["svc"] = [x["d"] for x in rich]
        if m["name"].lower() == "svchost.exe":
            if rich:
                head = rich[0]
                m["fn"] = head["d"] + (f" +{len(rich) - 1} more" if len(rich) > 1 else "")
                acct = head.get("acct") or "?"
                parts = [f"Service Host running {' + '.join(m['svc'])}."]
                if len(rich) == 1 and head.get("desc"):
                    parts.append(head["desc"])
                parts.append(f"Runs as {acct} ({kb.ACCOUNT_NOTE.get(acct, 'a service account')}).")
                if head.get("grp"):
                    parts.append(f"Group: {head['grp']}{kb.group_note(head['grp'])}.")
                m["d"] = " ".join(parts)
            else:
                m["fn"] = "Service Host (between services)"
                m["d"] = ("A Service Host that isn't running a service right now - normal for a few seconds while a service starts or stops. "
                          "Full Sight only flags it if that lasts for minutes.")
        return True

    def _service_events(self, svcs: list) -> None:
        """Under the lock: log each service that started, stopped or came back with a new PID since the last look."""
        running = {s["name"]: s for s in svcs if s["state"] == 4}
        prev = self.svc_running
        self.svc_running = {n: {"display": s["display"], "pid": s["pid"]} for n, s in running.items()}
        if prev is None:
            return

        def nice(n: str, disp: str) -> str:
            return (self.svc_info.get(n.lower()) or {}).get("display") or disp or n

        started = [n for n in running if n not in prev]
        stopped = [n for n in prev if n not in running]
        respawned = [n for n in running if n in prev and prev[n]["pid"] and running[n]["pid"] != prev[n]["pid"]]
        for n in started[:10]:
            s = running[n]
            host = (self.meta.get(s["pid"]) or {}).get("name") or "?"
            where = (f"its own Service Host (PID {s['pid']})" if host.lower() == "svchost.exe" and len(self.svc_by_pid.get(s["pid"], [])) == 1
                     else f"{host} (PID {s['pid']})")
            self._event("svc", "info", f"Service started: {nice(n, s['display'])} [{n}] in {where}", s["pid"], svc=n)
        if len(started) > 10:
            self._event("svc", "info", f"+{len(started) - 10} more services started")
        for n in stopped[:10]:
            self._event("svc", "info", f"Service stopped: {nice(n, prev[n]['display'])} [{n}]", svc=n)
        if len(stopped) > 10:
            self._event("svc", "info", f"+{len(stopped) - 10} more services stopped")
        for n in respawned[:10]:
            self._event("svc", "info", f"Service restarted: {nice(n, running[n]['display'])} [{n}] is back as PID {running[n]['pid']}",
                        running[n]["pid"], svc=n)

    def _host_checks(self, now: float) -> None:
        """Malware loves Windows' own process names. The real ones always come from the same parent and folder,
        and a real Service Host always runs a registered service - so impostors stand out."""
        with self.lock:
            rows = {pid: v[0] for pid, v in self.rows.items()}
            exes = {pid: (m.get("exe"), "masq" in m.get("flags", ())) for pid, m in self.meta.items()}
        by_pid, info = self.svc_by_pid, self.svc_info
        count: collections.Counter = collections.Counter()
        groups: collections.Counter = collections.Counter()
        accts: collections.Counter = collections.Counter()
        hosts = hosted_n = single = genuine = suspect = ram = 0
        multi, odd_dll = [], []
        gcase: dict[str, str] = {}
        # A Service Host with no service is normal for seconds while one starts or stops (and some linger a while after).
        # Only flag it when it lasts: 3+ minutes old, empty on several checks in a row, and still empty on a fresh look.
        seen = set()
        for pid, r in rows.items():
            if r[2].lower() == "svchost.exe" and not by_pid.get(pid):
                seen.add((pid, r[7]))
                self.host_idle.setdefault((pid, r[7]), now)
        for k in [k for k in self.host_idle if k not in seen]:
            del self.host_idle[k]
        idle = {pid for (pid, st), t0 in self.host_idle.items() if now - t0 >= 45 and now - ft_to_epoch(st) > 180}
        if idle:
            idle -= {s["pid"] for s in winapi.enum_services() if s["pid"] and s["state"] != 1}
        verdict: dict[int, tuple] = {}
        for pid, r in rows.items():
            lname = r[2].lower()
            rule = HOST_PARENTS.get(lname)
            if pid <= 4 or (rule is None and lname not in ORPHAN_OK):
                continue
            if lname in SINGLETONS:
                count[lname] += 1
            par = rows.get(r[1])
            alive = par is not None and r[1] != pid and par[7] <= r[7]
            why = []
            if rule is not None:
                if not alive:
                    why.append(f"its parent (PID {r[1]}) no longer exists, yet the real one is started by {' or '.join(rule)}, which never exits")
                elif par[2].lower() not in rule:
                    why.append(f"it was started by {par[2]} (PID {r[1]}) - the real one is only ever started by {' or '.join(rule)}")
            elif alive and par[2].lower() != "smss.exe":
                why.append(f"it was started by {par[2]} (PID {r[1]}) - the real one is launched by Windows' session manager, which then exits")
            if lname == "svchost.exe":
                names = by_pid.get(pid, [])
                hosts += 1
                hosted_n += len(names)
                ram += r[9]
                single += len(names) == 1
                if names:
                    g = (info.get(names[0].lower()) or {}).get("grp") or "?"
                    groups[gcase.setdefault(g.lower(), g)] += 1  # 'netsvcs' and 'NetSvcs' are the same group
                if len(names) > 1:
                    multi.append([pid, (info.get(names[0].lower()) or {}).get("grp"), names])
                for n in names:
                    i = info.get(n.lower()) or {}
                    accts[i.get("acct") or "?"] += 1
                    dll = (i.get("dll") or "").lower()
                    if dll and not dll.startswith((SYS32, SYSWOW)):
                        odd_dll.append((pid, n, i.get("dll")))
                if not names and pid in idle:
                    why.append("it has run for over 3 minutes without hosting any Windows service (checked again just now)")
            exe, masq = exes.get(pid, (None, False))
            ok = not why and not masq and bool(exe)
            verdict[pid] = (ok, why)
            suspect += bool(why)
            genuine += ok and lname == "svchost.exe"
        with self.lock:
            for pid, (ok, why) in verdict.items():
                m = self.meta.get(pid)
                if not m:
                    continue
                fl = [f for f in m["flags"] if f not in ("genuine", "suspect")] + (["genuine"] if ok else ["suspect"] if why else [])
                if fl != m["flags"]:
                    m["flags"] = fl
                    self.meta_dirty.add(pid)
                if why:
                    r = rows[pid]
                    # wrong parent = high; only "idle for minutes" while its file and parent are the real ones = low (worth a look, rarely bad)
                    sev = ("high" if any("started by" in w or "parent" in w for w in why)
                           else "low" if why == ["it has run for over 3 minutes without hosting any Windows service (checked again just now)"] and exes.get(pid, (None, True))[0] and not exes[pid][1] else "med")
                    self._alert(f"host:{pid}:{int(ft_to_epoch(r[7]))}", sev,
                                f"Impostor? {r[2]} (PID {pid}) doesn't behave like the real one",
                                "The real one always passes these checks, but this one fails: " + "; ".join(why)
                                + ". Malware often hides behind Windows' own process names.",
                                "Check its file and parent in PROCESSES, scan the file with Defender, and end it if you can't explain it.",
                                pid, ttl=60, fixes=self._proc_fixes(m))
            for lname, c in count.items():
                if c > 1:
                    self._alert(f"dupe:{lname}", "high", f"{c} copies of {lname} are running",
                                f"Windows only ever runs one {lname}. The extras are impostors (unless you run Windows containers).",
                                "Compare each copy's file and parent in PROCESSES and scan the odd one with Defender.", ttl=60)
            for pid, n, d in odd_dll:
                self._alert(f"svcdll:{n.lower()}", "med", f"Service {n} loads code from outside Windows",
                            f"Service Host PID {pid} runs {n} from {d}. Windows keeps its own service code in System32; "
                            "a foreign DLL inside svchost is a known way to hide malware.",
                            "Check who made that file (right-click > Properties > Details) and scan it with Defender.", pid, ttl=600,
                            fixes=[fxm.fix("scan_file", f"Scan {os.path.basename(d)} for malware", "", "safe", False, path=d),
                                   fxm.fix("vt_lookup", "Check it on VirusTotal", "Only the file's fingerprint is looked up.", "safe", False, path=d)])
        self.slow["svchost"] = {"hosts": hosts, "services": hosted_n, "single": single, "multi": multi, "genuine": genuine,
                                "suspect": suspect, "groups": dict(groups.most_common()), "accounts": dict(accts.most_common()),
                                "ram": ram, "split_kb": self.split_kb}

    def _hog_tip(self, m: dict) -> str:
        n = (m.get("name") or "").lower()
        if n == "msmpeng.exe":
            return "Defender is scanning. Let it finish, or schedule full scans for when you're away from the PC."
        if m.get("safe") == "hog":
            return "Known resource hog - safe to BANISH (end) it, or SLOW it to low priority."
        if m.get("cat") == "web":
            return "Close tabs you don't need - every tab is its own process."
        if m.get("safe") in ("crit", "sys"):
            return "It's part of Windows - find what's driving it (updates, indexing, a driver) instead of killing it."
        return "SLOW it (low priority) so it stops fighting your foreground apps, or BANISH it if you don't need it."

    # ================================================================= the tick
    def tick(self) -> None:
        now = time.time()
        pc = time.perf_counter()
        snap = self.snapper.snapshot()
        dt = (pc - self.last_t) if self.last_t else 0.0
        self.last_t = pc
        first = not self.first_done
        self.fixer.fort.refresh()
        with self.lock:
            nthr, nhnd = self._tick_procs(snap, now, dt, first)
            self.booster.tick(now, self.meta, self.hog, self.admin, self.rows)
            conns, listen, port_pid, ltcp, ludp = self._tick_net(now, first)
            sysd = self._tick_sys(now, dt, nthr, nhnd)
            if not first:
                top = heapq.nlargest(5, ((c, pid) for pid, (_r, c, _io) in self.rows.items() if pid and c >= 1))
                self.records.on_cpu(now, sysd["cpu"], sysd["mem"][3], [(self._plabel(pid), round(c, 1)) for c, pid in top])
            pkt = self._tick_radar(dt, port_pid, ltcp, ludp, now)
            lat = self.lat.summary()
            self._latency_alerts(lat)
            self._expire_alerts(now)
            pidnet = pkt.pop("pid") if pkt else {}
            procs = []
            for pid, (r, cpu, io) in self.rows.items():
                n = pidnet.get(pid)
                procs.append([pid, r[1], r[2], round(cpu, 2), r[9], r[11], r[3], r[4], int(io), int(ft_to_epoch(r[7])),
                              r[6], r[5], n[0] if n else 0, n[1] if n else 0])
            new_meta = {pid: self.meta[pid] for pid in self.meta_dirty if pid in self.meta}
            self.meta_dirty.clear()
            for pid in [p for p, v in self.prio_set.items()
                        if p not in self.meta or abs(int(self.meta[p]["ct"]) - int(v["ct"])) > 1]:
                del self.prio_set[pid]  # closed: Windows starts it at its usual priority next time
            prio = {pid: [v["level"], v["was"]] for pid, v in self.prio_set.items()}
            if first:
                self._event("info", "info", f"Full Sight online - watching {len(procs)} processes, {len(conns)} connections, "
                            f"{sum(1 for l in listen if l[1] == 'T')} open TCP ports. Mode: {'ADMIN (full sight)' if self.admin else 'LIMITED (not admin)'}")
            payload = {
                "type": "tick", "seq": self.seq, "t": round(now, 2), "dt": round(dt, 3), "mode": self.mode,
                "tickms": round(self.tick_ms, 1), "sys": sysd, "procs": procs, "meta": new_meta, "conns": conns,
                "listen": listen, "ev": self.new_events, "alerts": list(self.alerts.values()), "lat": lat,
                "pkt": pkt, "radar": self.radar.state(), "slowv": self.slow_version, "fort": self.fixer.fort.brief(),
                "snz": sum(1 for z in self.snoozed.values() if z.get("until", 0) > now),
                "guard": self._guard_view(now), "prio": prio,
            }
            self.new_events = []
            data = json.dumps(payload, separators=(",", ":"), default=str)
        self.last_data = data
        self.seq += 1
        self.first_done = True
        self._publish("tick", data)

    def _tick_procs(self, snap: list, now: float, dt: float, first: bool) -> tuple[int, int]:
        denom = dt * 1e7 * self.ncpu if dt > 0 else 0.0
        prev = self.prev
        newprev: dict[int, tuple] = {}
        rows: dict[int, tuple] = {}
        born = []
        nthr = nhnd = 0
        self.pnames = {r[0]: r[2] for r in snap}
        for r in snap:
            pid = r[0]
            ct = r[7]
            io = r[12] + r[13] + r[14]
            nthr += r[3]
            nhnd += r[4]
            pv = prev.get(pid)
            if pv is not None and pv[0] == ct:
                cpu = (r[8] - pv[1]) / denom * 100.0 if denom else 0.0
                cpu = 0.0 if cpu < 0 else (100.0 if cpu > 100 else cpu)
                io_rate = (io - pv[2]) / dt if dt > 0 else 0.0
                if io_rate < 0:
                    io_rate = 0.0
            else:
                cpu = 0.0
                io_rate = 0.0
                born.append(r)
            newprev[pid] = (ct, r[8], io)
            rows[pid] = (r, cpu, io_rate)
        # exits first (a reused PID is both an exit and a birth)
        exits = []
        for pid, pv in prev.items():
            nv = newprev.get(pid)
            if nv is None or nv[0] != pv[0]:
                m = self.meta.get(pid)
                if m and not first:
                    exits.append((m, now - m["ct"] if m.get("ct") else 0))
                if nv is None:
                    self.meta.pop(pid, None)
                    self.hog.pop(pid, None)
                    self.hog_cool.pop(pid, None)
        if exits:
            long_lived = [(m, life) for m, life in exits if life >= 10]
            for m, life in long_lived[:8]:
                ro = m.get("role")
                self._event("exit", "info", f"{m.get('fn') or m['name']}{f' ({ro})' if ro else ''} exited after {fmt_dur(life)}",
                            m["pid"], name=m["name"])
            extra = len(exits) - min(len(long_lived), 8)
            if extra >= 3:
                self._event("exit", "info", f"+{extra} short-lived processes came and went")
        for r in born:
            self.meta[r[0]] = self._build_meta(r, first)
            self.meta_dirty.add(r[0])
        if first:  # this session began when its winlogon did (with Fast Startup the kernel boot can be days older)
            wl = [m["ct"] for m in self.meta.values() if m["name"].lower() == "winlogon.exe" and m.get("ct")]
            self.records.session_start(max(wl) if wl else self.boot)
        if born:
            ppids = {r[0]: r[1] for r in snap}
            for r in born:
                ours = r[1] == self.pid or ppids.get(r[1]) == self.pid  # Full Sight's own helpers (reg, schtasks, wevtutil...)
                msg = self.records.on_proc(self.meta[r[0]], r[1], self.pnames.get(r[1]), ours, first)
                if msg:
                    self._event("respawn", "low", msg, r[0], name=r[2])
        if not first and born:
            shown = [r for r in born if r[2].lower() != "svchost.exe"]  # a new Service Host is announced by the service it runs
            for r in shown[:8]:
                m = self.meta.get(r[0], {})
                ro = m.get("role")
                self._event("spawn", "info", f"{m.get('fn') or r[2]}{f' ({ro})' if ro else ''} started", r[0], name=r[2])
            if len(shown) > 8:
                self._event("spawn", "info", f"+{len(shown) - 8} more processes started")
        self.prev = newprev
        self.rows = rows
        if dt > 0:
            alpha = 1 - math.exp(-dt / 20.0)
            for pid, (r, cpu, _io) in rows.items():
                if pid == 0:
                    continue
                e = self.hog.get(pid, cpu)
                e += alpha * (cpu - e)
                self.hog[pid] = e
                if e > 22:
                    key = f"hog:{pid}"
                    if key in self.alerts:
                        self.alerts[key]["last"] = now
                    elif now - self.hog_cool.get(pid, 0) > 600:
                        self.hog_cool[pid] = now
                        m = self.meta.get(pid, {})
                        nm = m.get("fn") or r[2]
                        self._alert(key, "low", f"{nm} is hogging the CPU",
                                    f"{r[2]} (PID {pid}) has averaged {e:.0f}% of your whole CPU for about a minute.",
                                    self._hog_tip(m), pid=pid, kind="perf", ttl=60, fixes=self._hog_fixes(pid, m))
        return nthr, nhnd

    def _proc_label(self, pid: int) -> str:
        m = self.meta.get(pid)
        if not m:
            return f"PID {pid}"
        return m["name"]

    def _host_label(self, ip: str) -> str:
        return self.dns.lookup(ip) or {"lo": "this PC", "lan": "your network", "vpn": "VPN", "net": "internet"}[ip_scope(ip)]

    def _tick_net(self, now: float, first: bool):
        try:
            raw = psutil.net_connections("inet")
        except (psutil.Error, OSError):
            raw = []
        listen = []
        lt: dict[int, set] = {}
        lu: set[int] = set()
        port_pid: dict[tuple, int] = {}
        tcp = []
        for c in raw:
            la = c.laddr
            if not la:
                continue
            lip, lport = la[0], la[1]
            pid = c.pid or 0
            if c.type == socket.SOCK_STREAM:
                if c.status == "LISTEN":
                    listen.append([pid, "T", lip, lport, exposure(lip)])
                    lt.setdefault(lport, set()).add(pid)
                    port_pid[(6, lport)] = pid
                    continue
                ra = c.raddr
                if not ra:
                    continue
                tcp.append((pid, lip, lport, ra[0], ra[1], c.status))
                if pid:
                    port_pid[(6, lport)] = pid
            else:
                listen.append([pid, "U", lip, lport, exposure(lip)])
                lu.add(lport)
                if pid:
                    port_pid[(17, lport)] = pid
        fort = self.fixer.fort
        for l in listen:  # [pid, proto, ip, port, exposure, door state]
            m = self.meta.get(l[0]) or {}
            l.append(fort.state(l[1], l[3], m.get("name") or "", m.get("exe"), [x["n"] for x in m.get("svcs") or ()], l[4]))
        conns = []
        keys: dict = {}
        prev_keys = self.conn_keys or {}
        new_out = []
        new_in = []
        for pid, lip, lport, rip, rport, status in tcp:
            scope = ip_scope(rip)
            owners = lt.get(lport)
            inbound = bool(owners) and (pid in owners or pid == 0 or 0 in owners)
            d = "in" if inbound else "out"
            host = None if scope == "lo" else self.dns.lookup(rip)
            conns.append([pid, lip, lport, rip, rport, status, d, scope, host])
            if status == "ESTABLISHED" and pid:
                k = (pid, lport, rip, rport)
                keys[k] = prev_keys.get(k, now)
                if self.conn_keys is not None and k not in self.conn_keys and scope != "lo":
                    (new_in if inbound else new_out).append((pid, lport, rip, rport, scope, host))
        self.conn_keys = keys

        # ---- outbound connection events (deduped per process+host for 2 min)
        shown = 0
        for pid, lport, rip, rport, scope, host in new_out:
            k = (pid, rip)
            if now - self.announced.get(k, 0) < 120:
                continue
            self.announced[k] = now
            if shown >= 8:
                continue
            shown += 1
            svc = kb.port_info(rport)
            self._event("conn", "info", f"{self._proc_label(pid)} -> {host or rip}:{rport}" + (f" ({svc[0]})" if svc else ""),
                        pid, ip=rip, scope=scope)
            m = self.meta.get(pid, {})
            if "lol" in m.get("flags", ()) and scope == "net":
                self._alert(f"lol:{pid}", "med", f"{m.get('name')} is talking to the internet",
                            f"{m.get('name')} (PID {pid}) connected to {host or rip}:{rport}. Scripting tools phoning out is a classic malware move - "
                            f"but it's normal if you just ran a script or installer.", "Inspect its command line. If you didn't start it, end it and run a Defender scan.", pid, ttl=900,
                            fixes=self._proc_fixes(m))
        if len(self.announced) > 5000:
            cutoff = now - 300
            self.announced = {k: t for k, t in self.announced.items() if t > cutoff}

        # ---- inbound connections: someone connected TO this PC
        for pid, lport, rip, rport, scope, host in new_in:
            name = self._proc_label(pid)
            svc = kb.port_info(lport)
            label = svc[0] if svc else f"port {lport}"
            lname = name.lower()
            ho = kb.hands_off(lname, self.meta.get(pid, {}).get("exe"))
            sev = "info" if ho else "med" if scope == "net" else "low"
            self._event("inbound", sev, f"INBOUND {host or rip} -> {name} on {label}", pid, ip=rip, scope=scope)
            if lname in kb.P2P_APPS or ho:
                continue
            if lport == 22 or lname == "sshd.exe":
                self._alert(f"ssh-in:{rip}", "high", f"SSH login from {rip}", f"{host or rip} opened an SSH session to this PC (port {lport}).",
                            "If that wasn't you, stop the OpenSSH Server service and check administrators_authorized_keys.", pid, ttl=1800,
                            fixes=[fxm.fix("svc_start", "Stop the SSH server", "Ends SSH logins into this PC. It stays installed - start it again any time.",
                                           "safe", name="sshd", start="manual"),
                                   fxm.fix("fw_block", "Block port 22 from your network", "Only devices on your VPN can still reach SSH.",
                                           "safe", kind="port", proto="T", port=22, label="SSH")])
            elif lport in (3389, 5900):
                self._alert(f"rdp-in:{rip}", "high", f"{label} connection from {rip}", f"{host or rip} is connected to {label} on this PC.",
                            "If that wasn't you, disconnect the network cable and disable remote access.", pid, ttl=1800,
                            fixes=([fxm.fix("reg_set", "Turn Remote Desktop off", "Nobody can RDP into this PC.", key="rdp_deny", value=1)]
                                   if lport == 3389 else [])
                            + [fxm.fix("fw_block", f"Block port {lport} from your network", "", "safe", kind="port", proto="T", port=lport, label=label)])
            elif scope == "net":
                self._alert(f"in:{rip}:{lport}", "med", f"Inbound connection from the internet to {name}",
                            f"{host or rip} connected to {name} on {label}.", "Make sure you expect this app to accept connections from the internet.", pid, ttl=900,
                            fixes=self._door(pid, "T", lport, "0.0.0.0")[1])

        # ---- listening ports opened / closed
        lkeys = {(l[0], l[1], l[2], l[3]) for l in listen}
        if self.listen_keys is not None and not first:
            for pid, proto, lip, lport in lkeys - self.listen_keys:
                exp = exposure(lip)
                name = self._proc_label(pid)
                if proto == "U" and (lport >= 49152 or exp == "local"):
                    continue
                svc = kb.port_info(lport)
                where = {"all": "ALL network interfaces", "local": "this PC only", "ip": lip}[exp]
                trusted = kb.hands_off(name, self.meta.get(pid, {}).get("exe"))
                self._event("listen", "low" if exp != "local" and not trusted else "info",
                            f"{name} opened {'TCP' if proto == 'T' else 'UDP'} port {lport}" + (f" ({svc[0]})" if svc else "") + f" on {where}"
                            + (" - whitelisted" if trusted else ""), pid, port=lport)
                if trusted:
                    continue
                m = self.meta.get(pid, {})
                guarding = fort.s.get("on") and fort.s.get("auto") and self.admin
                if exp != "local":
                    fort.auto_block({"proto": proto, "port": lport, "name": m.get("name") or name, "exe": m.get("exe"),
                                     "svcs": [x["n"] for x in m.get("svcs") or ()], "exp": exp, "label": m.get("fn") or name})
                if proto == "T" and exp != "local" and lport not in kb.WINDOWS_DEFAULT and lport not in kb.WINDOWS_RPC_RANGE and not guarding:
                    if m.get("safe") not in ("crit", "sys") and lport not in RISKY_PORTS:
                        self._alert(f"newport:{lport}", "low", f"New open port {lport} ({name})",
                                    f"{name} is now accepting connections on port {lport} from your network.",
                                    "Fine for games, dev servers and sharing apps. If you don't know why, inspect it.", pid, ttl=600,
                                    fixes=self._door(pid, proto, lport, lip)[1])
            for pid, proto, lip, lport in self.listen_keys - lkeys:
                if proto != "T":
                    continue
                name = self.meta.get(pid, {}).get("name", f"PID {pid}")
                self._event("unlisten", "info", f"Port {lport} closed ({name})", pid, port=lport)
        self.listen_keys = lkeys
        for pid, proto, lip, lport, exp, door in listen:
            if proto == "T" and exp != "local" and lport in RISKY_PORTS:
                name = self._proc_label(pid)
                if kb.hands_off(name, self.meta.get(pid, {}).get("exe")) or door in ("ho", "wl", "blk"):  # whitelisted, or already shut by Full Sight
                    continue
                fixes = self._door(pid, proto, lport, lip)[1]
                if name.lower() == "lms.exe":
                    self._alert(f"risky:{lport}", "low", f"Intel management service listens on port {lport}",
                                f"Intel's Local Manageability Service (LMS.exe) accepts connections on {lip}:{lport} (Intel AMT). "
                                "Most home PCs don't have AMT/vPro set up, so it's usually harmless - but nothing on a home PC needs it open.",
                                "services.msc > 'Intel(R) Management and Security Application Local Management Service' > Disabled.", pid, ttl=60,
                                fixes=fixes)
                    continue
                self._alert(f"risky:{lport}", "med", f"{RISKY_PORTS[lport]} port {lport} is open to your network",
                            f"{name} listens on {lip}:{lport}. {kb.port_info(lport)[1] if kb.port_info(lport) else ''}",
                            "If you don't use it, stop the program/service. The firewall decides whether outsiders can reach it.", pid, ttl=60,
                            fixes=fixes)
        self.last_conns = conns
        self.last_listen = listen
        self.last_port_pid = port_pid
        return conns, listen, port_pid, frozenset(lt), frozenset(lu)

    def _tick_sys(self, now: float, dt: float, nthr: int, nhnd: int) -> dict:
        cores = psutil.cpu_percent(percpu=True)
        cpu = sum(cores) / len(cores) if cores else 0.0
        try:
            ctp = psutil.cpu_times_percent()
            irq, dpc = getattr(ctp, "interrupt", 0.0), getattr(ctp, "dpc", 0.0)
        except Exception:
            irq = dpc = 0.0
        vm = psutil.virtual_memory()
        try:
            sw = psutil.swap_memory()
        except Exception:
            sw = None
        try:
            dio = psutil.disk_io_counters()
        except Exception:
            dio = None
        try:
            nio = psutil.net_io_counters(pernic=True)
        except Exception:
            nio = {}
        try:
            st = psutil.cpu_stats()
        except Exception:
            st = None
        try:
            fq = psutil.cpu_freq()
        except Exception:
            fq = None
        dr = dw = rx = tx = 0.0
        ctx = ints = sysc = 0
        nics = []
        if dt > 0:
            if dio is not None and self.disk_prev is not None:
                dr = max(0, dio.read_bytes - self.disk_prev.read_bytes) / dt
                dw = max(0, dio.write_bytes - self.disk_prev.write_bytes) / dt
            if self.net_prev:
                for name, c in nio.items():
                    if "loopback" in name.lower():
                        continue
                    p = self.net_prev.get(name)
                    if p is None:
                        continue
                    r_ = max(0, c.bytes_recv - p.bytes_recv) / dt
                    t_ = max(0, c.bytes_sent - p.bytes_sent) / dt
                    rx += r_
                    tx += t_
                    nics.append([name, round(r_), round(t_)])
            if st is not None and self.stat_prev is not None:
                ctx = round(max(0, st.ctx_switches - self.stat_prev.ctx_switches) / dt)
                ints = round(max(0, st.interrupts - self.stat_prev.interrupts) / dt)
                sysc = round(max(0, st.syscalls - self.stat_prev.syscalls) / dt)
        self.disk_prev, self.net_prev, self.stat_prev = dio, nio, st
        if vm.percent >= 90:
            self._alert("ram", "med", "RAM is almost full",
                        f"{vm.percent:.0f}% of your RAM is in use - Windows starts swapping to disk, which makes everything crawl.",
                        "Close heavy apps (browsers with lots of tabs are the usual suspects).", kind="perf", ttl=30,
                        fixes=[fxm.fix("ui", "Show what's using the RAM", "", "safe", False, tab="procs", sort="ram")])
        elif vm.percent >= 85 and "ram" in self.alerts:
            self.alerts["ram"]["last"] = now
        h = self.hist
        h["t"].append(round(now, 1))
        h["cpu"].append(round(cpu, 1))
        h["ram"].append(round(vm.percent, 1))
        h["rx"].append(round(rx))
        h["tx"].append(round(tx))
        h["dr"].append(round(dr))
        h["dw"].append(round(dw))
        me = self.rows.get(self.pid)
        idle = self.rows.get(0)
        return {
            "cpu": round(cpu, 1), "cores": [round(c) for c in cores], "irq": round(irq, 1), "dpc": round(dpc, 1),
            "freq": [round(fq.current), round(fq.max)] if fq else None, "ctx": ctx, "ints": ints, "sysc": sysc,
            "mem": [vm.total, vm.used, vm.available, round(vm.percent, 1)],
            "swap": [sw.total, sw.used, round(sw.percent, 1)] if sw else None,
            "disk": [round(dr), round(dw)], "net": [round(rx), round(tx)], "nics": nics,
            "nproc": len(self.rows), "nthr": nthr, "nhnd": nhnd, "up": round(now - self.boot),
            "self": [round(me[1], 2), me[0][9]] if me else None, "idle": round(idle[1], 1) if idle else None,
        }

    def _tick_radar(self, dt: float, port_pid: dict, ltcp: frozenset, ludp: frozenset, now: float) -> dict | None:
        if self.radar_wanted and self.admin and not self.radar.running and self.radar.status not in ("error",):
            self.radar.start()
        pkt = self.radar.collect(dt or self.interval, port_pid, ltcp, ludp)
        if not pkt:
            return None
        probes = self.lat.probe_ips
        for out, ip, typ in pkt["icmp"]:
            if ip in probes or out:
                continue
            if typ == 8 and now - self.icmp_seen.get(ip, 0) > 30:
                self.icmp_seen[ip] = now
                sc = ip_scope(ip)
                self._event("ping", "low" if sc == "net" else "info", f"PING from {ip} ({self._host_label(ip)})", ip=ip, scope=sc)
        for rip, n, ports in pkt["scans"]:
            sc = ip_scope(rip)
            self._alert(f"scan:{rip}", "high" if sc == "net" else "med", f"Port scan from {rip}",
                        f"{rip} ({self._host_label(rip)}) knocked on {n} closed ports within 10 s (e.g. {', '.join(map(str, ports[:6]))}). Something is probing this PC.",
                        "If it's a device on your own network you don't know, find it in your router's client list. Keep the firewall on.", ttl=600,
                        fixes=self._fortress_fix())
        if pkt.pop("silent", False):
            self.radar.err = "No packets seen yet - Windows Firewall may be blocking Python's raw capture. Allow python.exe through the firewall."
        elif self.radar.err.startswith("No packets"):
            self.radar.err = ""
        pkt["remotes"] = [[ip, i, o, self.dns.lookup(ip) if ip_scope(ip) != "lo" else None, ip_scope(ip)] for ip, i, o in pkt["remotes"]]
        pkt["flows"] = [f + [self.dns.lookup(f[2]) if ip_scope(f[2]) != "lo" else None, ip_scope(f[2])] for f in pkt.get("flows", ())]
        return pkt

    def _latency_alerts(self, lat: list) -> None:
        router = next((t for t in lat if t[0] == "Router"), None)
        inet = [t for t in lat if t[0] != "Router"]
        samples = len(self.lat.targets[0]["hist"]) if self.lat.targets else 0
        if samples < 5:
            return
        if router and router[3] >= 50:
            self._alert("net:router", "med", "Your router isn't answering pings", f"{router[3]}% of pings to {router[1]} are lost.",
                        "Check the cable / Wi-Fi signal, or restart the router.", kind="net", ttl=20)
        if inet and all(t[3] >= 50 for t in inet):
            self._alert("net:down", "med", "Internet looks down", "Pings to Cloudflare and Google are failing.",
                        "Check your router / ISP. If the router answers but the internet doesn't, the problem is upstream.", kind="net", ttl=20)
        elif inet and all((t[4] or 0) > 250 for t in inet):
            self._alert("net:slow", "low", "High internet latency", f"Average ping is {inet[0][4]} ms.",
                        "Something may be saturating your connection (downloads, updates, streaming) - check Top Talkers.", kind="net", ttl=20)

    # ================================================================= slow sweeps
    def _slow_loop(self) -> None:
        winapi.step_back()
        last = collections.defaultdict(float)
        for _ in range(100):  # the host checks need the first process snapshot
            if self.first_done:
                break
            time.sleep(0.1)
        while self.running:
            force = self.req_rescan.is_set()
            self.req_rescan.clear()
            now = time.time()
            changed = False
            try:
                if force or self.svc_soon or now - last["svc"] >= 15:
                    last["svc"] = now
                    self.svc_soon = False
                    if force or now - last["svcinfo"] >= 600:
                        last["svcinfo"] = now
                        self.svc_info = {}
                    svcs = winapi.enum_services()
                    by_pid: dict[int, list] = {}
                    by_name: dict[str, dict] = {}
                    for s in svcs:
                        by_name[s["name"].lower()] = s
                        if s["pid"] and s["state"] != 1:
                            by_pid.setdefault(s["pid"], []).append(s["name"])
                    info = self.svc_info
                    for names_ in by_pid.values():
                        for n in names_:
                            if n.lower() not in info:
                                info[n.lower()] = sweep.service_detail(n, by_name[n.lower()]["display"])
                    with self.lock:
                        self.svc_by_name = by_name
                        self.svc_by_pid = by_pid
                        for pid, m in self.meta.items():
                            if self._apply_svc(m, by_pid.get(pid, [])):
                                self.meta_dirty.add(pid)
                        self._service_events(svcs)
                    self.slow["services_running"] = sum(1 for s in svcs if s["state"] == 4)
                    self.slow["services_total"] = len(svcs)
                    self.slow["watched"] = sweep.watched_services(by_name)
                    self._host_checks(now)
                    changed = True
                if force or now - last["nic"] >= 20:
                    last["nic"] = now
                    self.slow["nics"] = sweep.nics()
                    self.slow["disks"] = sweep.disks()
                    changed = True
                if force or now - last["ssh"] >= 20:
                    last["ssh"] = now
                    self.slow["ssh"] = sweep.ssh_inventory()
                    changed = True
                if force or now - last["acct"] >= 300:
                    last["acct"] = now
                    self.slow["accounts"] = winapi.local_accounts()
                    changed = True
                if force or now - last["posture"] >= 30:
                    last["posture"] = now
                    with self.lock:
                        names = {m["name"].lower() for m in self.meta.values()}
                        listen = list(self.last_listen)
                    checks = sweep.posture(self.svc_by_name, names, listen, self.slow["accounts"])
                    for c in checks:
                        c["fixes"] = fxm.posture_fixes(c, self.slow["accounts"], listen)
                    self.slow["posture"] = checks
                    changed = True
                    self._posture_alerts()
                if force or now - last["auto"] >= 300:
                    last["auto"] = now
                    runs = sweep.autoruns()
                    for a in runs:
                        a["fixes"] = ([fxm.fix("startup_toggle", "Stop it starting with Windows" if a["enabled"] else "Let it start with Windows again",
                                               "Same switch as Task Manager > Startup. Undo flips it back.", "safe",
                                               where=a["where"], name=a["name"], enable=not a["enabled"])]
                                      if a["where"] in fxm.STARTUP_WHERE else [])
                    self.slow["autoruns"] = runs
                    self.slow["tp_services"] = sweep.third_party_services(self.svc_by_name)
                    changed = True
                    self._persistence_alerts()
                if force or now - last["tasks"] >= 900:
                    last["tasks"] = now
                    tasks = sweep.scheduled_tasks()
                    if tasks is not None:
                        for t in tasks:
                            off = "disabled" in t.get("state", "").lower()
                            t["fixes"] = [fxm.fix("task_toggle", "Enable this task again" if off else "Disable this task",
                                                  "A backup of the task is saved first. Undo flips it back.", "safe", name=t["name"], enable=off)]
                        self.slow["tasks"] = tasks
                        changed = True
                        self._persistence_alerts()
                if force or now - last["fort"] >= 60:  # Fortress on: close doors that opened while nobody watched
                    last["fort"] = now
                    self.fixer.fort.sweep(self.exposures())
                if now - last["report"] >= 60:  # THEN AND NOW: the first measurement once, then one a day
                    last["report"] = now
                    if not self.report.d.get("first"):
                        self.doctor.refresh()  # the first measurement waits for the PC doctor's answers
                        if self.slow_version > 0 and self.doctor.t and now - self.t_start > 120:
                            self.report.ensure_first()
                    else:
                        self.report.daily()
                if now - last["stream"] >= 600:  # BACK UP BY ITSELF (off until you turn it on)
                    last["stream"] = now
                    for res in self.streamkit.auto_tick():
                        if res.get("ok"):
                            with self.lock:
                                self._event("fix", "info", res["msg"])
            except Exception:
                traceback.print_exc()
            if changed:
                self.slow_version += 1
            self.req_rescan.wait(5)

    def _posture_alerts(self) -> None:
        sev_bad = {"firewall": "high", "ifeo": "high", "winlogon": "high", "uac": "high", "defender": "high"}
        with self.lock:
            for c in self.slow.get("posture", []):
                if c["state"] == "bad":
                    self._alert(f"pos:{c['id']}", sev_bad.get(c["id"], "med"), c["label"] + ": " + c["detail"].split(" - ")[0],
                                c["detail"], c.get("fix", ""), ttl=120, fixes=c.get("fixes"))
                elif c["state"] == "warn" and c["id"] not in ("dns", "hosts"):
                    self._alert(f"pos:{c['id']}", "low", c["label"] + ": " + c["detail"].split(" - ")[0], c["detail"], c.get("fix", ""), ttl=120,
                                fixes=c.get("fixes"))

    def _persistence_alerts(self) -> None:
        bad = {"odd-folder", "encoded", "hidden", "script-launcher"}
        with self.lock:
            for a in self.slow.get("autoruns", []):
                f = bad.intersection(a.get("flags", []))
                if f and a.get("enabled"):
                    self._alert(f"auto:{a['where']}:{a['name']}", "med", f"Suspicious startup entry: {a['name']}",
                                f"Starts with Windows from {a['where']}: {a['cmd'][:160]} ({', '.join(sorted(f))})",
                                "Disable it in Task Manager > Startup, then investigate the file.", ttl=900, fixes=a.get("fixes"))
            for t in self.slow.get("tasks") or []:
                f = bad.intersection(t.get("flags", []))
                if f and "disabled" not in t.get("state", "").lower():
                    self._alert(f"task:{t['name']}", "med", f"Suspicious scheduled task: {t['name']}",
                                f"Runs: {t['run'][:160]} ({', '.join(sorted(f))})", "Open Task Scheduler and disable it if you don't know it.", ttl=1800,
                                fixes=t.get("fixes"))

    # ================================================================= API helpers
    def hello(self) -> str:
        with self.lock:
            d = {
                "type": "hello", "app": "Full Sight", "version": VERSION,
                "host": dict(self.machine, admin=self.admin, ncpu=self.ncpu, ncores=self.ncores, boot=self.boot,
                             pid=self.pid, gateway=self.lat.gateway, ip=winapi.primary_ipv4(),
                             ram=psutil.virtual_memory().total),
                "cats": kb.CATEGORIES, "safety": kb.SAFETY, "boss": kb.BOSS_TITLES,
                "ports": {str(k): v for k, v in kb.PORTS.items()},
                "meta": self.meta, "events": list(self.events), "alerts": list(self.alerts.values()),
                "hist": {k: list(v) for k, v in self.hist.items()}, "mode": self.mode, "modes": MODES,
                "radar": self.radar.state(), "slowv": self.slow_version,
                "fixops": {k: v[1] for k, v in fxm.OPS.items()},  # fix name -> needs admin
            }
            return json.dumps(d, separators=(",", ":"), default=str)

    def slow_payload(self) -> str:
        return json.dumps(dict(self.slow, v=self.slow_version), separators=(",", ":"), default=str)

    def meta_for(self, pids: list[int]) -> str:
        with self.lock:
            return json.dumps({p: self.meta[p] for p in pids if p in self.meta}, separators=(",", ":"), default=str)

    def proc_detail(self, pid: int) -> dict:
        with self.lock:
            m = self.meta.get(pid)
            row = self.rows.get(pid)
            rows = dict(self.rows)
            conns = [c for c in self.last_conns if c[0] == pid]
            listen = [l for l in self.last_listen if l[0] == pid]
        if not m:
            return {"pid": pid, "gone": True}
        out: dict = {"pid": pid, "meta": m, "conns": conns, "listen": listen}
        chain = []
        cur = row
        seen = {pid}
        while cur is not None and len(chain) < 10:
            ppid = cur[0][1]
            par = rows.get(ppid)
            if par is None or ppid in seen or par[0][7] > cur[0][7]:
                if ppid and ppid not in seen:
                    chain.append([ppid, "(exited)", None])
                break
            seen.add(ppid)
            pm = self.meta.get(ppid, {})
            chain.append([ppid, par[0][2], pm.get("fn")])
            cur = par
        out["parents"] = chain
        if row is not None:
            ct = row[0][7]
            out["children"] = [[p, r[0][2], round(r[1], 1)] for p, r in rows.items() if r[0][1] == pid and r[0][7] >= ct and p != pid][:200]
        try:
            p = psutil.Process(pid)
            with p.oneshot():
                try:
                    out["cwd"] = p.cwd()
                except (psutil.Error, OSError):
                    pass
                try:
                    out["nice"] = int(p.nice())
                except (psutil.Error, OSError):
                    pass
                try:
                    out["cmd"] = subprocess.list2cmdline(p.cmdline())[:4000]
                except (psutil.Error, OSError):
                    pass
        except psutil.Error:
            pass
        return out

    # ================================================================= doors, fixes, Fortress
    def exposures(self) -> list[dict]:
        """Every listening socket as a 'door': what it is, who owns it, and its Fortress state."""
        out, seen = [], set()
        with self.lock:
            for row in self.last_listen:
                pid, proto, lip, port, exp = row[:5]
                k = (pid, proto, port, exp)
                if k in seen:
                    continue
                seen.add(k)
                m = self.meta.get(pid) or {}
                info = kb.port_info(port)
                out.append({"pid": pid, "proto": proto, "port": port, "lip": lip, "exp": exp,
                            "name": m.get("name") or f"PID {pid}", "fn": m.get("fn"), "exe": m.get("exe"),
                            "svcs": [x["n"] for x in m.get("svcs") or ()], "label": m.get("fn") or m.get("name") or "",
                            "state": row[5] if len(row) > 5 else None, "svc": info[0] if info else None})
        return out

    def door_detail(self, proto: str, port: int, pid: int = 0) -> dict:
        with self.lock:
            row = next((l for l in self.last_listen if l[1] == proto and l[3] == port and (not pid or l[0] == pid)), None)
            if row is None:
                return {"gone": True, "fixes": []}
            st, fixes = self._door(row[0], row[1], row[3], row[2])
            m = self.meta.get(row[0]) or {}
            info = kb.port_info(port)
        return {"pid": row[0], "proto": proto, "port": port, "lip": row[2], "exp": row[4], "state": st, "fixes": fixes,
                "name": m.get("name"), "fn": m.get("fn"), "d": m.get("d"), "svc": info, "svcs": m.get("svc") or []}

    def act_fix(self, op: str, args, aid: str | None = None) -> dict:
        """One click on a fix button (always after the dashboard asked you to confirm it)."""
        args = args if isinstance(args, dict) else {}
        op = str(op or "")
        if not (fxm.offered(op, args) or self.cleanup.has_fix(op, args)):
            return {"ok": False, "msg": "Refused: Full Sight only applies fixes it offered itself, and this one isn't on its list. "
                                        "If you just clicked it, the page may be out of date - it refreshes in a moment, then try again."}
        try:
            if op == "allow":
                res = self.fixer.fort.allow(str(args.get("kind", "port")), proto=str(args.get("proto", "")),
                                            port=int(args.get("port") or 0), app=str(args.get("app", "")), label=str(args.get("label", "")))
            elif op == "fortress_on":
                res = self.fortress(True)
            elif op == "kill":
                res = self.act_kill(int(args["pid"]), args.get("ct"))
            elif op == "kill_name":
                res = self.act_kill_name(str(args["name"]))
            elif op == "kill_many":
                res = self.act_kill_many(args.get("procs"))
            elif op == "priority":
                res = self.act_priority(int(args["pid"]), args.get("ct"), str(args.get("level", "below")))
            else:
                res = self.fixer.apply(op, args)
        except fxm.FixError as e:
            res = {"ok": False, "msg": str(e)}
        except (KeyError, ValueError, TypeError) as e:
            res = {"ok": False, "msg": f"Bad fix request: {e}"}
        if res.get("ok"):
            self.cleanup.note_fix(op, args, res)
            if aid:
                with self.lock:
                    a = self.alerts.pop(str(aid), None)
                    if a:
                        self._event("resolved", "info", f"Fixed: {a['title']}", a.get("pid"), aid=a["id"])
            self.req_rescan.set()  # re-check posture, services and doors straight away
        return res

    def _plabel(self, pid: int) -> str:
        m = self.meta.get(pid)
        if not m:
            return self.pnames.get(pid, f"PID {pid}")
        row = self.rows.get(pid)
        if row and row[0][1] == self.pid:
            return f"Full Sight's own check ({m['name']})"     # e.g. the PowerShell hardware probe - be honest about it
        ro = m.get("role")
        return (m.get("fn") or m["name"]) + (f" ({ro})" if ro else "")

    def records_view(self) -> dict:
        with self.lock:
            svcmap = {m["name"].lower(): list(m.get("svc") or []) for m in self.meta.values()
                      if m.get("svc") and m["name"].lower() != "svchost.exe"}
        v = self.records.view(list(self.slow.get("autoruns") or []), self.admin, svcmap)
        if v["fast_startup"]:
            v["fast_fix"] = [fxm.fix("reg_set", "Turn off Fast Startup",
                                     "Shut down then really shuts down (a fresh start every time, like Restart). Boots take a few seconds longer.",
                                     "safe", True, key="hiberboot", value=0, label="Turned off Fast Startup")]
        return v

    def balance_view(self) -> dict:
        self.doctor.refresh()
        with self.lock:
            rows = dict(self.rows)
            cpu = list(self.hist["cpu"])
            ram = list(self.hist["ram"])
            svcs = dict(self.svc_by_name)
        ctx = {"admin": self.admin, "ram_total": psutil.virtual_memory().total, "autoruns": self.slow.get("autoruns") or [],
               "disks": self.slow.get("disks") or [], "uptime": time.time() - self.boot, "svc": svcs,
               "cpu_avg": sum(cpu) / len(cpu) if cpu else 0, "ram_avg": sum(ram) / len(ram) if ram else 0}
        return {"boost": self.booster.view(rows), "doctor": self.doctor.checks(ctx), "probing": self.doctor.busy and not self.doctor.p,
                "probed": self.doctor.t, "admin": self.admin, "ncores": self.ncores, "ncpu": self.ncpu}

    # ================================================================= THEN AND NOW (engine/report.py)
    def report_facts(self) -> dict:
        """This PC's measurements for the report, each from what the engine already watches. None where it has none."""
        now = time.time()
        with self.lock:
            alerts = list(self.alerts.values())
            autoruns = list(self.slow.get("autoruns") or [])
            posture = list(self.slow.get("posture") or [])
            services = self.slow.get("services_running")
            cpu_live, ram_live = list(self.hist["cpu"]), list(self.hist["ram"])
            nproc = len(self.meta)
        with self.records.lock:
            day = [m for m in self.records.minutes if m[0] >= now - 86400]
        if len(day) >= 30:  # half an hour of the day at least: a typical value, not a moment
            cpu, ram, basis = sum(m[1] for m in day) / len(day), sum(m[3] for m in day) / len(day), "24h"
        elif cpu_live:
            cpu, ram, basis = sum(cpu_live) / len(cpu_live), sum(ram_live) / len(ram_live), "minutes"
        else:
            cpu = ram = basis = None
        counted = lambda checks: [sum(1 for c in checks if c.get("state") == "good"),  # noqa: E731
                                  sum(1 for c in checks if c.get("state") in ("good", "warn", "bad"))]
        doctor = [c for c in self.balance_view().get("doctor", []) if c.get("state") in ("good", "warn", "bad")]
        try:
            free = psutil.disk_usage((os.environ.get("SystemDrive") or "C:") + "\\").free / 1024 ** 3
        except OSError:
            free = None
        return {
            "hp": hp_from(cpu, ram) if cpu is not None else None,
            "cpu": round(cpu, 1) if cpu is not None else None,
            "ram": round(ram, 1) if ram is not None else None,
            "basis": basis,
            "boot_s": last_boot_seconds(self.admin),
            "startup": sum(1 for a in autoruns if a.get("enabled")) if autoruns else None,
            "services": services or None,
            "free_gb": round(free, 1) if free is not None else None,
            "posture": counted(posture) if posture else None,
            # The PORTS badge's count ("N doors open to your network", core.js): listening sockets in state "open",
            # one per protocol and port. Not every bound socket: a browser's short-lived UDP ports ("eph") are not doors.
            "doors": len({(d["proto"], d["port"]) for d in self.exposures() if d.get("state") == "open"}),
            "doctor": counted(doctor) if doctor else None,
            "alerts": len(alerts),
            "alerts_high": sum(1 for a in alerts if a.get("sev") == "high"),
            "procs": nproc,
        }

    def report_info(self) -> dict:
        ram = psutil.virtual_memory().total
        return dict(self.machine, ram_text=f"{ram / 1024 ** 3:.0f} GB")

    def report_view(self) -> dict:
        return self.report.view(self.fixer.journal.recent(5000))

    def report_save(self) -> dict:
        return self.report.save_html(self.fixer.journal.recent(5000))

    def saferoom_view(self) -> dict:
        self.doctor.refresh()
        with self.lock:
            names = {m["name"].lower() for m in self.meta.values()}
        st = self.saferoom.status(self.doctor.p, names, psutil.virtual_memory().total)
        st["probing"] = self.doctor.busy and not self.doctor.p
        if not st["exe"] and st.get("installed") != 1:
            st["fixes"] = [fxm.fix("feature_on", "Switch on Windows Sandbox", "Windows' own optional feature (same as Turn Windows features on or off). "
                                   "Needs a restart. Undo switches it off again.", "safe", True, True, feature=SANDBOX_FEATURE, label="Switched on Windows Sandbox")]
        return st

    def cleanup_scan(self) -> dict:
        """Start the CLEANUP scan (background thread) with what the engine already knows about running programs."""
        with self.lock:
            running = {m["exe"].lower() for m in self.meta.values() if m.get("exe")}
            listen: dict[str, set] = {}
            for l in self.last_listen:
                m = self.meta.get(l[0]) or {}
                if m.get("exe") and l[4] != "local":
                    listen.setdefault(m["exe"].lower(), set()).add(("TCP " if l[1] == "T" else "UDP ") + str(l[3]))
        ctx = {"running_exes": running, "listen_exes": listen, "autoruns": list(self.slow.get("autoruns") or []),
               "tasks": list(self.slow.get("tasks") or [])}
        return self.cleanup.start(ctx)

    def advisor_report(self) -> dict:
        with self.lock:
            svcs, rows, listen = dict(self.svc_by_name), dict(self.rows), list(self.last_listen)
        rep = self.advisor.report(svcs, rows, listen, self.fixer.journal)
        rep["admin"] = self.admin
        return rep

    def act_undo(self, eid: str) -> dict:
        res = self.fixer.undo(str(eid))
        if res.get("ok"):
            self.req_rescan.set()
        return res

    def fortress(self, on: bool) -> dict:
        res = self.fixer.fort.turn_on(self.exposures()) if on else self.fixer.fort.turn_off()
        if res.get("ok"):
            self.req_rescan.set()
        return res

    def fortress_status(self) -> dict:
        fort = self.fixer.fort
        fort.refresh(0)
        doors = self.exposures()
        st = fort.status()
        st["plan"] = [{"target": list(t), "label": lbl, "rule": fort.rule_name(t)} for t, lbl in fort.plan(doors)]
        st["doors"] = doors
        st["admin"] = self.admin
        return st

    def act_snooze(self, aid: str, hours: float = 24) -> dict:
        hours = max(0.25, min(float(hours), 24 * 30))
        now = time.time()
        with self.lock:
            a = self.alerts.pop(str(aid), None)
            title = a["title"] if a else (self.snoozed.get(str(aid)) or {}).get("title", str(aid))
            self.snoozed = {k: v for k, v in self.snoozed.items() if v.get("until", 0) > now}
            self.snoozed[str(aid)] = {"until": now + hours * 3600, "title": title, "sev": a["sev"] if a else "low"}
            snap = dict(self.snoozed)
            self._event("snooze", "info", f"You snoozed: {title} (for {fmt_dur(hours * 3600)})", a.get("pid") if a else None, aid=str(aid))
        self._save_json("snoozed.json", snap)
        return {"ok": True, "msg": f"Snoozed for {fmt_dur(hours * 3600)}: {title}. It won't count towards the threat level."}

    def act_unsnooze(self, aid: str | None = None) -> dict:
        with self.lock:
            if aid:
                self.snoozed.pop(str(aid), None)
            else:
                self.snoozed = {}
            snap = dict(self.snoozed)
        self._save_json("snoozed.json", snap)
        self.req_rescan.set()
        return {"ok": True, "msg": "Un-snoozed - those alerts come back if the problem is still there."}

    def snoozed_list(self) -> list:
        now = time.time()
        with self.lock:
            return [dict(v, id=k) for k, v in self.snoozed.items() if v.get("until", 0) > now]

    # ================================================================= actions
    def _target(self, pid: int, ct) -> tuple[dict | None, str | None]:
        with self.lock:
            m = self.meta.get(pid)
        if not m:
            return None, "That process is already gone."
        if ct is not None and abs(int(ct) - int(m["ct"])) > 1:
            return None, "That PID now belongs to a different process - refresh and try again."
        return m, None

    def act_kill(self, pid: int, ct=None) -> dict:
        m, err = self._target(pid, ct)
        if err:
            return {"ok": False, "msg": err}
        if pid in (0, 4) or m["safe"] == "crit" or m["name"].lower() in kb.CRITICAL_NAMES:
            return {"ok": False, "msg": f"{m['name']} is critical to Windows - ending it would crash the PC. Blocked."}
        if pid == self.pid:
            return {"ok": False, "msg": "That's Full Sight itself - use the power button in the top bar instead."}
        try:
            psutil.Process(pid).terminate()
        except psutil.NoSuchProcess:
            return {"ok": True, "msg": "It was already gone."}
        except psutil.AccessDenied:
            return {"ok": False, "msg": "Access denied - run Full Sight as admin to end system-level processes."}
        self.records.on_kill(m)
        with self.lock:
            self._event("kill", "low", f"You banished {m.get('fn') or m['name']} (PID {pid})", pid)
        return {"ok": True, "msg": f"Banished {m['name']} (PID {pid})."}

    def act_kill_name(self, name: str) -> dict:
        lname = (name or "").lower()
        with self.lock:
            targets = [(pid, m) for pid, m in self.meta.items() if m["name"].lower() == lname]
        if not targets:
            return {"ok": False, "msg": "No such processes."}
        if any(m["safe"] in ("crit", "sys") for _, m in targets) or lname in kb.CRITICAL_NAMES:
            return {"ok": False, "msg": f"{name} is a Windows component - Full Sight won't end every copy at once."}
        done = denied = 0
        for pid, _m in targets:
            if pid == self.pid:
                continue
            try:
                psutil.Process(pid).terminate()
                done += 1
                self.records.on_kill(_m)
            except psutil.NoSuchProcess:
                pass
            except psutil.AccessDenied:
                denied += 1
        with self.lock:
            self._event("kill", "low", f"You banished all {name} ({done} processes)")
        msg = f"Banished {done} x {name}."
        if denied:
            msg += f" {denied} refused (need admin)."
        return {"ok": done > 0, "msg": msg}

    def act_priority(self, pid: int, ct, level: str) -> dict:
        m, err = self._target(pid, ct)
        if err:
            return {"ok": False, "msg": err}
        if level not in PRIORITY:
            return {"ok": False, "msg": "Unknown priority."}
        if m["safe"] == "crit" or pid in (0, 4):
            return {"ok": False, "msg": f"{m['name']} is critical - leave its priority alone."}
        try:
            p = psutil.Process(pid)
            try:
                was = PRIORITY_NAME.get(p.nice(), "normal")  # High and Realtime come back as normal: Full Sight never sets those
            except psutil.Error:
                was = "normal"
            p.nice(PRIORITY[level])
        except psutil.NoSuchProcess:
            return {"ok": False, "msg": "It's gone."}
        except psutil.AccessDenied:
            return {"ok": False, "msg": "Access denied - run Full Sight as admin for system processes."}
        label = PRIORITY_LABEL[level]
        with self.lock:
            prev = self.prio_set.get(pid)
            first = prev["was"] if prev and abs(int(prev["ct"]) - int(m["ct"])) <= 1 else was
            if level == first:
                self.prio_set.pop(pid, None)  # back where it started: nothing left to undo
            else:
                self.prio_set[pid] = {"ct": m["ct"], "level": level, "was": first}
            # ct/lv/was let the kill feed offer UNDO while the program still runs at this level.
            self._event("prio", "info", f"You set {m.get('fn') or m['name']} (PID {pid}) to {label} priority", pid,
                        ct=m["ct"], lv=level, was=was)
        return {"ok": True, "msg": f"{m['name']} is now {label} priority."}

    @staticmethod
    def bulk_skip(m: dict) -> bool:
        """What END SELECTED never takes, however it was ticked: Windows' own processes, security software and VPNs
        (always hands-off), and programs that host services (the SERVICES tab stops those properly). Ending one of
        these on purpose is still one END away."""
        return (m["safe"] in ("crit", "sys") or m["name"].lower() in kb.CRITICAL_NAMES or m.get("cat") == "sec"
                or "vpn" in (m.get("flags") or []) or kb.hands_off(m["name"], m.get("exe")) or kb.vpn_app(m["name"])
                or kb.av_app(m.get("co") or "") or bool(m.get("svcs")))

    def act_kill_many(self, procs) -> dict:
        """END SELECTED in PROCESSES: the same checks as ending one, plus bulk_skip."""
        if not isinstance(procs, list) or not procs:
            return {"ok": False, "msg": "Nothing selected."}
        done, skipped, denied, names = 0, [], 0, []
        for x in procs[:300]:
            try:
                pid, ct = int(x["pid"]), x.get("ct")
            except (KeyError, TypeError, ValueError):
                continue
            m, err = self._target(pid, ct)
            if err:
                continue  # already gone, or its PID was reused
            if pid in (0, 4, self.pid) or self.bulk_skip(m):
                skipped.append(m["name"])
                continue
            try:
                psutil.Process(pid).terminate()
            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                denied += 1
                continue
            done += 1
            names.append(m.get("fn") or m["name"])
            self.records.on_kill(m)
        if done:
            uniq = list(dict.fromkeys(names))
            with self.lock:
                self._event("kill", "low", f"You ended {done} process{'es' if done != 1 else ''}: "
                            + ", ".join(uniq[:6]) + (f" and {len(uniq) - 6} more" if len(uniq) > 6 else ""))
        msg = f"Ended {done} process{'es' if done != 1 else ''}."
        if skipped:
            msg += (f" Skipped {len(skipped)} that END SELECTED never takes (Windows, security software, VPNs, services): "
                    + ", ".join(list(dict.fromkeys(skipped))[:4]) + ".")
        if denied:
            msg += f" {denied} refused (need admin)."
        return {"ok": done > 0, "msg": msg}

    # ------------------------------------------------------------------ the aviary's inspector
    def act_watch(self, ips) -> dict:
        if not isinstance(ips, list):
            return {"ok": False, "msg": "Nothing to watch."}
        if self.radar.status != "on":
            return {"ok": False, "radar": False, "msg": "Packet-level detail needs the packet radar (admin): stop Full Sight, open it again and click Yes on the Windows prompt."}
        n = self.radar.watch(ips)
        return {"ok": n > 0, "radar": True, "n": n, "msg": f"Watching every packet to/from {n} address{'es' if n != 1 else ''}." if n else "Only IPv4 addresses can be watched."}

    def flow_view(self, ips: list, since: int = 0) -> dict:
        """Everything Full Sight knows about the conversations with these remote addresses."""
        want = set(ips[:32])
        first = self.conn_keys or {}
        conns = []
        for pid, lip, lport, rip, rport, status, d, scope, host in self.last_conns:
            if rip not in want:
                continue
            m = self.meta.get(pid) or {}
            conns.append({"pid": pid, "prog": m.get("fn") or m.get("name") or ("System" if pid == 4 else ""), "cat": m.get("cat") or "other",
                          "lip": lip, "lport": lport, "rip": rip, "rport": rport, "state": status, "dir": d, "scope": scope, "host": host,
                          "since": first.get((pid, lport, rip, rport))})
        out = {"conns": conns, "admin": self.admin, "radar": self.radar.state(), "t": time.time()}
        if self.radar.status == "on":
            w = self.radar.watched(int(since or 0))
            pp = self.last_port_pid
            for r in w["rows"]:
                r.append(pp.get((r[3], r[4]), 0))  # which process owns that local port
            out["pkt"] = w
        return out

    def act_reveal_path(self, path: str) -> dict:
        """LOOK INSIDE on CLEANUP: open a leftover or quarantined folder in Explorer (folders under the scanned roots only)."""
        p = os.path.normpath(str(path or ""))
        low = p.lower()
        roots = [r for r in fxm.SAFE_ROOTS if r] + fxm.qroots(self.fixer)
        if not os.path.isdir(p) or not any(low.startswith(os.path.normpath(r).lower() + "\\") for r in roots):
            return {"ok": False, "msg": "Full Sight only opens folders it found in a CLEANUP scan."}
        subprocess.Popen(["explorer.exe", p])
        return {"ok": True, "msg": "Opened in Explorer."}

    def act_reveal(self, pid: int) -> dict:
        with self.lock:
            m = self.meta.get(pid)
        exe = m.get("exe") if m else None
        if not exe or not os.path.exists(exe):
            return {"ok": False, "msg": "No file path available for this process."}
        subprocess.Popen(f'explorer.exe /select,"{exe}"')
        return {"ok": True, "msg": "Opened in Explorer."}

    # ================================================================= the self-guard: Full Sight must never be what slows the PC
    def _self_guard(self) -> None:
        """If Full Sight's own engine stays heavy (averaged over ~30 s), it steps itself down a mode - TURBO -> NORMAL -> ECO -
        and says so in the feed. It never steps back up by itself, and leaves your choice alone for 10 minutes after you pick
        a mode. Already in ECO and still heavy: a low alert, so you can see it and stop Full Sight while you game."""
        g, now = self.guard, time.time()
        dt, g["t"] = now - g["t"], now
        me = self.rows.get(self.pid)
        if not me or dt <= 0 or dt > 30:
            return
        g["ema"] += (me[1] - g["ema"]) * min(1.0, dt / 30.0)
        g["ram"] = me[0][9]
        if g["ema"] <= GUARD_LIMIT[self.mode] or now - self.t_start < 180:  # the first sweep after a start may be busy
            g["over"] = 0.0
            return
        g["over"] = g["over"] or now
        if now - g["over"] < 30 or now - g["user"] < 600 or now - g["auto_t"] < 90:
            return
        cpu = g["ema"]
        if self.mode == "eco":
            self._alert("self:heavy", "low", f"Full Sight itself is using {cpu:.1f}% of your CPU, even in ECO",
                        "ECO is already its slowest pace. A big scan (CLEANUP, the hardware Doctor) can do this for a minute or two.",
                        "If it lasts, stop Full Sight with the power button while you game - and note which tab was open.", kind="perf", ttl=120)
            return
        old, new = self.mode, ("normal" if self.mode == "turbo" else "eco")
        self.set_mode(new)
        g.update(over=0.0, auto_t=now, auto={"t": round(now), "from": old, "to": new, "cpu": round(cpu, 1)})
        self._event("guard", "info", f"Full Sight was using {cpu:.1f}% of your CPU, so it switched itself from {old.upper()} to "
                    f"{new.upper()} to stay out of your way.")

    def _guard_view(self, now: float) -> dict:
        g = self.guard
        return {"cpu": round(g["ema"], 2), "lim": GUARD_LIMIT[self.mode], "ram": g["ram"], "auto": g["auto"],
                "hold": max(0, round(600 - (now - g["user"]))) if g["user"] else 0, "warm": max(0, round(180 - (now - self.t_start)))}

    def set_mode(self, mode: str, by_user: bool = False) -> dict:
        if mode not in MODES:
            return {"ok": False, "msg": "Unknown mode."}
        if by_user:
            self.guard["user"] = time.time()  # your pick: the guard leaves it alone for 10 minutes
        self.mode = mode
        self.interval = MODES[mode]
        self.lat.interval = PING_EVERY[mode]
        return {"ok": True, "msg": f"{mode.upper()} mode - refreshing every {self.interval:g}s."}

    def set_radar(self, on: bool) -> dict:
        if not self.admin:
            return {"ok": False, "msg": "Packet Radar needs admin. Stop Full Sight, open it again and click Yes on the Windows prompt."}
        self.radar_wanted = on
        if on:
            self.radar.status = "off"
            self.radar.start()
        else:
            self.radar.stop()
        return {"ok": True, "msg": "Packet Radar " + ("ON" if on else "OFF")}
