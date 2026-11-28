"""Offered fixes only: a request the engine never offered is refused before anything runs."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import collector, fixer  # noqa: E402

tmp = tempfile.mkdtemp(prefix="fs-offer-")
eng = collector.Engine(data_dir=tmp)
roundtrip = lambda a: json.loads(json.dumps(a))  # noqa: E731  what the browser sends back

# 1. an unoffered admin action is refused - nothing runs
evil = r"C:\ProgramData\SomeVendor"
r = eng.act_fix("quarantine", {"path": evil})
assert not r["ok"] and r["msg"].startswith("Refused"), r
r = eng.act_fix("svc_delete", {"name": "MpsSvc"})
assert not r["ok"] and r["msg"].startswith("Refused"), r
r = eng.act_fix("allow", {"kind": "port", "proto": "TCP", "port": 3389})
assert not r["ok"] and r["msg"].startswith("Refused"), "opening a door must be offered first"

# 2. an offered fix passes the gate, after a JSON round trip (2.0 comes back as 2)
f = fixer.fix("reg_set", "Turn Fast Startup off", "", "safe", True, key="hiberboot", value=0.0, label="x")
assert fixer.offered(f["op"], roundtrip(f["args"]))
assert not fixer.offered("reg_set", {"key": "hiberboot", "value": 1, "label": "x"}), "different arguments = not offered"
assert not fixer.offered("reg_set", {"key": "something_else", "value": 0, "label": "x"})

# 3. the dashboard's own harmless ops are let through to their own checks
r = eng.act_fix("kill", {"pid": 999999})
assert not r["msg"].startswith("Refused"), r
r = eng.act_fix("quarantine_empty", {"path": r"C:\Windows"})
assert not r["ok"] and not r["msg"].startswith("Refused") and "quarantine" in r["msg"].lower(), r

# 4. a fix from a saved CLEANUP scan (an earlier engine run) still counts
with eng.cleanup.lock:
    eng.cleanup.r = {"state": "done", "orphans": [{"path": r"C:\Users\x\AppData\Local\OldThing",
                     "fixes": [{"op": "quarantine", "label": "Move to quarantine", "args": {"path": r"C:\Users\x\AppData\Local\OldThing", "label": "q"}}]}]}
assert eng.cleanup.has_fix("quarantine", {"path": r"C:\Users\x\AppData\Local\OldThing", "label": "q"})
assert not eng.cleanup.has_fix("quarantine", {"path": r"C:\Users\x\AppData\Local\Other", "label": "q"})
r = eng.act_fix("quarantine", {"path": r"C:\Users\x\AppData\Local\OldThing", "label": "q"})
assert not r["msg"].startswith("Refused"), r    # passes the gate; the op itself then says the path doesn't exist
print(r["msg"])
print("ALL OFFERED-ONLY TESTS PASSED")
