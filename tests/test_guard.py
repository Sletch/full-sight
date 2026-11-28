"""Self-guard: steps TURBO -> NORMAL -> ECO when Full Sight's own engine stays heavy; respects the user's pick for 10 min."""
import os
import sys
import tempfile
import time as _time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import collector  # noqa: E402

tmp = tempfile.mkdtemp(prefix="fs-guard-")
clock = [_time.time()]
real = _time.time
collector.time.time = lambda: clock[0]
try:
    c = collector.Engine(mode="turbo", data_dir=tmp)
    me = lambda cpu: ((c.pid, 1, "python.exe", 1, 1, 0, 0, 0, 0, 50_000_000), cpu, 0.0)  # noqa: E731

    def run(seconds, cpu):
        for _ in range(int(seconds)):
            clock[0] += 1
            c.rows[c.pid] = me(cpu)
            c._self_guard()

    evs = lambda: [e["m"] for e in c.new_events if e["k"] == "guard"]  # noqa: E731
    run(170, 20.0)
    assert c.mode == "turbo" and not evs(), "the first 3 minutes after a start are allowed to be busy"
    run(60, 20.0)
    assert c.mode == "normal", c.mode
    assert evs() and "TURBO to NORMAL" in evs()[0], evs()
    assert c._guard_view(clock[0])["auto"]["from"] == "turbo"
    run(60, 20.0)
    assert c.mode == "normal", "waits 90 s between steps"
    run(60, 20.0)
    assert c.mode == "eco", c.mode
    run(200, 20.0)
    assert c.mode == "eco" and "self:heavy" in c.alerts, "in ECO it can only say so"
    # you pick TURBO again: left alone for 10 minutes, even while heavy
    c.set_mode("turbo", by_user=True)
    run(590, 20.0)
    assert c.mode == "turbo", c.mode
    assert c._guard_view(clock[0])["hold"] > 0
    run(60, 20.0)
    assert c.mode == "normal", "after 10 minutes the guard steps in again"
    # light again: nothing happens, ever upward
    c.set_mode("eco", by_user=True)
    run(900, 0.4)
    assert c.mode == "eco", "it never steps back up by itself"
    v = c._guard_view(clock[0])
    assert v["cpu"] < 1 and v["lim"] == 3.0 and v["ram"] == 50_000_000, v
    print("events:", evs())
    print("ALL GUARD TESTS PASSED")
finally:
    collector.time.time = real
