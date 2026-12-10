"""The eye in the tray, and every way Full Sight stops.

1. The tray's Windows structures have Windows' own sizes (a wrong size and Shell_NotifyIcon refuses the icon).
2. The default browser: Windows 11's newer UserChoiceLatest wins over the older UserChoice key.
3. The tray window: a click opens the dashboard once (a double-click is not two windows), a notification doesn't
   crash it, and close() takes it down.
4. The real engine, on a spare port with a throwaway data folder: the power button's shutdown tells an open
   dashboard goodbye before the engine stops, and the engine exits by itself.
5. Started the way the Start menu starts it (--auto-exit) without a tray, it still stops once its window closes.
Nothing here changes Windows, and nothing shows on the desktop: part 3 records what the tray asks the shell for
instead of passing it on (2026-12-11: passed on, every test run put a real "Full Sight test" notification on screen).
"""
import ctypes
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from engine import desktop  # noqa: E402

# ---------------------------------------------------------------- 1. structure sizes
if ctypes.sizeof(ctypes.c_void_p) == 8:
    assert ctypes.sizeof(desktop.NOTIFYICONDATAW) == 976, ctypes.sizeof(desktop.NOTIFYICONDATAW)
    assert ctypes.sizeof(desktop.WNDCLASSEXW) == 80, ctypes.sizeof(desktop.WNDCLASSEXW)
    assert ctypes.sizeof(desktop._STARTUPINFOW) == 104, ctypes.sizeof(desktop._STARTUPINFOW)
    assert ctypes.sizeof(desktop._PROCESS_INFORMATION) == 24

# ---------------------------------------------------------------- 2. which browser
real_reg, real_isfile = desktop._reg_str, desktop.os.path.isfile
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
FAKE = {
    (desktop._ASSOC + r"\UserChoiceLatest\ProgId", "ProgId"): "ChromeHTML",
    (desktop._ASSOC + r"\UserChoice", "ProgId"): "MSEdgeHTM",
    (r"ChromeHTML\shell\open\command", ""): f'"{CHROME}" --single-argument %1',
    (r"MSEdgeHTM\shell\open\command", ""): f'"{EDGE}" --single-argument %1',
}
try:
    desktop._reg_str = lambda root, path, name: FAKE.get((path, name))
    desktop.os.path.isfile = lambda p: p in (CHROME, EDGE)
    assert desktop.default_browser() == CHROME, "UserChoiceLatest is the choice Windows 11 uses now"
    del FAKE[(desktop._ASSOC + r"\UserChoiceLatest\ProgId", "ProgId")]
    assert desktop.default_browser() == EDGE, "without UserChoiceLatest, UserChoice still answers"
finally:
    desktop._reg_str, desktop.os.path.isfile = real_reg, real_isfile
url = "http://127.0.0.1:1984/"
assert desktop.app_window(url, CHROME) == [CHROME, f"--app={url}", desktop.WINDOW_SIZE]
assert desktop.app_window(url, r"C:\Program Files\Mozilla Firefox\firefox.exe") is None, "Firefox gets a tab"
assert desktop.app_window(url, None) is None

# ---------------------------------------------------------------- 3. the tray window
# What the tray asks the shell for (add the eye, show a notification, take the eye out) is recorded and answered
# "done", never passed to Windows: a test must not put an icon or a notification on somebody's screen.
asked = []


def fake_shell(msg, nid):
    n = nid._obj
    asked.append((msg, n.uFlags, n.szInfoTitle, n.szInfo))
    return True


desktop._Shell_NotifyIconW = fake_shell
opened, stopped = [], []
tmp = tempfile.mkdtemp(prefix="fs-tray-")
settings = desktop.Settings(tmp)
assert settings.get("keep", True) is True, "keep running is the default"
tray = desktop.Tray("Full Sight test", os.path.join(ROOT, "web", "img", "fullsight.ico"),
                    on_open=lambda: opened.append(time.monotonic()), on_stop=lambda: stopped.append(1), keep=settings)
assert tray.start(), "the tray window was not created"
hwnd = tray.hwnd
post = desktop._PostMessageW


def wait(cond, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end and not cond():
        time.sleep(0.05)
    return cond()


post(hwnd, desktop.WM_TRAY, 0, desktop.NIN_SELECT)
assert wait(lambda: len(opened) == 1), "a click on the eye opens the dashboard"
post(hwnd, desktop.WM_TRAY, 0, desktop.WM_LBUTTONDBLCLK)
time.sleep(0.4)
assert len(opened) == 1, "the double-click that follows a click opens no second window"
assert tray.keep_running() == tray.shown, "keeps running only while the eye is really in the tray"
settings.set("keep", False)
assert not tray.keep_running() and desktop.Settings(tmp).get("keep") is False, "the choice is saved"
tray.notify("Full Sight test", "a notification must not crash the tray")
assert wait(lambda: any(m == desktop.NIM_MODIFY and f & desktop.NIF_INFO for m, f, *_ in asked)), \
    "notify() hands the notification to the tray's own thread, which asks the shell for it"
assert any(t == "Full Sight test" and i == "a notification must not crash the tray"
           for m, f, t, i in asked if f & desktop.NIF_INFO), asked
tray.close()
assert wait(lambda: tray.hwnd is None) and not tray.shown, "close() takes the eye out and ends the window"
assert asked[0][0] == desktop.NIM_ADD and any(m == desktop.NIM_DELETE for m, *_ in asked), "added, then taken out"
assert not stopped


# ---------------------------------------------------------------- 4 + 5. the real engine
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(extra):
    port = free_port()
    data = tempfile.mkdtemp(prefix="fs-tray-engine-")
    with open(os.path.join(data, "desktop.json"), "w") as f:
        json.dump({"told": True}, f)  # no "still running" notification from a test
    p = subprocess.Popen([sys.executable, os.path.join(ROOT, "server.py"), "--port", str(port), "--no-browser",
                          "--mode", "eco", "--data", data] + extra,
                         cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace")
    for _ in range(240):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            c.request("GET", "/api/health")
            if json.loads(c.getresponse().read()).get("app") == "fullsight":
                return p, port
        except (OSError, ValueError):
            pass
        if p.poll() is not None:
            raise AssertionError("the engine exited at start:\n" + p.stdout.read()[-2000:])
        time.sleep(0.25)
    p.kill()
    raise AssertionError("the engine did not answer within a minute")


def token(port) -> str:
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("GET", "/")
    m = re.search(r'FS_TOKEN = "([^"]+)"', c.getresponse().read().decode())
    assert m, "no token in the page"
    return m.group(1)


def stream(port):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request("GET", "/api/stream")
    r = c.getresponse()
    assert r.status == 200
    return c, r


def events(r, until, secs=20.0):
    """Event names off the stream, until `until` arrives or time runs out."""
    seen, end = [], time.monotonic() + secs
    while time.monotonic() < end:
        try:
            line = r.fp.readline()
        except OSError:  # the engine went away without a word: the caller's assert says what was missing
            break
        if not line:
            break
        if line.startswith(b"event: "):
            seen.append(line[7:].strip().decode())
            if seen[-1] == until:
                break
    return seen


# 4. the power button: goodbye first, then the engine stops by itself
p, port = start(["--no-tray"])
try:
    conn, r = stream(port)
    assert "hello" in events(r, "hello"), "an open dashboard gets its hello"
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("POST", "/api/action", body=json.dumps({"action": "shutdown"}),
              headers={"Content-Type": "application/json", "X-FS-Token": token(port)})
    res = json.loads(c.getresponse().read())
    assert res["ok"], res
    assert "bye" in events(r, "bye"), "the open dashboard is told goodbye, so it can close its own window"
    assert p.wait(20) == 0, "the engine exits by itself after the power button"
    out = p.stdout.read()
    assert "the power button - stopping Full Sight" in out and "Full Sight stopped" in out, out[-1500:]
finally:
    if p.poll() is None:
        p.kill()

# 5. the Start-menu launch without a tray: the engine stops once its window has been closed for the grace
p, port = start(["--no-tray", "--auto-exit", "1"])
try:
    conn, r = stream(port)
    assert "hello" in events(r, "hello")
    time.sleep(4)  # the watcher looks every three seconds: let it see the window open
    r.close()  # the response holds the socket too: closing only the connection would leave the window "open"
    conn.close()
    assert p.wait(30) == 0, "with no tray to keep it, closing the window stops Full Sight"
    out = p.stdout.read()
    assert "the dashboard was closed - stopping Full Sight" in out, out[-1500:]
finally:
    if p.poll() is None:
        p.kill()

print("ALL TRAY TESTS PASSED")
