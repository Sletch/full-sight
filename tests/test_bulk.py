"""END SELECTED and the way back from SLOW: what bulk ending never takes, and the priority memory."""
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import collector, fixer, kb  # noqa: E402

skip = collector.Engine.bulk_skip
base = dict(safe="ok", name="x.exe", cat="app", flags=[], svcs=[], co="", exe="")

# 1. bulk ending never takes Windows, security software, VPNs or service hosts - however they were ticked
assert not skip(dict(base, name="SomeChatApp.exe", co="Example Inc.")), "an ordinary app can be ended in bulk"
assert skip(dict(base, name="csrss.exe", safe="crit"))
assert skip(dict(base, name="explorer.exe", safe="sys"))
for vpn in kb.VPN_PROCS:  # every VPN Full Sight knows, by name alone and installed where VPNs install, even uncategorised
    assert skip(dict(base, name=vpn)), vpn
    assert skip(dict(base, name=vpn, exe=os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "VPN", vpn))), vpn
assert skip(dict(base, name="wireguard.exe", cat="sec", flags=["vpn"], exe=r"C:\Program Files\WireGuard\wireguard.exe"))
assert skip(dict(base, name="agent.exe", cat="sec")), "security software"
assert skip(dict(base, name="svc.exe", cat="svc", svcs=[{"n": "SomeService"}])), "programs that host services"
assert "kill_many" in fixer.CLIENT_OPS, "END SELECTED goes through the confirmed-fix path"

# 2. a real process: SLOW remembers where it started, the way back forgets it, END SELECTED ends it
eng = collector.Engine(data_dir=tempfile.mkdtemp(prefix="fs-bulk-"))
p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
try:
    for _ in range(40):  # wait until the engine has seen it
        eng.tick()
        if p.pid in eng.meta:
            break
        time.sleep(0.25)
    m = eng.meta[p.pid]
    m["safe"], m["cat"], m["svcs"], m["flags"] = "ok", "app", [], []  # it's an ordinary program of ours, whatever the kb says
    r = eng.act_priority(p.pid, m["ct"], "below")
    assert r["ok"], r
    assert eng.prio_set[p.pid]["was"] == "normal" and eng.prio_set[p.pid]["level"] == "below", eng.prio_set
    ev = [e for e in eng.events if e["k"] == "prio"][-1]
    assert ev["p"] == p.pid and ev["lv"] == "below" and ev["was"] == "normal", "the feed's UNDO needs these"
    r = eng.act_priority(p.pid, m["ct"], "idle")
    assert eng.prio_set[p.pid]["was"] == "normal", "where it started survives a second change"
    r = eng.act_priority(p.pid, m["ct"], "normal")
    assert r["ok"] and p.pid not in eng.prio_set, "back where it started: nothing left to undo"
    r = eng.act_kill_many([{"pid": p.pid, "ct": m["ct"]}])
    assert r["ok"], r
    p.wait(timeout=10)
    r = eng.act_kill_many([{"pid": 4, "ct": None}, {"pid": 999999}])
    assert not r["ok"], "nothing endable in the list"
finally:
    if p.poll() is None:
        p.kill()
print("ALL BULK + PRIORITY TESTS PASSED")
