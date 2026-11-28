"""Feed hand-made IPv4 headers into PacketRadar._handle (no raw socket, no admin) and check flows + the watch ring."""
import socket
import struct
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from engine.sniffer import PacketRadar  # noqa: E402

ME = socket.inet_aton("192.168.1.50")
GOOG = "142.250.1.1"
CF = "1.1.1.1"


def ip_hdr(src, dst, proto, total, ttl):
    return struct.pack("!BBHHHBBH4s4s", 0x45, 0, total, 1, 0, ttl, proto, 0, socket.inet_aton(src), socket.inet_aton(dst))


def tcp(src, dst, sport, dport, flags, data=0, win=64240, ttl=128, doff=5):
    th = struct.pack("!HHIIBBHHH", sport, dport, 1, 0, doff << 4, flags, win, 0, 0) + b"\0" * ((doff - 5) * 4)
    total = 20 + len(th) + data
    return bytearray(ip_hdr(src, dst, 6, total, ttl) + th + b"x" * data)


def udp(src, dst, sport, dport, data=0, ttl=128):
    total = 28 + data
    return bytearray(ip_hdr(src, dst, 17, total, ttl) + struct.pack("!HHHH", sport, dport, 8 + data, 0) + b"y" * data)


def icmp(src, dst, typ, ttl=57):
    return bytearray(ip_hdr(src, dst, 1, 28, ttl) + bytes([typ, 0]) + b"\0" * 6)


r = PacketRadar()
r.status = "on"
r.started = time.time()
me = "192.168.1.50"
feed = lambda pk: r._handle(pk, len(pk), ME)  # noqa: E731

# not watched yet: counted in flows, not in the ring
feed(tcp(me, GOOG, 50000, 443, 0x02, ttl=128))
assert r.watched(0)["rows"] == []
assert r.watch([GOOG, "not-an-ip", "::1"]) == 1, "only the IPv4 address should be taken"
feed(tcp(me, GOOG, 50000, 443, 0x02))                        # SYN out
feed(tcp(GOOG, me, 443, 50000, 0x12, ttl=118))               # SYN-ACK in
feed(tcp(me, GOOG, 50000, 443, 0x18, data=517, doff=8))      # PSH+ACK with 517 bytes of data, 32-byte TCP header
feed(tcp(GOOG, me, 443, 50000, 0x10, win=0, ttl=118))        # ACK, window 0
feed(udp(me, GOOG, 61000, 443, data=1200))                   # QUIC out
feed(udp(GOOG, me, 443, 61000, data=1252, ttl=118))          # QUIC in
feed(icmp(GOOG, me, 0))                                      # ping reply
feed(udp(me, CF, 53000, 53, data=40))                        # DNS to Cloudflare: not watched
w = r.watched(0)
rows = w["rows"]
assert len(rows) == 7, len(rows)
seq, t, out, proto, lport, rip, rport, size, data, flags, ttl, win = rows[2]
assert (out, proto, lport, rip, rport, data, flags) == (1, 6, 50000, GOOG, 443, 517, 0x18), rows[2]
assert size == 20 + 32 + 517
assert rows[1][10] == 118 and rows[1][9] == 0x12, rows[1]
assert rows[3][11] == 0, "window 0 should be read"
assert rows[4][3] == 17 and rows[4][8] == 1200, rows[4]
assert rows[6][3] == 1 and rows[6][9] == 0, "ICMP type goes in the flags slot"
assert w["tot"][0] == 4 and w["tot"][1] == 3, w["tot"]
assert r.watched(rows[-1][0])["rows"] == [], "since= should return only newer packets"

pk = r.collect(1.0, {(6, 50000): 1234, (17, 61000): 1234, (17, 53000): 999}, frozenset(), frozenset())
flows = {(f[0], f[1], f[2], f[3]): f for f in pk["flows"]}
f = flows[("T", 50000, GOOG, 443)]
assert f[6] == 1234 and f[5] > 0 and f[4] > 0, f
assert flows[("U", 61000, GOOG, 443)][4] == 1252 + 28, flows[("U", 61000, GOOG, 443)]
assert flows[("U", 53000, CF, 53)][6] == 999
assert all(x[0] in ("T", "U") for x in pk["flows"]), "ICMP must not show up as a conversation"

# switching the watch clears the ring; the watch expires when nobody reads it
r.watch([CF])
assert r.watched(0)["rows"] == [] and r.watched(0)["on"]
r.watch_until = time.monotonic() - 1
r.collect(1.0, {}, frozenset(), frozenset())
assert not r.watch_ips, "an unread watch should switch itself off"

# speed: a million watched-or-not packets should stay cheap
pkts = [tcp(me, GOOG, 50000 + i % 50, 443, 0x10, data=1400) for i in range(1000)]
r.watch([GOOG])
t0 = time.perf_counter()
for _ in range(100):
    for p in pkts:
        feed(p)
dt = time.perf_counter() - t0
print(f"100k watched packets in {dt:.2f} s ({100000 / dt:,.0f}/s)")
print("ALL RADAR WATCH TESTS PASSED")
