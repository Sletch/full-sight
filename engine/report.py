"""Full Sight - THEN AND NOW: this PC when Full Sight first measured it, this PC now, and what Full Sight changed in
between. On screen at the top of CHANGES, and as a report to save, print or send (Documents\\Full Sight\\Reports).

Wayne: "a technical report, like a before and after snapshot of the PC and how its been improved since first run".

THE FIRST MEASUREMENT is taken once, a few minutes after Full Sight first runs (after its first sweep, so every check
has an answer), and kept in data\\report.json. A copy that ran before 1.2.0 never took one, so its "then" is the first
time 1.2.0 ran, and the report says so, beside the date of the first change in the journal. NEW STARTING POINT makes
"then" now (after a Windows reinstall, say). One measurement a day is kept as well, for the last 120 days.

WHAT IS MEASURED, and which way is better:
  * Typical System HP: the top bar's health number, worked out from the last 24 hours' average CPU load and memory in
    use (RECORDS keeps the day minute by minute), not from one moment                                      higher
  * Windows start-up time: Windows' own measurement of the last boot (Diagnostics-Performance; admin only)   lower
  * Apps that start with Windows (start-up entries that are switched on)                                    fewer
  * Services running                                                                                        fewer
  * Free space on the Windows drive                                                                          more
  * Security checks passed (SECURITY's checks)                                                               more
  * Doors open to your network or the internet (PORTS)                                                      fewer
  * Old-PC Doctor checks passed (BALANCE)                                                                    more
  * Open alerts                                                                                             fewer
  * Typical CPU load and memory in use (the same 24-hour averages)                                           lower
A row shows a change only when both ends were measured. One that wasn't says "not measured", never a guess.

THE REPORT is one self-contained HTML file, with no scripts and nothing fetched from anywhere: the PC (name, Windows,
processor, memory), then and now, what Full Sight changed (the journal's changes still in effect) and how to read it.
Every value in it is escaped. It stays on this PC until you choose to send it.
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import threading
import time

from .streamkit import documents

# key, label, kind of value, which way is better (+1 higher, -1 lower)
METRICS = (
    ("hp", "Typical System HP", "score", +1),
    ("boot_s", "Windows start-up time", "secs", -1),
    ("startup", "Apps that start with Windows", "count", -1),
    ("services", "Services running", "count", -1),
    ("free_gb", "Free space on the Windows drive", "gb", +1),
    ("posture", "Security checks passed", "of", +1),
    ("doors", "Doors open to your network", "count", -1),
    ("doctor", "Old-PC Doctor checks passed", "of", +1),
    ("alerts", "Open alerts", "count", -1),
    ("cpu", "Typical CPU load", "pct", -1),
    ("ram", "Typical memory in use", "pct", -1),
)
KEEP_DAILY = 120


def hp_from(cpu: float, ram: float) -> int:
    """The top bar's SYSTEM HP (web/js/core.js), from a CPU load and a memory-in-use percentage."""
    return max(0, min(100, round(100 - cpu * 0.6 - max(0.0, ram - 50) * 0.8)))


def fmt(kind: str, v) -> str:
    if v is None:
        return "not measured"
    if kind == "of":
        return f"{v[0]} of {v[1]}"
    if kind == "secs":
        return f"{v:.0f} s"
    if kind == "gb":
        return f"{v:,.1f} GB"
    if kind == "pct":
        return f"{v:.0f}%"
    return f"{v:,}" if isinstance(v, int) else str(v)


def _num(kind: str, v):
    """The number a row compares: for "8 of 12" the 8, since the 12 can change too (a new check)."""
    if v is None:
        return None
    return v[0] if kind == "of" else v


def change_words(kind: str, d: float) -> str:
    """How far a measure moved, in words: "8 fewer", "19.6 GB more", "27 s faster"."""
    up = d > 0
    a = abs(d)
    if kind == "of":
        return f"{int(a)} {'more' if up else 'fewer'} passed"
    if kind == "count":
        return f"{int(a):,} {'more' if up else 'fewer'}"
    if kind == "gb":
        return f"{a:,.1f} GB {'more' if up else 'less'}"
    if kind == "pct":
        return f"{a:.0f} points {'higher' if up else 'lower'}"
    if kind == "secs":
        return f"{a:.0f} s {'slower' if up else 'faster'}"
    return f"{int(a)} points {'higher' if up else 'lower'}"


def compare(first: dict | None, now: dict | None) -> list[dict]:
    """One row per measure: then, now, and in words which way it went. A row compares only when both ends were
    measured; a change too small to mean anything is "about the same", and counts as neither better nor worse."""
    rows = []
    for key, label, kind, way in METRICS:
        a = (first or {}).get(key)
        b = (now or {}).get(key)
        row = {"key": key, "label": label, "then": fmt(kind, a), "now": fmt(kind, b), "better": None, "change": ""}
        x, y = _num(kind, a), _num(kind, b)
        if x is not None and y is not None:
            d = y - x
            if abs(d) <= (0.5 if kind in ("secs", "gb", "pct") else 0):
                row["change"] = "about the same"
            else:
                row["better"] = (d > 0) == (way > 0)
                row["change"] = change_words(kind, d)
        rows.append(row)
    return rows


def last_boot_seconds(admin: bool) -> float | None:
    """Windows' own measurement of how long the last boot took (Diagnostics-Performance event 100). Admin only."""
    if not admin:
        return None
    try:
        from .records import _wevt
        ev = _wevt("Microsoft-Windows-Diagnostics-Performance/Operational", "*[System[(EventID=100)]]", 1)
        m = ev and re.search(r"<Data Name='BootTime'>(\d+)</Data>", ev[0])
        return round(int(m.group(1)) / 1000, 1) if m else None
    except Exception:
        return None


class Report:
    def __init__(self, data_dir: str, collect, info=lambda: {}, version: str = "", folder: str | None = None) -> None:
        self.path = os.path.join(data_dir, "report.json")
        self.collect = collect      # -> the measurements (Engine.report_facts)
        self.info = info            # -> the PC: hostname, Windows, processor, memory
        self.version = version
        self.folder = folder or os.path.join(documents(), "Full Sight", "Reports")
        self.lock = threading.Lock()
        self.d = self._load()
        self._now: dict | None = None

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8-sig") as f:
                d = json.load(f)
            if isinstance(d, dict):
                return d
        except (OSError, ValueError):
            pass
        return {"first": None, "daily": []}

    def _save(self) -> None:
        try:
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.d, f, indent=1)
            os.replace(self.path + ".tmp", self.path)
        except OSError:
            pass

    def measure(self) -> dict:
        snap = dict(self.collect())
        snap["t"] = int(time.time())
        snap["version"] = self.version
        return snap

    def ensure_first(self) -> bool:
        """Take the first measurement, once ever. The engine calls this when its first sweep is done."""
        with self.lock:
            if self.d.get("first"):
                return False
        snap = self.measure()
        with self.lock:
            if self.d.get("first"):
                return False
            self.d["first"] = snap
            self._save()
        return True

    def daily(self, now: float | None = None) -> bool:
        """One measurement a day, for the last KEEP_DAILY days."""
        now = now or time.time()
        with self.lock:
            last = (self.d.get("daily") or [{}])[-1].get("t", 0)
            if now - last < 20 * 3600:
                return False
        snap = self.measure()
        with self.lock:
            self.d.setdefault("daily", []).append(snap)
            self.d["daily"] = self.d["daily"][-KEEP_DAILY:]
            self._save()
        return True

    def restart(self) -> dict:
        """NEW STARTING POINT: "then" becomes now."""
        snap = self.measure()
        with self.lock:
            old = self.d.get("first")
            self.d["first"] = snap
            if old:
                self.d["previous_first"] = old
            self._save()
        self._now = snap
        return {"ok": True, "msg": "Full Sight measured this PC now. From here on, THEN means today."}

    def now(self, max_age: float = 120) -> dict:
        n = self._now
        if not n or time.time() - n.get("t", 0) > max_age:
            n = self._now = self.measure()
        return n

    def view(self, journal: list[dict]) -> dict:
        first = self.d.get("first")
        now = self.now() if first else None
        applied = [e for e in journal if e.get("status") == "applied"]
        first_change = min((e.get("t", 0) for e in journal), default=None)
        return {
            "first": first and {"t": first["t"], "version": first.get("version")},
            "now": now and {"t": now["t"]},
            "rows": compare(first, now) if first else [],
            "basis": {"then": (first or {}).get("basis"), "now": (now or {}).get("basis")},
            "changes": {"in_effect": len(applied), "undone": sum(1 for e in journal if e.get("status") != "applied"),
                        "first_t": first_change},
            "folder": self.folder,
        }

    # ---------------------------------------------------------------- the report file
    def save_html(self, journal: list[dict]) -> dict:
        v = self.view(journal)
        if not v["first"]:
            return {"ok": False, "msg": "Full Sight hasn't taken its first measurement of this PC yet - a few minutes after it starts."}
        info = self.info() or {}
        name = re.sub(r"[^A-Za-z0-9 ._-]+", "", str(info.get("hostname") or "this PC"))[:40] or "this PC"
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, f"Full Sight report - {name} - {time.strftime('%Y-%m-%d %H%M')}.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(render_html(v, journal, info, self.version))
        try:
            subprocess.Popen(f'explorer.exe /select,"{path}"')
        except OSError:
            pass
        return {"ok": True, "msg": f"Report saved: {os.path.basename(path)}", "path": path}


def _day(t) -> str:
    return time.strftime("%d %B %Y", time.localtime(t)) if t else "-"


def render_html(v: dict, journal: list[dict], info: dict, version: str) -> str:
    """The report. Plain HTML and inline CSS: no script, no font, no picture fetched from anywhere."""
    e = lambda s: html.escape(str(s if s is not None else ""), quote=True)  # noqa: E731
    first_t, now_t = v["first"]["t"], v["now"]["t"]
    rows = "".join(
        f"<tr><td>{e(r['label'])}</td><td>{e(r['then'])}</td><td>{e(r['now'])}</td>"
        f"<td class='{'good' if r['better'] else 'bad' if r['better'] is False else ''}'>{e(r['change'])}</td></tr>"
        for r in v["rows"])
    applied = [x for x in sorted(journal, key=lambda x: -x.get("t", 0)) if x.get("status") == "applied"][:60]
    changes = "".join(f"<li><span>{e(_day(x.get('t')))}</span> {e(x.get('label'))}</li>" for x in applied) \
        or "<li>Nothing is in effect: every change Full Sight made has been undone, or it made none.</li>"
    better = sum(1 for r in v["rows"] if r["better"])
    worse = sum(1 for r in v["rows"] if r["better"] is False)
    fc = v["changes"]["first_t"]
    since = (f"Full Sight first measured this PC on {_day(first_t)}."
             + (f" It had first changed something here on {_day(fc)}, before it began measuring (version 1.2.0)."
                if fc and fc < first_t - 3600 else ""))
    pc = [("Computer", info.get("hostname")), ("Windows", f"{info.get('os') or ''} {info.get('os_ver') or ''}".strip()),
          ("Processor", info.get("cpu")), ("Memory", info.get("ram_text"))]
    pcrows = "".join(f"<tr><th>{e(k)}</th><td>{e(val)}</td></tr>" for k, val in pc if val)
    basis = "the last 24 hours" if v["basis"].get("now") == "24h" else "the last few minutes"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Full Sight report: {e(info.get('hostname') or 'this PC')}</title>
<style>
body{{font:15px/1.55 system-ui,"Segoe UI",sans-serif;color:#1b2230;background:#fff;margin:0;padding:32px;max-width:900px}}
h1{{font-size:26px;margin:0 0 4px}} h2{{font-size:17px;margin:28px 0 8px;border-bottom:1px solid #dde3ec;padding-bottom:4px}}
.sub{{color:#5b6677;margin:0 0 18px}} table{{border-collapse:collapse;width:100%}}
td,th{{text-align:left;padding:7px 10px;border-bottom:1px solid #eef1f5;vertical-align:top}}
thead th{{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:#5b6677}}
.pc th{{width:140px;color:#5b6677;font-weight:600}} .good{{color:#0b7d0b;font-weight:600}} .bad{{color:#b3261e;font-weight:600}}
ul{{padding-left:18px}} li span{{color:#5b6677;display:inline-block;min-width:130px}} .note{{color:#5b6677;font-size:13px}}
.sum{{font-size:16px;margin:10px 0 0}} footer{{margin-top:32px;color:#5b6677;font-size:12px}}
@media print{{body{{padding:0}}}}
</style></head><body>
<h1>Full Sight report: {e(info.get('hostname') or 'this PC')}</h1>
<p class="sub">Then: {e(_day(first_t))} &middot; Now: {e(_day(now_t))} &middot; Made by Full Sight {e(version)}</p>
<table class="pc">{pcrows}</table>
<h2>Then and now</h2>
<p class="sum">{better} measure{'' if better == 1 else 's'} got better and {worse} got worse.</p>
<table><thead><tr><th>Measure</th><th>Then</th><th>Now</th><th>Change</th></tr></thead><tbody>{rows}</tbody></table>
<p class="note">{e(since)} Typical values are averages over {e(basis)}, so they depend on what the PC was doing. Start-up time is
Windows' own measurement of the last boot. "Not measured" means Full Sight had no reading then or now (start-up time
needs admin rights), so that row compares nothing.</p>
<h2>What Full Sight changed ({v['changes']['in_effect']} in effect, {v['changes']['undone']} undone)</h2>
<ul>{changes}</ul>
<p class="note">Each one is in Full Sight's CHANGES tab, and most can be undone there with one click.</p>
<footer>Full Sight is free, open-source software for one Windows PC, by Sletcher Systems: github.com/Sletch/full-sight.
This report was made on this PC and stays on it until you send it.</footer>
</body></html>
"""
