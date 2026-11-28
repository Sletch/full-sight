"""The svchost 'hosts no service' check: quiet while it is short, low when the file and parent are real, re-checked before alerting."""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import collector, winapi  # noqa: E402

tmp = tempfile.mkdtemp(prefix="fs-idle-")
c = collector.Engine(data_dir=tmp)
now = time.time()
ft = lambda t: int(t * 1e7) + winapi.FILETIME_EPOCH  # noqa: E731


def row(pid, ppid, name, started):
    # (pid, ppid, name, threads, handles, ?, ?, create_ft, cpu_time, ram, ...) - only 0, 1, 2, 7, 9 matter here
    return ((pid, ppid, name, 1, 1, 0, 0, ft(started), 0, 1000, 0, 0, 0, 0, 0), 0.0, 0.0)


SVC32 = r"C:\Windows\System32\svchost.exe"
c.rows = {700: row(700, 600, "services.exe", now - 9000), 600: row(600, 500, "wininit.exe", now - 9000),
          4936: row(4936, 700, "svchost.exe", now - 400),    # genuine file + parent, but no service
          5000: row(5000, 700, "svchost.exe", now - 30)}     # brand new: starting up
c.meta = {pid: {"name": r[0][2], "exe": SVC32 if r[0][2] == "svchost.exe" else "x", "flags": []} for pid, r in c.rows.items()}
c.svc_by_pid, c.svc_info = {}, {}
fresh = []
winapi.enum_services = lambda: fresh   # the 'look again right now' answer


def alerts():
    return {k: a["sev"] for k, a in c.alerts.items() if k.startswith("host:")}


c._host_checks(now)
assert alerts() == {}, "first sighting: never alert"
c._host_checks(now + 15)
assert alerts() == {}, "15 s later: still too soon"
fresh = [{"pid": 4936, "state": 4, "name": "BITS"}]  # the fresh look shows it DOES host a service now
c._host_checks(now + 60)
assert alerts() == {}, "fresh look shows a service: no alert"
fresh = []
c._host_checks(now + 75)
a = alerts()
assert list(a.values()) == ["low"] and any(":4936:" in k for k in a), a
print("idle genuine host ->", a)

# the same with a wrong path (masquerade flag) -> med
c.alerts.clear()
c.meta[4936]["flags"] = ["masq"]
c._host_checks(now + 90)
assert list(alerts().values()) == ["med"], alerts()

# the young one never alerted; once it hosts a service its idle timer resets
assert not any(":5000:" in k for k in alerts())
c.svc_by_pid = {5000: ["Dnscache"]}
c._host_checks(now + 100)
assert all(k[0] != 5000 for k in c.host_idle), c.host_idle

# a wrong parent is still high, straight away
c.alerts.clear()
c.meta[4936]["flags"] = []
c.rows[4936] = row(4936, 1234, "svchost.exe", now - 400)
c.rows[1234] = row(1234, 1, "evil.exe", now - 500)
c.meta[1234] = {"name": "evil.exe", "exe": "x", "flags": []}
c._host_checks(now + 110)
assert list(alerts().values()) == ["high"], alerts()
print("ALL IDLE-HOST TESTS PASSED")
