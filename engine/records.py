"""Full Sight - RECORDS: a small, file-based diary of this PC. No database.

  * BOOTS     when Windows started, shut down, slept or crashed - read straight from Windows' own System event log.
  * STARTERS  what started in the first 3 minutes of each session (last 15 sessions), so you can see what starts EVERY time.
  * RESPAWNS  something you ended that came back within 2 minutes - and which program brought it back.
  * CHURN     programs that start 10+ times an hour (crash loops, chatty updaters, helpers that never settle).
  * SPIKES    every time the CPU sat at 85%+ for 3+ seconds: how long, how high, and the top 3 culprits.
  * 24 HOURS  one point a minute (CPU average + peak, RAM, that minute's busiest program) for the LOVE chart.

All of it lives in data/records.json (a few hundred KB at most), written at most once a minute.
"""
from __future__ import annotations

import collections
import datetime as _dt
import json
import os
import re
import subprocess
import threading
import time

from .winapi import HKLM, reg_get

CREATE_NO_WINDOW = 0x08000000
BOOT_WINDOW = 180          # seconds after a session starts that count as "starts with Windows"
RESPAWN_WINDOW = 120       # came back this soon after you ended it = respawn
CHURN_N = 10               # starts in one hour that count as churn
SPIKE_ON, SPIKE_OFF, SPIKE_MIN = 85.0, 70.0, 3.0
KEEP_SESSIONS, KEEP_SPIKES, KEEP_RESPAWNS, KEEP_CHURN, KEEP_MINUTES = 15, 500, 200, 120, 1440

# Windows helpers that start all day long by design - still listed, but tagged so they don't look like trouble
HELPERS = {"conhost.exe", "backgroundtaskhost.exe", "runtimebroker.exe", "svchost.exe", "wmiprvse.exe", "searchprotocolhost.exe",
           "searchfilterhost.exe", "dllhost.exe", "taskhostw.exe", "smartscreen.exe", "audiodg.exe", "werfault.exe", "consent.exe",
           "sppsvc.exe", "musnotification.exe", "musnotificationux.exe", "compattelrunner.exe", "wuauclt.exe", "trustedinstaller.exe",
           "tiworker.exe", "msiexec.exe", "rundll32.exe", "sihclient.exe", "usocoreworker.exe", "mousocoreworker.exe", "useroobebroker.exe",
           "applicationframehost.exe", "systemsettingsbroker.exe", "searchapp.exe", "wermgr.exe", "cmd.exe", "powershell.exe", "reg.exe",
           "sc.exe", "net.exe", "net1.exe", "schtasks.exe", "wevtutil.exe", "tasklist.exe", "where.exe", "git.exe", "python.exe", "node.exe"}

BOOT_Q = ("*[System[(Provider[@Name='Microsoft-Windows-Kernel-General'] and (EventID=12 or EventID=13)) or "
          "(Provider[@Name='Microsoft-Windows-Kernel-Power'] and (EventID=41 or EventID=42 or EventID=107)) or "
          "(Provider[@Name='Microsoft-Windows-Kernel-Boot'] and EventID=27) or "
          "(Provider[@Name='EventLog'] and EventID=6008) or (Provider[@Name='User32'] and EventID=1074) or "
          "(Provider[@Name='Microsoft-Windows-Power-Troubleshooter'] and EventID=1)]]")
EV_RE = re.compile(r"<Event .*?</Event>", re.S)
DATA_RE = re.compile(r"<Data Name='([^']+)'>([^<]*)</Data>")
YOU = {"runtimebroker.exe", "explorer.exe", "winlogon.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe"}
UPDATE = {"mousocoreworker.exe", "usoclient.exe", "trustedinstaller.exe", "tiworker.exe", "musnotification.exe", "musnotificationux.exe",
          "wuauclt.exe", "usocoreworker.exe", "svchost.exe"}
WAKE = {"0": "unknown", "1": "power button", "3": "S4 doze to hibernate", "4": "a device", "5": "a timer", "6": "the network", "7": "the keyboard"}


def _iso(s: str) -> float:
    s = s.rstrip("Z")
    if "." in s:
        a, b = s.split(".", 1)
        s = a + "." + b[:6]
    try:
        return _dt.datetime.fromisoformat(s).replace(tzinfo=_dt.timezone.utc).timestamp()
    except ValueError:
        return 0.0


def _wevt(channel: str, query: str, count: int) -> list[str]:
    try:
        r = subprocess.run(["wevtutil", "qe", channel, "/q:" + query, f"/c:{count}", "/rd:true", "/f:xml"],
                           capture_output=True, timeout=20, creationflags=CREATE_NO_WINDOW | 0x00004000)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if r.returncode != 0:
        return []
    return EV_RE.findall(r.stdout.decode("utf-8", "replace"))


def boot_log(admin: bool) -> list[dict]:
    """Windows' own record of starts, shutdowns, crashes and sleeps (newest first)."""
    out = []
    for ev in _wevt("System", BOOT_Q, 250):
        prov = re.search(r"<Provider Name='([^']+)'", ev)
        eid = re.search(r"<EventID[^>]*>(\d+)<", ev)
        tc = re.search(r"<TimeCreated SystemTime='([^']+)'", ev)
        if not (prov and eid and tc):
            continue
        p, i, t = prov.group(1), int(eid.group(1)), _iso(tc.group(1))
        d = dict(DATA_RE.findall(ev))
        if p.endswith("Kernel-General") and i == 12:
            out.append({"t": t, "k": "boot", "m": "Windows started"})
        elif p.endswith("Kernel-General") and i == 13:
            out.append({"t": t, "k": "off", "m": "Windows shut down"})
        elif p.endswith("Kernel-Boot") and i == 27:
            bt = d.get("BootType", "")
            out.append({"t": t, "k": "boottype", "m": {"0": "cold boot", "1": "Fast Startup (hybrid boot)", "2": "resumed from hibernation"}.get(bt, "boot"),
                        "fast": bt == "1"})
        elif p.endswith("Kernel-Power") and i == 41:
            bc = d.get("BugcheckCode", "0")
            out.append({"t": t, "k": "crash", "m": "Restarted without shutting down cleanly" + (" (blue screen)" if bc not in ("0", "") else " (power cut, hang or forced off)")})
        elif p == "EventLog" and i == 6008:
            out.append({"t": t, "k": "crash", "m": "The previous shutdown was unexpected"})
        elif p.endswith("Kernel-Power") and i == 42:
            out.append({"t": t, "k": "sleep", "m": "Went to sleep"})
        elif p.endswith("Kernel-Power") and i == 107:
            out.append({"t": t, "k": "wake", "m": "Woke up from sleep"})
        elif p.endswith("Power-Troubleshooter") and i == 1:
            src = d.get("WakeSourceText") or WAKE.get(d.get("WakeSourceType", ""), "")
            out.append({"t": t, "k": "wake", "m": "Woke up" + (f" - woken by {src}" if src else "")})
        elif p == "User32" and i == 1074:
            proc = os.path.basename((d.get("param1") or "").split(" (")[0]) or "something"
            kind = (d.get("param5") or "shutdown").strip().lower()
            reason = (d.get("param3") or "").strip()
            lp = proc.lower()
            verb = {"restart": "restarted", "power off": "powered off", "shutdown": "shut down"}.get(kind, kind)
            if lp in YOU:
                m = f"You {verb} the PC (Start menu)"
            elif lp in UPDATE:
                m = f"Windows Update {verb} the PC"
            else:
                m = f"{proc} {verb} the PC"
            out.append({"t": t, "k": "who", "m": m, "why": "" if reason.lower().startswith("other (") else reason[:160], "proc": proc})
    if admin:  # how long each boot took (Diagnostics-Performance is admin-only)
        for ev in _wevt("Microsoft-Windows-Diagnostics-Performance/Operational", "*[System[(EventID=100)]]", 40):
            tc = re.search(r"<TimeCreated SystemTime='([^']+)'", ev)
            d = dict(DATA_RE.findall(ev))
            if tc and d.get("BootTime"):
                out.append({"t": _iso(tc.group(1)), "k": "boottime", "m": f"Boot took {int(d['BootTime']) / 1000:.0f} s",
                            "ms": int(d["BootTime"]), "main": int(d.get("MainPathBootTime") or 0), "post": int(d.get("BootPostBootTime") or 0)})
    out.sort(key=lambda e: -e["t"])
    return out


class Records:
    def __init__(self, data_dir: str, boot: float, self_pid: int) -> None:
        self.path = os.path.join(data_dir, "records.json")
        self.boot = boot
        self.self_pid = self_pid
        self.lock = threading.Lock()
        d = self._load()
        self.sessions: list[dict] = d.get("sessions", [])[-KEEP_SESSIONS:]
        self.respawns: list[dict] = d.get("respawns", [])[-KEEP_RESPAWNS:]
        self.churn: dict[str, dict] = d.get("churn", {})
        self.spikes: list[dict] = d.get("spikes", [])[-KEEP_SPIKES:]
        self.minutes: list[list] = d.get("minutes", [])[-KEEP_MINUTES:]
        self.killed: dict[str, dict] = {}
        self.starts: dict[str, collections.deque] = {}
        self.spike: dict | None = None
        self.acc: list | None = None               # [minute, n, cpu_sum, cpu_max, ram_sum, {name: cpu_sum}]
        self.cur: dict | None = None
        self.dirty = False
        self.last_save = time.time()
        self.boot_cache: tuple[float, list] = (0.0, [])

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def save(self, force: bool = False) -> None:
        if not (self.dirty or force):
            return
        with self.lock:
            data = json.dumps({"v": 1, "sessions": self.sessions, "respawns": self.respawns, "churn": self.churn,
                               "spikes": self.spikes, "minutes": self.minutes}, separators=(",", ":"))
            self.dirty = False
            self.last_save = time.time()
        try:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, self.path)
        except OSError:
            pass

    # ------------------------------------------------------------------ sessions: what starts with Windows
    def session_start(self, anchor: float) -> None:
        """A user session began at `anchor` (its winlogon). With Fast Startup the kernel boot can be days older."""
        with self.lock:
            cur = next((s for s in self.sessions if abs(s["t"] - anchor) < 10), None)
            if not cur:
                win0 = self.boot if 0 <= anchor - self.boot < 300 else anchor - 30
                cur = {"t": round(anchor), "boot": round(self.boot), "w0": round(win0), "items": {}}
                self.sessions.append(cur)
                self.sessions = self.sessions[-KEEP_SESSIONS:]
                self.dirty = True
            self.cur = cur

    def on_proc(self, m: dict, ppid: int, parent: str | None, ours: bool, first: bool) -> str | None:
        """Every new process (and, on the first tick, every running one). Returns a message when something respawned."""
        name = m.get("name") or ""
        low = name.lower()
        ct = m.get("ct") or 0
        if not low or m.get("pid") in (0, 4) or ours:
            return None
        if low == "winlogon.exe" and not first and self.cur and ct > self.cur["t"] + 60:
            self.session_start(ct)
        msg = None
        with self.lock:
            cur = self.cur
            if cur and cur["w0"] <= ct <= cur["t"] + BOOT_WINDOW and len(cur["items"]) < 200:
                it = cur["items"].get(low)
                if it:
                    it[5] += 1
                else:
                    cur["items"][low] = [name, m.get("exe") or "", round(ct - cur["w0"]), (m.get("fn") or "")[:60],
                                         (m.get("co") or "")[:40], 1, m.get("safe") or "", (m.get("svc") or [])[:3] if low != "svchost.exe" else []]
                    self.dirty = True
            if first:
                return None
            # respawn: you ended it, it came back
            k = self.killed.get(low)
            if k and 0 <= ct - k["t"] <= RESPAWN_WINDOW:
                self.killed.pop(low, None)
                after = round(ct - k["t"], 1)
                prev = sum(1 for r in self.respawns if r["name"].lower() == low)
                self.respawns.append({"t": round(ct), "name": name, "fn": (m.get("fn") or "")[:60], "exe": m.get("exe") or "",
                                      "after": after, "parent": parent or "", "ppid": ppid, "n": prev + 1})
                self.respawns = self.respawns[-KEEP_RESPAWNS:]
                self.dirty = True
                msg = (f"{m.get('fn') or name} came back {after:g}s after you ended it"
                       + (f" - {parent} started it again" if parent else "") + (f" (time #{prev + 1})" if prev else ""))
            # churn: starts 10+ times an hour
            dq = self.starts.get(low)
            if dq is None:
                dq = self.starts[low] = collections.deque(maxlen=400)
            dq.append(ct)
            while dq and dq[0] < ct - 3600:
                dq.popleft()
            if len(dq) >= CHURN_N:
                c = self.churn.get(low) or {"name": name, "first": round(ct), "total": 0, "max": 0}
                c.update(fn=(m.get("fn") or "")[:60], exe=m.get("exe") or "", parent=parent or "", last=round(ct),
                         max=max(c.get("max", 0), len(dq)), total=c.get("total", 0) + 1, helper=low in HELPERS)
                self.churn[low] = c
                if len(self.churn) > KEEP_CHURN:
                    for kk in sorted(self.churn, key=lambda x: self.churn[x].get("last", 0))[:len(self.churn) - KEEP_CHURN]:
                        self.churn.pop(kk, None)
                self.dirty = True
        return msg

    def on_kill(self, m: dict) -> None:
        with self.lock:
            self.killed[(m.get("name") or "").lower()] = {"t": time.time(), "exe": m.get("exe")}
            for k in [k for k, v in self.killed.items() if time.time() - v["t"] > RESPAWN_WINDOW * 2]:
                self.killed.pop(k, None)

    # ------------------------------------------------------------------ CPU: spikes + the minute rollup
    def on_cpu(self, now: float, cpu: float, ram: float, top: list[tuple[str, float]]) -> None:
        """Once per tick. top = [(label, cpu%)] for the busiest processes this tick."""
        with self.lock:
            sp = self.spike
            if sp is None and cpu >= SPIKE_ON:
                self.spike = sp = {"t0": now, "t1": now, "n": 0, "sum": 0.0, "peak": 0.0, "acc": {}}
            if sp is not None:
                if cpu >= SPIKE_OFF:
                    sp["t1"], sp["n"], sp["sum"], sp["peak"] = now, sp["n"] + 1, sp["sum"] + cpu, max(sp["peak"], cpu)
                    for nm, c in top:
                        sp["acc"][nm] = sp["acc"].get(nm, 0.0) + c
                else:
                    if sp["t1"] - sp["t0"] >= SPIKE_MIN and sp["n"]:
                        tops = sorted(sp["acc"].items(), key=lambda x: -x[1])[:3]
                        self.spikes.append({"t0": round(sp["t0"], 1), "t1": round(sp["t1"], 1), "dur": round(sp["t1"] - sp["t0"], 1),
                                            "peak": round(sp["peak"]), "avg": round(sp["sum"] / sp["n"]),
                                            "top": [[nm, round(c / sp["n"], 1)] for nm, c in tops]})
                        self.spikes = self.spikes[-KEEP_SPIKES:]
                        self.dirty = True
                    self.spike = None
            minute = int(now // 60) * 60
            a = self.acc
            if a is None or a[0] != minute:
                if a is not None and a[1]:
                    best = max(a[5].items(), key=lambda x: x[1]) if a[5] else ("", 0.0)
                    self.minutes.append([a[0], round(a[2] / a[1], 1), round(a[3], 1), round(a[4] / a[1], 1), best[0], round(best[1] / a[1], 1)])
                    self.minutes = self.minutes[-KEEP_MINUTES:]
                    self.dirty = True
                self.acc = a = [minute, 0, 0.0, 0.0, 0.0, {}]
            a[1] += 1
            a[2] += cpu
            a[3] = max(a[3], cpu)
            a[4] += ram
            for nm, c in top[:3]:
                a[5][nm] = a[5].get(nm, 0.0) + c
        if self.dirty and now - self.last_save >= 60:
            self.save()

    # ------------------------------------------------------------------ the RECORDS tab
    def boots(self, admin: bool) -> list[dict]:
        t, cached = self.boot_cache
        if time.time() - t > 300:
            cached = boot_log(admin)
            self.boot_cache = (time.time(), cached)
        return cached

    def view(self, autoruns: list, admin: bool, svcmap: dict | None = None) -> dict:
        boots = self.boots(admin)
        with self.lock:
            sessions = [dict(s, items=list(s["items"].values())) for s in self.sessions]
            respawns = list(self.respawns)
            churn = sorted(self.churn.values(), key=lambda c: (-c.get("max", 0), -c.get("last", 0)))
            spikes = list(self.spikes)
            minutes = list(self.minutes)
            live = dict(self.spike) if self.spike else None
        # what starts EVERY session, joined with WHY it starts (Run keys, Startup folder) and its startup switch
        by_exe = {}
        for a in autoruns or []:
            if a.get("exe"):
                by_exe.setdefault(a["exe"].lower(), a)
        agg: dict[str, dict] = {}
        for s in sessions:
            for it in s["items"]:
                name, exe, secs, fn, co, n, safe, svcs = (it + [None] * 8)[:8]
                g = agg.setdefault(name.lower(), {"name": name, "exe": exe, "fn": fn, "co": co, "safe": safe, "svcs": svcs or [],
                                                  "seen": 0, "secs": [], "last": 0})
                g["seen"] += 1
                g["secs"].append(secs)
                g["last"] = max(g["last"], s["t"])
                if exe:
                    g["exe"] = exe
        starters = []
        for g in agg.values():
            a = by_exe.get((g["exe"] or "").lower())
            g["secs"] = round(sum(g["secs"]) / len(g["secs"]))
            g["why"] = {"where": a["where"], "entry": a["name"], "enabled": a.get("enabled", True)} if a else None
            g["fixes"] = a.get("fixes", []) if a else []
            g["helper"] = g["name"].lower() in HELPERS
            if not g["svcs"] and svcmap:
                g["svcs"] = svcmap.get(g["name"].lower(), [])[:3]   # services get named a few seconds after a process appears
            starters.append(g)
        starters.sort(key=lambda g: (-g["seen"], g["secs"]))
        fast = reg_get(HKLM, r"SYSTEM\CurrentControlSet\Control\Session Manager\Power", "HiberbootEnabled")
        return {"boots": boots, "boot": self.boot, "fast_startup": fast == 1, "sessions": [{"t": s["t"], "boot": s["boot"], "n": len(s["items"])} for s in sessions],
                "starters": starters, "nsessions": len(sessions), "respawns": respawns[::-1], "churn": churn, "spikes": spikes[::-1],
                "minutes": minutes, "live_spike": {"t0": live["t0"], "peak": round(live["peak"])} if live else None, "admin": admin}
