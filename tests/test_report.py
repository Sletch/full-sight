"""THEN AND NOW: the first measurement of this PC, now, and the report file (engine/report.py).

1. SYSTEM HP here is the top bar's own formula (read from core.js, so the two cannot drift apart).
2. Each measure says which way it went, in words, and only compares when both ends were measured.
3. The first measurement is taken once; one a day is kept; NEW STARTING POINT moves "then" to now.
4. The report file escapes everything in it and fetches nothing: no script, no link to load.
5. The real engine measures this PC (no admin here, so no start-up time).
Nothing here changes Windows; the report is written to a temp folder and Explorer is not opened.
"""
import json
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from engine import report  # noqa: E402
from engine.report import METRICS, Report, compare, hp_from, render_html  # noqa: E402

report.subprocess.Popen = lambda *a, **k: None  # never open Explorer from a test

# ---------------------------------------------------------------- 1. the top bar's HP
core = open(os.path.join(ROOT, "web", "js", "core.js"), encoding="utf-8").read()
assert "Math.round(100 - s.cpu * 0.6 - Math.max(0, s.mem[3] - 50) * 0.8)" in core, "the top bar's HP formula changed"
for cpu, ram, hp in ((0, 40, 100), (10, 50, 94), (50, 90, 38), (100, 100, 0), (20, 75, 68)):
    assert hp_from(cpu, ram) == hp, (cpu, ram, hp_from(cpu, ram))

# ---------------------------------------------------------------- 2. then and now, in words
then = {"hp": 64, "boot_s": 58.2, "startup": 14, "services": 142, "free_gb": 22.1, "posture": [9, 14], "doors": 7,
        "doctor": [6, 12], "alerts": 3, "cpu": 23.0, "ram": 78.0}
now = {"hp": 81, "boot_s": 31.0, "startup": 6, "services": 118, "free_gb": 41.7, "posture": [13, 14], "doors": 7,
       "doctor": [5, 12], "alerts": 0, "cpu": 11.0, "ram": 78.3}
rows = {r["key"]: r for r in compare(then, now)}
assert list(rows) == [m[0] for m in METRICS]
assert rows["hp"]["better"] is True and rows["hp"]["change"] == "17 points higher", rows["hp"]
assert rows["boot_s"]["better"] is True and rows["boot_s"]["change"] == "27 s faster", rows["boot_s"]
assert rows["startup"]["better"] is True and rows["startup"]["change"] == "8 fewer"
assert rows["free_gb"]["better"] is True and rows["free_gb"]["change"] == "19.6 GB more", rows["free_gb"]
assert rows["posture"]["better"] is True and rows["posture"]["then"] == "9 of 14" and rows["posture"]["change"] == "4 more passed"
assert rows["doctor"]["better"] is False and rows["doctor"]["change"] == "1 fewer passed", "a step back is said, not hidden"
assert rows["doors"]["better"] is None and rows["doors"]["change"] == "about the same"
assert rows["ram"]["better"] is None and rows["ram"]["change"] == "about the same", "0.3 points is noise"
assert rows["cpu"]["better"] is True and rows["cpu"]["change"] == "12 points lower"
gap = {r["key"]: r for r in compare(dict(then, boot_s=None), dict(now, startup=None))}
assert gap["boot_s"]["then"] == "not measured" and gap["boot_s"]["better"] is None and gap["boot_s"]["change"] == ""
assert gap["startup"]["now"] == "not measured" and gap["startup"]["better"] is None

# ---------------------------------------------------------------- 3. once, daily, and a new starting point
tmp = tempfile.mkdtemp(prefix="fs-report-")
facts = {"v": dict(then)}
info = {"hostname": "MOM-PC<script>alert(1)</script>", "os": "Windows 10 Home", "os_ver": "22H2",
        "cpu": "Intel(R) Core(TM) i5-4590", "ram_text": "8 GB"}
r = Report(tmp, lambda: facts["v"], info=lambda: info, version="1.2.0", folder=os.path.join(tmp, "Reports"))
assert r.view([])["first"] is None and r.view([])["rows"] == [], "no measurement, no comparison"
assert r.save_html([])["ok"] is False, "no report before the first measurement"
assert r.ensure_first() is True and r.ensure_first() is False, "the first measurement is taken once"
assert json.load(open(os.path.join(tmp, "report.json")))["first"]["hp"] == 64, "and kept"
facts["v"] = dict(now)
assert r.daily() is True and r.daily() is False, "one a day"
first_t = r.d["first"]["t"]
journal = [{"t": first_t - 86400 * 9, "label": "Turned off Fast Startup", "status": "applied"},
           {"t": first_t + 60, "label": "Removed <b>OldApp</b>", "status": "applied"},
           {"t": first_t + 120, "label": "Stopped Xbox services", "status": "undone"}]
v = Report(tmp, lambda: facts["v"], info=lambda: info, version="1.2.0", folder=os.path.join(tmp, "Reports")).view(journal)
assert v["first"]["t"] == first_t and len(v["rows"]) == len(METRICS), "a restart of Full Sight keeps THEN"
assert v["changes"] == {"in_effect": 2, "undone": 1, "first_t": first_t - 86400 * 9}

# ---------------------------------------------------------------- 4. the report file
res = r.save_html(journal)
assert res["ok"] and os.path.isfile(res["path"]) and res["path"].startswith(os.path.join(tmp, "Reports")), res
page = open(res["path"], encoding="utf-8").read()
assert "<script" not in page.lower(), "nothing in the report runs"
assert not re.search(r"""(src|href)\s*=\s*["']?https?:""", page, re.I), "nothing in the report is fetched"
assert "MOM-PC&lt;script&gt;" in page and "&lt;b&gt;OldApp&lt;/b&gt;" in page, "everything in it is escaped"
assert "17 points higher" in page and "27 s faster" in page and "Turned off Fast Startup" in page
assert "before it began measuring" in page, "a change older than the first measurement is said to be"
assert "Stopped Xbox services" not in page, "only changes still in effect are listed as changes"
assert "MOM-PC" in os.path.basename(res["path"]) and "<" not in os.path.basename(res["path"]), "a safe file name"

assert r.restart()["ok"] and r.d["first"]["hp"] == 81 and r.d["previous_first"]["hp"] == 64, "NEW STARTING POINT"

# ---------------------------------------------------------------- 5. the real engine
from engine import collector  # noqa: E402
eng = collector.Engine(mode="eco", data_dir=os.path.join(tmp, "engine"))
eng.doctor.refresh = lambda force=False: None  # the PC doctor's PowerShell probe is slow and not what this tests
f = eng.report_facts()
for key, *_ in METRICS:
    assert key in f, key
assert f["boot_s"] is None or not eng.admin, "start-up time is admin-only"
assert f["free_gb"] and f["free_gb"] > 0 and isinstance(f["doors"], int) and f["procs"] >= 0, f
# "Doors open to your network" is the PORTS badge's number, counted the same way (core.js: state 'open', proto + port).
assert "t.listen.filter(l => l[5] === 'open').map(l => l[1] + l[3])" in core, "the PORTS badge counts doors differently now"
eng.last_listen = [[1, "T", "0.0.0.0", 445, "all", "open"], [1, "T", "::", 445, "all", "open"],
                   [2, "U", "0.0.0.0", 5353, "lan", "open"], [3, "U", "0.0.0.0", 61000, "all", "eph"],
                   [4, "T", "127.0.0.1", 9000, "local", "local"]]
assert eng.report_facts()["doors"] == 2, "one per protocol and port, open ones only"
assert eng.report_view()["first"] is None
eng.report.restart()
assert len(eng.report_view()["rows"]) == len(METRICS)
eng.stop()

print("ALL REPORT TESTS PASSED")
