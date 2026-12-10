"""Full Sight - Packet Radar (admin only).

A raw-socket IPv4 header counter. It reads ONLY packet headers (addresses,
ports, sizes, TCP flags) to measure traffic per port, per remote host and per
process, to spot pings, and to spot knocks on closed ports (port scans).
Packet payloads are never stored, parsed or sent anywhere.
"""
from __future__ import annotations

import ipaddress
import random
import select
import socket
import threading
import time
from collections import deque

import psutil

from . import winapi

SAMPLE = 48
WATCH_KEEP = 400      # packets the inspector keeps for the conversation you clicked
WATCH_TTL = 45.0      # the watch switches itself off this long after the inspector stops asking


class PacketRadar:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.status = "off"
        self.err = ""
        self.started = 0.0
        self.total = 0
        self.listen_tcp: frozenset = frozenset()
        self.listen_udp: frozenset = frozenset()
        self.scan_window: dict[str, dict[int, float]] = {}
        # Who this PC recently sent UDP to: (remote ip, remote port) -> time. A UDP packet coming back from there is a
        # REPLY (a DNS answer, a game server, a call), never a knock - even when the short-lived port it lands on
        # opened and closed between two looks at the port list. Multicast queries are keyed (b"MC", port).
        self.udp_out: dict[tuple, float] = {}
        self.clock = time.monotonic()
        self._ipcache: dict[bytes, str] = {}
        # The inspector: when you click a pigeon, every packet header to/from those remote IPs lands in a small ring.
        self.watch_ips: frozenset = frozenset()
        self.watch_until = 0.0
        self.wring: deque = deque(maxlen=WATCH_KEEP)
        self.wseq = 0
        self.wtot = [0, 0, 0, 0]
        self.wstart = 0.0
        self._reset()

    # ------------------------------------------------------------------ state
    def _reset(self) -> None:
        self.n_in = self.n_out = self.b_in = self.b_out = 0
        self.ports: dict[tuple, list] = {}
        self.remotes: dict[str, list] = {}
        self.protos: dict[int, int] = {}
        self.sample: list = []
        self.seen = 0
        self.icmp: list = []
        self.knocks: list = []
        self.flows: dict[tuple, list] = {}

    def state(self) -> dict:
        return {"status": self.status, "err": self.err, "total": self.total}

    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.status = "starting"
        self.err = ""
        threading.Thread(target=self._run, daemon=True, name="fs-radar").start()

    def stop(self) -> None:
        self.running = False
        self.status = "off"

    # ------------------------------------------------------------------ capture
    @staticmethod
    def _local_ips() -> list[str]:
        ips = []
        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            st = stats.get(name)
            if st is not None and not st.isup:
                continue
            for a in addrs:
                if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")):
                    ips.append(a.address)
        return ips

    def _run(self) -> None:
        winapi.step_back()  # a busy network must not make the packet radar compete with a game
        socks = []
        try:
            for ip in self._local_ips():
                try:
                    s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_IP)
                    s.bind((ip, 0))
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_HDRINCL, 1)
                    s.ioctl(socket.SIO_RCVALL, socket.RCVALL_ON)
                    s.setblocking(False)
                    socks.append((s, socket.inet_aton(ip)))
                except OSError as e:
                    self.err = f"{ip}: {e.strerror or e}"
            if not socks:
                self.status = "error"
                self.running = False
                return
            self.status = "on"
            self.started = time.time()
            lipmap = {s: lip for s, lip in socks}
            fds = list(lipmap)
            buf = bytearray(65536)
            view = memoryview(buf)
            while self.running:
                try:
                    ready, _, _ = select.select(fds, [], [], 0.5)
                except OSError:
                    break
                self.clock = time.monotonic()
                for s in ready:
                    lip = lipmap[s]
                    with self.lock:
                        for _ in range(512):
                            try:
                                n = s.recv_into(view)
                            except (BlockingIOError, InterruptedError):
                                break
                            except OSError:
                                break
                            self._handle(buf, n, lip)
        finally:
            for s, _ in socks:
                try:
                    s.ioctl(socket.SIO_RCVALL, socket.RCVALL_OFF)
                except OSError:
                    pass
                s.close()
            self.running = False
            if self.status in ("on", "starting"):
                self.status = "off"

    def _ipstr(self, b: bytes) -> str:
        s = self._ipcache.get(b)
        if s is None:
            if len(self._ipcache) > 50000:
                self._ipcache.clear()
            s = self._ipcache[b] = socket.inet_ntoa(b)
        return s

    def _handle(self, b: bytearray, n: int, lip: bytes) -> None:
        if n < 20 or (b[0] >> 4) != 4:
            return
        ihl = (b[0] & 15) * 4
        size = (b[2] << 8) | b[3]
        proto = b[9]
        src = bytes(b[12:16])
        dst = bytes(b[16:20])
        out = src == lip
        remote = dst if out else src
        sport = dport = flags = 0
        if (proto == 6 or proto == 17) and n >= ihl + 4:
            sport = (b[ihl] << 8) | b[ihl + 1]
            dport = (b[ihl + 2] << 8) | b[ihl + 3]
            if proto == 6 and n >= ihl + 14:
                flags = b[ihl + 13]
        if out:
            lport, rport = sport, dport
            self.n_out += 1
            self.b_out += size
        else:
            lport, rport = dport, sport
            self.n_in += 1
            self.b_in += size
        self.total += 1
        rip = self._ipstr(remote)
        key = (proto, lport)
        st = self.ports.get(key)
        if st is None:
            st = self.ports[key] = [0, 0, 0, 0]
        rs = self.remotes.get(rip)
        if rs is None:
            rs = self.remotes[rip] = [0, 0]
        if out:
            st[1] += size
            st[3] += 1
            rs[1] += size
        else:
            st[0] += size
            st[2] += 1
            rs[0] += size
        fk = (proto, lport, rip, rport)
        fl = self.flows.get(fk)
        if fl is None:
            fl = self.flows[fk] = [0, 0]
        fl[1 if out else 0] += size
        if self.watch_ips and remote in self.watch_ips:
            self._watched(b, n, ihl, out, proto, lport, rip, rport, size, flags)
        self.protos[proto] = self.protos.get(proto, 0) + 1
        self.seen += 1
        pk = (1 if out else 0, proto, lport, rip, rport, size, flags)
        if len(self.sample) < SAMPLE:
            self.sample.append(pk)
        elif random.random() < SAMPLE / self.seen:
            self.sample[random.randrange(SAMPLE)] = pk
        if proto == 1:
            if n > ihl and len(self.icmp) < 40:
                self.icmp.append((1 if out else 0, rip, b[ihl]))
        elif out:
            if proto == 17:
                self.udp_out[(b"MC", rport) if dst[0] >= 224 or dst[3] == 255 else (remote, rport)] = self.clock
        else:
            unicast = dst[0] < 224 and dst[3] != 255 and remote[0] < 224
            if proto == 6 and (flags & 0x12) == 0x02 and lport not in self.listen_tcp:
                self._knock(rip, lport, "T")
            elif proto == 17 and unicast and lport not in self.listen_udp:
                t = self.udp_out.get((remote, rport)) or self.udp_out.get((b"MC", rport))
                if t is None or self.clock - t > 60:
                    self._knock(rip, lport, "U")

    def _watched(self, b: bytearray, n: int, ihl: int, out: bool, proto: int, lport: int, rip: str, rport: int, size: int, flags: int) -> None:
        """Header fields only: TTL, TCP window, how many bytes of data rode along. The data itself is never read."""
        data = win = 0
        if proto == 6 and n >= ihl + 16:
            data = max(0, size - ihl - (b[ihl + 12] >> 4) * 4)
            win = (b[ihl + 14] << 8) | b[ihl + 15]
        elif proto == 17:
            data = max(0, size - ihl - 8)
        elif proto == 1 and n > ihl:
            flags = b[ihl]  # ICMP type (8 = ping, 0 = reply, 3 = unreachable, 11 = TTL ran out)
        self.wseq += 1
        t = self.wtot
        if out:
            t[1] += 1
            t[3] += size
        else:
            t[0] += 1
            t[2] += size
        self.wring.append((self.wseq, round(time.time(), 3), 1 if out else 0, proto, lport, rip, rport, size, data, flags, b[8], win))

    def watch(self, ips) -> int:
        """Point the inspector at these remote IPv4 addresses (IPv6 isn't captured). Returns how many it took."""
        keep = set()
        for ip in list(ips)[:32]:
            try:
                keep.add(ipaddress.IPv4Address(str(ip)).packed)
            except ValueError:
                continue
        with self.lock:
            if frozenset(keep) != self.watch_ips:
                self.watch_ips = frozenset(keep)
                self.wring.clear()
                self.wtot = [0, 0, 0, 0]
                self.wstart = time.time()
            self.watch_until = time.monotonic() + WATCH_TTL
        return len(keep)

    def watched(self, since: int) -> dict:
        with self.lock:
            if self.watch_ips:
                self.watch_until = time.monotonic() + WATCH_TTL
            rows = [list(r) for r in self.wring if r[0] > since][-250:]
            return {"seq": self.wseq, "rows": rows, "tot": list(self.wtot), "t0": self.wstart, "on": bool(self.watch_ips)}

    def _knock(self, rip: str, port: int, proto: str) -> None:
        if len(self.knocks) < 80:
            self.knocks.append((rip, port, proto))
        w = self.scan_window.get(rip)
        if w is None:
            if len(self.scan_window) > 5000:
                self.scan_window.clear()
            w = self.scan_window[rip] = {}
        w[port] = time.time()

    # ------------------------------------------------------------------ hand-off to the engine
    def collect(self, dt: float, port_pid: dict, listen_tcp: frozenset, listen_udp: frozenset) -> dict | None:
        self.listen_tcp = listen_tcp
        self.listen_udp = listen_udp
        if self.status != "on":
            return None
        with self.lock:
            n_in, n_out, b_in, b_out = self.n_in, self.n_out, self.b_in, self.b_out
            ports, remotes, protos = self.ports, self.remotes, self.protos
            sample, icmp, knocks, flows = self.sample, self.icmp, self.knocks, self.flows
            self._reset()
            if self.watch_ips and time.monotonic() > self.watch_until:
                self.watch_ips = frozenset()  # nobody is looking any more
            if len(self.udp_out) > 20000:  # torrents talk to thousands of peers - forget the stale ones
                cutoff = self.clock - 120
                self.udp_out = {k: t for k, t in self.udp_out.items() if t > cutoff}
                if len(self.udp_out) > 20000:
                    self.udp_out.clear()
        dt = max(dt, 0.05)
        per_pid: dict[int, list] = {}
        for (proto, lport), st in ports.items():
            pid = port_pid.get((proto, lport))
            if pid:
                v = per_pid.get(pid)
                if v is None:
                    v = per_pid[pid] = [0, 0]
                v[0] += st[0]
                v[1] += st[1]
        top_ports = sorted(ports.items(), key=lambda kv: kv[1][0] + kv[1][1], reverse=True)[:40]
        top_remotes = sorted(remotes.items(), key=lambda kv: kv[1][0] + kv[1][1], reverse=True)[:40]
        top_flows = sorted(((k, v) for k, v in flows.items() if k[0] in (6, 17)), key=lambda kv: kv[1][0] + kv[1][1], reverse=True)[:60]
        now = time.time()
        scans = []
        for rip, w in list(self.scan_window.items()):
            for p, t in list(w.items()):
                if now - t > 10:
                    del w[p]
            if not w:
                del self.scan_window[rip]
            elif len(w) >= 8:
                scans.append([rip, len(w), sorted(w)[:12]])
        silent = self.total == 0 and now - self.started > 8
        return {
            "rate": [round(n_in / dt, 1), round(n_out / dt, 1), round(b_in / dt), round(b_out / dt)],
            "protos": {str(k): round(v / dt, 1) for k, v in protos.items()},
            "ports": [[("T" if k[0] == 6 else "U" if k[0] == 17 else str(k[0])), k[1], round(v[0] / dt), round(v[1] / dt), port_pid.get(k, 0)] for k, v in top_ports],
            "remotes": [[ip, round(v[0] / dt), round(v[1] / dt)] for ip, v in top_remotes],
            # one row per conversation: [T/U, local port, remote ip, remote port, in B/s, out B/s, pid]
            "flows": [["T" if k[0] == 6 else "U", k[1], k[2], k[3], round(v[0] / dt), round(v[1] / dt), port_pid.get((k[0], k[1]), 0)] for k, v in top_flows],
            "pid": {pid: [round(v[0] / dt), round(v[1] / dt)] for pid, v in per_pid.items()},  # int keys: popped before JSON
            "sample": [list(s) for s in sample],
            "icmp": [list(i) for i in icmp],
            "knocks": [list(k) for k in knocks],
            "scans": scans,
            "silent": silent,
        }
