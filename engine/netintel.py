"""Full Sight - network intelligence.

DnsMapper    : "who is this IP?" - first from the names THIS PC looked up (DNS cache),
               then a reverse lookup as fallback.
LatencyProbe : pings your router and two internet anchors - the NOC heartbeat.
"""
from __future__ import annotations

import collections
import queue
import socket
import threading
import time

from . import winapi


class DnsMapper:
    def __init__(self) -> None:
        self.map: dict[str, tuple[str, str]] = {}  # ip -> (name, source)
        self.lock = threading.Lock()
        self.pending: set[str] = set()
        self.q: "queue.Queue[str]" = queue.Queue()
        self.ptr_enabled = True
        threading.Thread(target=self._cache_loop, daemon=True, name="fs-dnscache").start()
        for i in range(2):
            threading.Thread(target=self._ptr_worker, daemon=True, name=f"fs-ptr{i}").start()

    def _cache_loop(self) -> None:
        winapi.step_back()
        while True:
            try:
                self.refresh_cache()
            except Exception:  # never let a DNS hiccup kill the thread
                pass
            time.sleep(15)

    def refresh_cache(self) -> None:
        names = winapi.dns_cache_names()
        seen: set[str] = set()
        found: dict[str, str] = {}
        for name, typ in names:
            if typ not in (1, 5, 28) or name in seen or name.endswith(".arpa"):
                continue
            seen.add(name)
            for qt in ((1, 28) if typ == 5 else (typ,)):
                for ip in winapi.dns_cache_resolve(name, qt):
                    cur = found.get(ip)
                    if cur is None or len(name) < len(cur):
                        found[ip] = name
        with self.lock:
            for ip, name in found.items():
                self.map[ip] = (name, "dns")
            if len(self.map) > 30000:
                self.map.clear()

    def lookup(self, ip: str) -> str | None:
        v = self.map.get(ip)
        if v is not None:
            return v[0] or None
        if self.ptr_enabled and ip not in self.pending and len(self.pending) < 5000:
            self.pending.add(ip)
            self.q.put(ip)
        return None

    def _ptr_worker(self) -> None:
        winapi.step_back()
        while True:
            ip = self.q.get()
            try:
                name = socket.gethostbyaddr(ip)[0]
            except (OSError, UnicodeError, ValueError):
                name = ""
            with self.lock:
                if ip not in self.map:
                    self.map[ip] = (name, "ptr")
            self.pending.discard(ip)
            time.sleep(0.05)


class LatencyProbe:
    """ICMP heartbeat to the router + two public anchors."""

    ANCHORS = [("Cloudflare", "1.1.1.1"), ("Google DNS", "8.8.8.8")]

    def __init__(self, interval: float = 2.0) -> None:
        self.interval = interval
        self.lock = threading.Lock()
        self.targets: list[dict] = []
        self.gateway: str | None = None
        self._set_targets()
        threading.Thread(target=self._loop, daemon=True, name="fs-latency").start()

    def _set_targets(self) -> None:
        gw = winapi.default_gateway()
        self.gateway = gw
        wanted = ([("Router", gw)] if gw else []) + self.ANCHORS
        with self.lock:
            old = {t["ip"]: t for t in self.targets}
            self.targets = [old.get(ip) or {"name": n, "ip": ip, "hist": collections.deque(maxlen=90), "last": None}
                            for n, ip in wanted]

    @property
    def probe_ips(self) -> set[str]:
        return {t["ip"] for t in self.targets}

    def _loop(self) -> None:
        winapi.step_back()
        pinger = winapi.Pinger()
        last_gw = time.time()
        while True:
            if time.time() - last_gw > 60:
                last_gw = time.time()
                try:
                    self._set_targets()
                except OSError:
                    pass
            for t in list(self.targets):
                ms = pinger.ping(t["ip"], 1000)
                with self.lock:
                    t["hist"].append(ms)
                    t["last"] = ms
            time.sleep(self.interval)

    def summary(self) -> list:
        out = []
        with self.lock:
            for t in self.targets:
                h = list(t["hist"])[-30:]
                n = len(h)
                ok = [x for x in h if x is not None]
                loss = round((n - len(ok)) * 100 / n) if n else 0
                avg = round(sum(ok) / len(ok), 1) if ok else None
                jit = None
                if len(ok) > 2:
                    jit = round(sum(abs(ok[i] - ok[i - 1]) for i in range(1, len(ok))) / (len(ok) - 1), 1)
                out.append([t["name"], t["ip"], t["last"], loss, avg, jit])
        return out
