"""Games keep their frame rate with Full Sight running (2026-12-11).

A League of Legends player's frame rate fell to about 35 with Full Sight running. The likely cause, checked here on real
processes: Windows gives a program started by a Below-normal program the same Below-normal priority, so a launcher that
Foreground Boost slowed in the background started the game client, and the match, at Below normal.

1. Windows really does pass Below normal on to a child, and to its child (the premise, on this PC).
2. Foreground Boost never slows a game launcher, anti-cheat or streaming app (Riot, League, Vanguard, Streamlabs...).
3. Anything started by a program Boost slowed goes back to normal - the child and the grandchild - while a program that
   was already running before its parent was slowed is left as it is. The repair carries on after Boost is turned off.
4. The engine's worker threads run one notch below normal; the process itself stays normal, so programs it opens don't
   inherit a low priority.
Only processes this test starts are touched.
"""
import os
import subprocess
import sys
import tempfile
import threading
import time

import psutil

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine import balance, winapi  # noqa: E402

BELOW, NORMAL = psutil.BELOW_NORMAL_PRIORITY_CLASS, psutil.NORMAL_PRIORITY_CLASS
# The real interpreter: a venv's python.exe on Windows is a redirector that starts it as a child of its own, which
# would put an extra program between each parent and child here.
PY = getattr(sys, "_base_executable", None) or sys.executable
tmp = tempfile.mkdtemp(prefix="fs-gamefps-")
go = os.path.join(tmp, "go")
# A "launcher": waits for the go file, then starts a "client", which at once starts a "match". Each sleeps after.
MATCH = "import time; time.sleep(60)"
CLIENT = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {MATCH!r}]); time.sleep(60)"
LAUNCHER = (f"import os, subprocess, sys, time\nwhile not os.path.exists({go!r}): time.sleep(0.05)\n"
            f"subprocess.Popen([sys.executable, '-c', {CLIENT!r}])\ntime.sleep(60)")
procs = []


def spawn(code):
    p = subprocess.Popen([PY, "-c", code])
    procs.append(p)
    return psutil.Process(p.pid)


def kids(p, n, secs=10.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        k = p.children(recursive=True)
        if len(k) >= n:
            return sorted(k, key=lambda x: x.create_time())
        time.sleep(0.05)
    raise AssertionError(f"expected {n} child processes of {p.pid}")


def snapshot(ps):
    """meta and rows the way the engine hands them to Booster.tick."""
    me = psutil.Process().username()
    meta = {p.pid: {"pid": p.pid, "name": f"fake-{i}.exe", "fn": f"Fake {i}", "user": me, "ct": p.create_time(), "cmd": ""}
            for i, p in enumerate(ps)}
    rows = {p.pid: ((p.pid, p.ppid()), 0.0, 0) for p in ps}
    return meta, rows


try:
    # ------------------------------------------------------------ 2. never slowed
    for name in ("riotclientservices.exe", "leagueclient.exe", "leagueclientux.exe", "league of legends.exe", "vgc.exe",
                 "streamlabs desktop.exe", "streamlabs obs.exe", "steam.exe", "epicgameslauncher.exe", "obs64.exe",
                 "discord.exe", "easyanticheat.exe"):
        assert name in balance.NEVER_TOUCH, name

    # ------------------------------------------------------------ 1 + 3. the inheritance, and its repair
    events = []
    b = balance.Booster(os.getpid(), lambda kind, sev, msg: events.append(msg))
    b.set(True)
    launcher = spawn(LAUNCHER)
    already = spawn(f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {MATCH!r}]); time.sleep(60)")
    old_child = kids(already, 1)[0]
    old_child.nice(BELOW)  # it chose Below normal itself, before Full Sight slowed its parent
    meta, rows = snapshot([launcher, already, old_child])
    b.tick(time.time(), meta, {launcher.pid: 50.0, already.pid: 50.0}, False, rows)  # both busy in the background
    assert launcher.nice() == BELOW and already.nice() == BELOW, "Boost slowed the two busy background programs"
    assert launcher.pid in b.tainted and already.pid in b.tainted

    open(go, "w").close()  # the slowed launcher starts the client, which starts the match
    client, match = kids(launcher, 2)
    assert client.nice() == BELOW and match.nice() == BELOW, \
        "premise: Windows passes Below normal on to the child and the grandchild"

    meta, rows = snapshot([launcher, already, old_child, client, match])
    b.last = 0
    b.tick(time.time(), meta, {launcher.pid: 50.0, already.pid: 50.0}, False, rows)
    assert client.nice() == NORMAL and match.nice() == NORMAL, "the client and the match are back to normal"
    assert old_child.nice() == BELOW, "a program that was running before its parent was slowed is left as it is"
    assert b.repaired == 2 and len([e for e in events if "back to normal priority" in e]) == 2, events

    # turned off: everything Boost slowed is back, and the repair still runs for anything started meanwhile
    b.set(False)
    assert launcher.nice() == NORMAL and already.nice() == NORMAL
    assert b.tainted, "the repair carries on after the boost is off, until the slowed programs close"
    launcher.nice(BELOW)  # as if it had started another program in the last two seconds while still slow
    late = psutil.Process(subprocess.Popen([PY, "-c", MATCH]).pid)
    procs.append(late)
    meta, rows = snapshot([launcher, already, late])
    rows[late.pid] = ((late.pid, launcher.pid), 0.0, 0)  # started by the launcher
    late.nice(BELOW)
    b.last = 0
    b.tick(time.time(), meta, {}, False, rows)
    assert late.nice() == NORMAL, "after the boost is off, a straggler is still repaired"
    launcher.nice(NORMAL)

    # ------------------------------------------------------------ 4. the engine's own threads
    seen = {}

    def worker():
        winapi.step_back()
        seen["t"] = winapi.thread_priority()

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert seen["t"] == winapi.THREAD_PRIORITY_BELOW_NORMAL, seen
    assert winapi.thread_priority() == 0, "only the thread that asked steps back"
    assert psutil.Process().nice() == NORMAL, "the process stays normal, so programs it opens are normal too"
finally:
    for p in procs:
        try:
            for k in psutil.Process(p.pid).children(recursive=True):
                k.kill()
            p.kill()
        except (psutil.NoSuchProcess, AttributeError):
            pass

print("ALL GAME FPS TESTS PASSED")
