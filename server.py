"""FULL SIGHT - a real-time SOC + NOC for this one PC.

    python server.py              start the engine + open the dashboard
    python server.py --no-browser start without opening a window
    python server.py --mode eco   gentler refresh rate for old CPUs
    pythonw server.py --auto-exit 60
                                  what FullSight.bat runs: no console window, the eye in the tray, and the
                                  dashboard window; closing the window leaves Full Sight in the tray unless
                                  its tray menu says otherwise, and then it stops a minute later
    python server.py --no-tray    no tray icon (a test or preview copy on another port never shows one)

Listens on 127.0.0.1 only. Nothing leaves this machine.
"""
from __future__ import annotations

import argparse
import hmac
import http.server
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

# Started by pythonw.exe (FullSight.bat does this) there is no console, so everything that would be printed -
# the banner, errors, crash traces - goes to data/engine.log instead. Set up before the engine imports so even
# an import error (say psutil missing) lands in the log.


def _home_data() -> str:
    """Where this copy keeps its data: data\\ next to Full Sight. Installed in Program Files, only an admin engine can
    write there - which keeps the undo journal safe from other programs - so a LIMITED (no admin) engine uses a
    per-user folder instead. launch.ps1 looks in both."""
    for d in (os.path.join(ROOT, "data"),
              os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Full Sight", "data")):
        try:
            os.makedirs(d, exist_ok=True)
            probe = os.path.join(d, f".probe-{os.getpid()}")
            with open(probe, "w"):
                pass
            os.remove(probe)
            return d
        except OSError:
            continue
    return os.path.join(ROOT, "data")


HOME_DATA = _home_data()
WINDOWLESS = sys.stdout is None or sys.stderr is None
if WINDOWLESS:
    _log_path = os.path.join(HOME_DATA, "engine.log")
    try:
        if os.path.getsize(_log_path) > 1_000_000:
            os.replace(_log_path, _log_path + ".old")
    except OSError:
        pass
    sys.stdout = sys.stderr = open(_log_path, "a", encoding="utf-8", errors="replace", buffering=1)

from engine import desktop, winapi  # noqa: E402
from engine.collector import VERSION, Engine  # noqa: E402

WEB = os.path.join(ROOT, "web")
URL_FILE = os.path.join(HOME_DATA, "url.txt")
CTYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
          ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json",
          ".woff2": "font/woff2"}


class FSServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False
    # The page fetches ~15 files at once. Python's default queue is 5 and Windows answers overflow with
    # "connection refused", which can leave tabs missing while the engine's first heavy tick runs.
    request_queue_size = 64
    engine: Engine
    token: str
    hosts: set
    origins: set
    stop: "callable"  # stop_all for this server: the power button, the tray and the window watcher all end there


class Handler(http.server.BaseHTTPRequestHandler):
    server: FSServer
    server_version = "FullSight"
    sys_version = ""

    def log_message(self, fmt, *args):  # keep the console clean
        pass

    # ------------------------------------------------------------------ plumbing
    def _send(self, code: int, body: bytes, ctype: str = "application/json", cache: bool = False) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=60" if cache else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj) -> None:
        body = obj.encode("utf-8") if isinstance(obj, str) else json.dumps(obj, default=str).encode("utf-8")
        self._send(200, body)

    def _host_ok(self) -> bool:
        # Blocks DNS-rebinding: only our own host names are served.
        return self.headers.get("Host", "") in self.server.hosts

    # ------------------------------------------------------------------ GET
    def do_GET(self) -> None:
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        u = urllib.parse.urlsplit(self.path)
        path = u.path
        q = urllib.parse.parse_qs(u.query)
        eng = self.server.engine
        try:
            if path in ("/", "/index.html"):
                return self._index()
            if path == "/api/stream":
                return self._stream()
            if path == "/api/health":
                return self._json({"app": "fullsight", "version": VERSION, "admin": eng.admin})
            if path == "/api/slow":
                return self._json(eng.slow_payload())
            if path == "/api/proc":
                return self._json(eng.proc_detail(int(q.get("pid", ["0"])[0])))
            if path == "/api/meta":
                pids = [int(x) for x in q.get("pids", [""])[0].split(",") if x.isdigit()][:500]
                return self._json(eng.meta_for(pids))
            if path == "/api/changes":
                return self._json({"items": eng.fixer.journal.recent(300), "admin": eng.admin})
            if path == "/api/fortress":
                return self._json(eng.fortress_status())
            if path == "/api/door":
                proto = "U" if q.get("proto", ["T"])[0].upper().startswith("U") else "T"
                return self._json(eng.door_detail(proto, int(q.get("port", ["0"])[0]), int(q.get("pid", ["0"])[0])))
            if path == "/api/snoozed":
                return self._json(eng.snoozed_list())
            if path == "/api/advisor":
                return self._json(eng.advisor_report())
            if path == "/api/cleanup":
                return self._json(eng.cleanup.view())
            if path == "/api/records":
                return self._json(eng.records_view())
            if path == "/api/balance":
                return self._json(eng.balance_view())
            if path == "/api/saferoom":
                return self._json(eng.saferoom_view())
            if path == "/api/streamkit":
                return self._json(eng.streamkit.view())
            if path == "/api/report":
                return self._json(eng.report_view())
            if path == "/api/flow":
                ips = [x for x in q.get("ips", [""])[0].split(",") if x][:32]
                return self._json(eng.flow_view(ips, int(q.get("since", ["0"])[0] or 0)))
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            if path == "/favicon.ico":
                return self._static("img/eye.svg")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except ValueError:
            return self._send(400, b'{"error":"bad request"}')
        return self._send(404, b"not found", "text/plain")

    def _index(self) -> None:
        with open(os.path.join(WEB, "index.html"), "r", encoding="utf-8") as f:
            html = f.read().replace("__FS_TOKEN__", self.server.token)
        self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def _static(self, rel: str) -> None:
        rel = urllib.parse.unquote(rel)
        full = os.path.normpath(os.path.join(WEB, rel))
        ext = os.path.splitext(full)[1].lower()
        if not full.startswith(WEB + os.sep) or ext not in CTYPES or not os.path.isfile(full):
            return self._send(404, b"not found", "text/plain")
        with open(full, "rb") as f:
            self._send(200, f.read(), CTYPES[ext])

    def _stream(self) -> None:
        eng = self.server.engine
        q = eng.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"retry: 2000\n\n")
            self._sse("hello", eng.hello())
            if eng.last_data:
                self._sse("tick", eng.last_data)
            while eng.running:
                try:
                    ev, data = q.get(timeout=15)
                except queue.Empty:
                    self.wfile.write(b": keep-alive\n\n")
                    continue
                self._sse(ev, data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            eng.unsubscribe(q)

    def _sse(self, ev: str, data: str) -> None:
        self.wfile.write(f"event: {ev}\ndata: {data}\n\n".encode("utf-8"))

    # ------------------------------------------------------------------ POST (actions)
    def do_POST(self) -> None:
        if not self._host_ok():
            return self._send(403, b'{"ok":false,"msg":"forbidden"}')
        origin = self.headers.get("Origin")
        if origin is not None and origin not in self.server.origins:
            return self._send(403, b'{"ok":false,"msg":"bad origin"}')
        if not hmac.compare_digest(self.headers.get("X-FS-Token", ""), self.server.token):
            return self._send(403, b'{"ok":false,"msg":"bad token - reload the page"}')
        if urllib.parse.urlsplit(self.path).path != "/api/action":
            return self._send(404, b'{"ok":false}')
        try:
            n = min(int(self.headers.get("Content-Length", "0")), 65536)
            body = json.loads(self.rfile.read(n) or b"{}")
            res = self._action(body)
        except (ValueError, KeyError, TypeError) as e:
            res = {"ok": False, "msg": f"Bad request: {e}"}
        except Exception as e:  # never crash the server on an action
            res = {"ok": False, "msg": f"Failed: {e}"}
        self._json(res)

    def _action(self, b: dict) -> dict:
        eng = self.server.engine
        a = b.get("action")
        if a == "kill":
            return eng.act_kill(int(b["pid"]), b.get("ct"))
        if a == "kill_name":
            return eng.act_kill_name(str(b["name"]))
        if a == "priority":
            return eng.act_priority(int(b["pid"]), b.get("ct"), str(b["level"]))
        if a == "reveal":
            return eng.act_reveal(int(b["pid"]))
        if a == "mode":
            return eng.set_mode(str(b["mode"]), by_user=True)
        if a == "radar":
            return eng.set_radar(bool(b["on"]))
        if a == "rescan":
            eng.req_rescan.set()
            return {"ok": True, "msg": "Full sweep started - results land in a few seconds."}
        if a == "fix":
            return eng.act_fix(str(b["op"]), b.get("args"), b.get("aid"))
        if a == "undo":
            return eng.act_undo(str(b["id"]))
        if a == "fortress":
            return eng.fortress(bool(b["on"]))
        if a == "fortress_auto":
            return eng.fixer.fort.set_auto(bool(b["on"]))
        if a == "allow":
            return eng.act_fix("allow", b)
        if a == "disallow":
            return eng.fixer.fort.disallow(str(b["id"]))
        if a == "snooze":
            return eng.act_snooze(str(b["aid"]), float(b.get("hours", 24)))
        if a == "unsnooze":
            return eng.act_unsnooze(b.get("aid"))
        if a == "profile":
            return eng.advisor.answer(str(b["key"]), b.get("value"))
        if a == "cleanup_scan":
            return eng.cleanup_scan()
        if a == "reveal_path":
            return eng.act_reveal_path(str(b.get("path", "")))
        if a == "boost":
            return eng.booster.set(bool(b.get("on")))
        if a == "doctor_rescan":
            eng.doctor.refresh(force=True)
            return {"ok": True, "msg": "Re-checking - a few seconds."}
        if a == "pkt_watch":
            return eng.act_watch(b.get("ips"))
        if a == "saferoom_open":
            return eng.saferoom.launch(str(b.get("url", "")), b.get("gpu"))
        if a == "saferoom_site":
            return eng.saferoom.sites(add=b.get("add") if isinstance(b.get("add"), dict) else None, remove=b.get("remove"))
        if a == "report_save":
            return eng.report_save()
        if a == "report_restart":
            return eng.report.restart()
        if a == "stream_backup":
            return eng.streamkit.backup(str(b.get("app", "")))
        if a == "stream_auto":
            return eng.streamkit.set_auto(bool(b.get("on")))
        if a == "stream_reveal":
            return eng.streamkit.reveal(str(b.get("id", "")))
        if a == "stream_folder":
            return eng.streamkit.open_folder()
        if a == "shutdown":
            threading.Thread(target=self.server.stop, args=("the power button",), daemon=True).start()
            return {"ok": True, "msg": "Full Sight is stopping. Bye!"}
        return {"ok": False, "msg": f"Unknown action {a!r}"}


# ---------------------------------------------------------------------- launch helpers
def already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.5) as r:
            return json.loads(r.read()).get("app") == "fullsight"
    except (urllib.error.URLError, OSError, ValueError):
        return False


def open_dashboard(url: str) -> None:
    how = desktop.open_dashboard(url, winapi.is_admin())
    print(f"  {time.strftime('%Y-%m-%d %H:%M:%S')}  dashboard opened ({how})")


def make_stop(srv: FSServer, engine: Engine, tray: "desktop.Tray | None"):
    """The one way out. The power button, the tray's STOP FULL SIGHT and the window watcher all call it, so every stop
    does the same three things in the same order: tell every open dashboard (each closes its own window), take the
    eye out of the tray, then stop the server, after which main() stops the engine."""
    lock = threading.Lock()
    stopping = [False]

    def stop_all(why: str) -> None:
        with lock:
            if stopping[0]:
                return
            stopping[0] = True
        print(f"  {time.strftime('%Y-%m-%d %H:%M:%S')}  {why} - stopping Full Sight")
        engine.bye()
        time.sleep(0.7)  # long enough for the goodbye to reach an open window over the local stream
        if tray:
            tray.close()
        srv.shutdown()
    return stop_all


def watch(srv: FSServer, engine: Engine, tray: "desktop.Tray | None", settings: "desktop.Settings | None",
          grace: float) -> None:
    """Every three seconds: is a dashboard window open?

    * The first time you close the dashboard while the eye is in the tray, Full Sight says (once, ever) that it is still
      running there, so a window that closed is never mistaken for a program that stopped.
    * A HIGH alert that appears while no dashboard is open shows as a notification from the eye, at most one every two
      minutes. Alerts already there in the first two minutes after a start are the state the PC was in, not news.
    * With `grace` (the Start-menu launch): once no window has been open for that long, and the eye is not keeping Full
      Sight running, the engine stops - nothing keeps running unseen. A reload reconnects in ~2 s, well inside it."""
    first = max(grace, 180.0)  # the very first window can take a while to open on an old PC
    seen = False
    idle: float | None = time.monotonic()
    was_watching = False
    started = time.monotonic()
    known: set = set()
    last_note = 0.0
    while engine.running:
        time.sleep(3)
        with engine.subs_lock:
            watching = len(engine.subs)
        in_tray = bool(tray and tray.keep_running())
        if tray and was_watching and not watching and in_tray and settings and not settings.get("told"):
            settings.set("told", True)
            tray.notify("Full Sight is still running",
                        "It keeps watching from the tray by the clock. Click the eye to open it, "
                        "or right-click it to stop Full Sight.")
        was_watching = bool(watching)
        if tray and tray.shown:
            with engine.lock:
                high = {k: a.get("title", "") for k, a in engine.alerts.items() if a.get("sev") == "high"}
            news = [t for k, t in high.items() if k not in known]
            known = set(high)
            now = time.monotonic()
            if news and not watching and now - started > 120 and now - last_note > 120:
                last_note = now
                tray.notify("Full Sight: " + news[0] if len(news) == 1 else f"Full Sight: {len(news)} new alerts",
                            "Click to open Full Sight and see what it found.", warn=True)
        if not grace:
            continue
        if watching or in_tray:
            seen, idle = seen or bool(watching), None
        elif idle is None:
            idle = time.monotonic()
        elif time.monotonic() - idle > (grace if seen else first):
            srv.stop("the dashboard was closed" if seen else "no dashboard ever connected")
            return


def main() -> None:
    ap = argparse.ArgumentParser(description="Full Sight - real-time SOC/NOC for this PC")
    ap.add_argument("--port", type=int, default=1984)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--mode", default="normal", choices=["eco", "normal", "turbo"])
    ap.add_argument("--auto-exit", type=float, default=0, metavar="SECONDS",
                    help="stop this long after the last dashboard window closes, unless the tray keeps it (0 = keep running)")
    ap.add_argument("--tray", dest="tray", action="store_true", default=None,
                    help="show the eye in the tray even on another port (it shows by default on the usual one)")
    ap.add_argument("--no-tray", dest="tray", action="store_false", help="no eye in the tray")
    ap.add_argument("--data", default=None, metavar="FOLDER",
                    help="keep this copy's journal, logs and settings in FOLDER (for test/preview copies)")
    args = ap.parse_args()
    os.makedirs(HOME_DATA, exist_ok=True)
    # data/url.txt tells launch.ps1 where the engine ended up. Only the launcher's own copy (default port) writes
    # it - a test or preview copy on another port must never send the Start-menu shortcut to the wrong engine. The
    # same goes for the eye in the tray: only the real copy shows one, unless --tray asks for it.
    handoff = args.port == ap.get_default("port")
    want_tray = handoff if args.tray is None else args.tray

    if already_running(args.port):
        url = f"http://127.0.0.1:{args.port}/"
        if handoff:
            with open(URL_FILE, "w", encoding="utf-8") as f:
                f.write(url)
        print(f"Full Sight is already running at {url}")
        if not args.no_browser:
            open_dashboard(url)
        return

    srv = None
    port = args.port
    for p in range(args.port, args.port + 20):
        try:
            srv = FSServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            continue
    if srv is None:
        print("Could not bind a local port. Is something else using 1984-2003?")
        sys.exit(1)

    engine = Engine(args.mode, data_dir=os.path.abspath(args.data) if args.data else HOME_DATA)
    srv.engine = engine
    srv.token = secrets.token_urlsafe(24)
    srv.hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    srv.origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    engine.start()

    url = f"http://127.0.0.1:{port}/"
    if handoff:
        with open(URL_FILE, "w", encoding="utf-8") as f:
            f.write(url)
    admin = engine.admin

    tray = settings = None
    if want_tray:
        settings = desktop.Settings(engine.data)
        mode = "with admin rights" if admin else "LIMITED: no admin rights"
        tray = desktop.Tray(
            f"Full Sight {VERSION}" + ("" if handoff else f" (port {port})") + ": watching this PC",
            os.path.join(WEB, "img", "fullsight.ico"),
            on_open=lambda: open_dashboard(url),
            on_stop=lambda: srv.stop("the tray menu"),
            status=lambda: f"Watching this PC, {mode}",
            # The keep-running choice only means something when closing the window can stop Full Sight. Started at
            # sign-in (no --auto-exit) it never stops on its own, so the menu doesn't offer it.
            keep=settings if args.auto_exit > 0 else None,
        )
    srv.stop = make_stop(srv, engine, tray)
    if tray and not tray.start():
        print("  tray: no eye in the tray this time - Full Sight runs without it")
        tray = None
        srv.stop = make_stop(srv, engine, None)
    if not WINDOWLESS:
        winapi.set_console_title(f"FULL SIGHT engine - {url} - close this window to stop")
    print(r"""
   ______      ____   _____ _       __    __
  / ____/_  __/ / /  / ___/(_)___ _/ /_  / /_
 / /_  / / / / / /   \__ \/ / __ `/ __ \/ __/
/ __/ / /_/ / / /   ___/ / / /_/ / / / / /_
/_/    \__,_/_/_/   /____/_/\__, /_/ /_/\__/
                          /____/   SOC + NOC for this PC
""")
    print(f"  Dashboard : {url}")
    print(f"  Mode      : {'ADMIN - full sight (packet radar on)' if admin else 'LIMITED - stop Full Sight, open it again and click Yes for full sight'}")
    print(f"  Alerts log: {engine.alert_log}")
    print(f"  Tray      : {'the eye is in the tray' if tray and tray.shown else 'waiting for the taskbar' if tray else 'none'}")
    if WINDOWLESS:
        print(f"  Started   : {time.strftime('%Y-%m-%d %H:%M:%S')} without a window (pid {os.getpid()})")
        print("  Stop it with the power button in the dashboard, or right-click the eye in the tray.\n")
    else:
        print("  This window IS the engine - minimise it, don't close it.")
        print("  Close it (or use the power button in the dashboard) to stop Full Sight.\n")
    if not args.no_browser:
        threading.Timer(0.8, open_dashboard, args=(url,)).start()
    threading.Thread(target=watch, args=(srv, engine, tray, settings, args.auto_exit), daemon=True,
                     name="fs-window-watch").start()
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        if tray:
            tray.close()
        engine.stop()
        print(f"  {time.strftime('%Y-%m-%d %H:%M:%S')}  Full Sight stopped. Bye!")
        try:  # only remove the hand-off file if it is still ours (another copy may have started since)
            with open(URL_FILE, encoding="utf-8") as f:
                mine = handoff and f.read().strip() == url
            if mine:
                os.remove(URL_FILE)
        except OSError:
            pass


if __name__ == "__main__":
    main()
