#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CS305 A2 - RIPv2 / RIPng simulator.

Requirements: implement RIPv2 and RIPng using only the Python standard
library (`socket`; do not use scapy or other network libraries).

Usage (generic documentation addresses; grading uses its own addresses):

    python3 RIP.py -n <IP0> <IP1> -i <IF0> <IF1> -p <LEN0> <LEN1> \
        [-n6 <IP6_0> <IP6_1>] [-p6 <LEN6_0> <LEN6_1>] [-t seconds]

    -t 0: run as a daemon (OJ mode); -t > 0: run N seconds, print FINAL ROUTE TABLE, exit (local debug).
    -s is a legacy alias of -t.
    --poison-reverse: send routes learned on the same interface back as metric 16.
    --omit-split-horizon: Cisco-style omission (default).
"""

import argparse
import random
import socket
import struct
import subprocess
import sys
import threading
import time

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #
RIP_VERSION = 2
RIP_PORT = 520
RIP_MCAST = "224.0.0.9"
RIP_INF = 16

RIPNG_VERSION = 1
RIPNG_PORT = 521
RIPNG_MCAST = "ff02::9"

DEFAULT_UPDATE_INTERVAL = 30
DEFAULT_ROUTE_TIMEOUT = 180
DEFAULT_ROUTE_FLUSH = 240

AFI_IP = 2
AFI_IP6 = 0x0666          # RFC 2080: AFI_IP6 = 0x0666

STOP = threading.Event()
PRINT_LOCK = threading.Lock()


def log(msg: str) -> None:
    with PRINT_LOCK:
        print(msg, flush=True)


# --------------------------------------------------------------------------- #
# IPv4 helpers
# --------------------------------------------------------------------------- #
def v4_to_int(addr: str) -> int:
    parts = [int(x) for x in addr.split(".")]
    if len(parts) != 4 or any(p < 0 or p > 255 for p in parts):
        raise ValueError("bad IPv4 address: %r" % addr)
    return (parts[0] << 24) | (parts[1] << 16) | (parts[2] << 8) | parts[3]


def int_to_v4(value: int) -> str:
    return "%d.%d.%d.%d" % ((value >> 24) & 0xFF, (value >> 16) & 0xFF, (value >> 8) & 0xFF, value & 0xFF)


def v4_mask(prefix: int) -> int:
    return (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF


def v4_prefix_to_mask(prefix: int) -> str:
    return int_to_v4(v4_mask(prefix))


def v4_mask_to_prefix(mask: str) -> int:
    return bin(v4_to_int(mask)).count("1")


def v4_network(addr: str, prefix: int):
    net = v4_to_int(addr) & v4_mask(prefix)
    return int_to_v4(net), prefix


# --------------------------------------------------------------------------- #
# IPv6 helpers (socket.inet_pton/ntop; no extra network library)
# --------------------------------------------------------------------------- #
def v6_pack(addr: str) -> bytes:
    return socket.inet_pton(socket.AF_INET6, addr)


def v6_unpack(raw: bytes) -> str:
    return socket.inet_ntop(socket.AF_INET6, raw)


def v6_network(addr: str, prefix: int):
    raw = bytearray(v6_pack(addr))
    full, rem = divmod(prefix, 8)
    for i in range(full, 16):
        raw[i] = 0 if i > full else raw[i] & (0xFF << (8 - rem) & 0xFF)
    return v6_unpack(bytes(raw)), prefix


# --------------------------------------------------------------------------- #
# Kernel route helpers
# --------------------------------------------------------------------------- #
def _run_ip(args) -> bool:
    try:
        subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=True)
        return True
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
        return False


def kernel_route_add(afi: int, dst: str, prefix: int, nexthop: str, dev: str) -> bool:
    if afi == AFI_IP:
        cmd = ["ip", "route", "replace", "%s/%d" % (dst, prefix), "via", nexthop, "dev", dev]
    else:
        cmd = ["ip", "-6", "route", "replace", "%s/%d" % (dst, prefix), "via", nexthop, "dev", dev]
    return _run_ip(cmd)


def kernel_route_del(afi: int, dst: str, prefix: int) -> bool:
    if afi == AFI_IP:
        cmd = ["ip", "route", "del", "%s/%d" % (dst, prefix)]
    else:
        cmd = ["ip", "-6", "route", "del", "%s/%d" % (dst, prefix)]
    return _run_ip(cmd)


# --------------------------------------------------------------------------- #
# Routing table
# --------------------------------------------------------------------------- #
class Route(object):
    __slots__ = ("afi", "dst", "prefix", "nexthop", "metric", "iface",
                 "last_update", "gc_deadline")

    def __init__(self, afi, dst, prefix, nexthop, metric, iface):
        self.afi = afi
        self.dst = dst
        self.prefix = prefix
        self.nexthop = nexthop
        self.metric = metric
        self.iface = iface
        self.last_update = time.time()
        self.gc_deadline = None

    @property
    def key(self):
        return (self.afi, self.dst, self.prefix)

    def __str__(self):
        state = " (gc until %.0f)" % self.gc_deadline if self.gc_deadline else ""
        return "%-40s via %-16s dev %-6s metric %2d%s" % (
            "%s/%d" % (self.dst, self.prefix), self.nexthop, self.iface, self.metric, state)


class RouteTable(object):
    def __init__(self, timeout: int, flush: int):
        self.timeout = timeout
        self.flush = flush
        self.lock = threading.Lock()
        self.routes = {}
        self.direct = set()          # Local connected routes; never installed as learned routes

    # ---- connected routes ----
    def add_direct(self, afi, dst, prefix):
        with self.lock:
            self.direct.add((afi, dst, prefix))

    def is_direct(self, afi, dst, prefix):
        return (afi, dst, prefix) in self.direct

    # ---- update ----
    def update(self, afi, dst, prefix, nexthop, metric, iface) -> str:
        """Apply a received advertisement and synchronize the forwarding route."""
        distance = min(metric + 1, RIP_INF)
        with self.lock:
            if afi == AFI_IP and prefix == 0 and dst != "0.0.0.0":
                # A nonzero address with no mask uses the network/subnet/host rules.
                addr = v4_to_int(dst)
                natural = 8 if addr < 0x80000000 else 16 if addr < 0xc0000000 else 24
                major = v4_network(dst, natural)[0]
                if dst == major:
                    prefix = natural
                else:
                    masks = {p for family, net, p in self.direct if family == AFI_IP
                             and p > natural and v4_network(net, natural)[0] == major}
                    subnet = masks.pop() if len(masks) == 1 else 32
                    prefix = subnet if dst == v4_network(dst, subnet)[0] else 32
            key = (afi, dst, prefix)
            if self.is_direct(*key):
                return "direct"
            now = time.time()
            route = self.routes.get(key)
            same_hop = route is not None and (route.nexthop, route.iface) == (nexthop, iface)
            if distance == RIP_INF:
                if not same_hop or route.gc_deadline is not None:
                    return "ignored"
                route.metric = RIP_INF
                route.gc_deadline = min(now, route.last_update + self.timeout) + self.flush
                if not kernel_route_del(*key):
                    log("[route] kernel withdrawal failed for %s/%d" % (dst, prefix))
                return "poisoned"
            if route is not None and route.gc_deadline is None:
                if same_hop:
                    route.metric = distance
                    route.last_update = now
                    return "refreshed"
                if distance >= route.metric and now < route.last_update + self.timeout:
                    return "ignored"
            if not kernel_route_add(afi, dst, prefix, nexthop, iface):
                return "install failed"
            self.routes[key] = Route(afi, dst, prefix, nexthop, distance, iface)
            return "new" if route is None else "replaced"

    # ---- aging ----
    def expire(self):
        """Withdraw timed-out routes, then remove them when garbage collection ends."""
        expired = []
        with self.lock:
            now = time.time()
            for key, route in list(self.routes.items()):
                timeout_at = route.last_update + self.timeout
                if route.gc_deadline is None and now >= timeout_at:
                    route.metric = RIP_INF
                    route.gc_deadline = timeout_at + self.flush
                    if not kernel_route_del(*key):
                        log("[route] kernel withdrawal failed for %s/%d" % (route.dst, route.prefix))
                    expired.append(route)
                    log("[aging] timeout %s/%d, metric=16, GC started" % (route.dst, route.prefix))
                if route.gc_deadline is not None and now >= route.gc_deadline:
                    del self.routes[key]
                    log("[aging] GC expired, deleted %s/%d" % (route.dst, route.prefix))
        return expired

    # ---- lookup/snapshot ----
    def snapshot(self):
        with self.lock:
            return [self.routes[k] for k in sorted(self.routes, key=lambda k: (k[0], k[1], k[2]))]

    def lookup(self, afi):
        with self.lock:
            return [self.routes[k] for k in sorted(self.routes, key=lambda k: (k[1], k[2])) if k[0] == afi]


# --------------------------------------------------------------------------- #
# Message construction / parsing
# --------------------------------------------------------------------------- #
def build_ripv2_response(entries):
    packet = bytearray(struct.pack("!BBH", 2, RIP_VERSION, 0))
    for dst, prefix, nexthop, metric in entries:
        packet.extend(struct.pack("!HHIIII", AFI_IP, 0, v4_to_int(dst), v4_mask(prefix),
                                  v4_to_int(nexthop), metric))
    return bytes(packet)


def parse_ripv2(data):
    if not 24 <= len(data) <= 504 or (len(data) - 4) % 20:
        return None
    cmd, version = struct.unpack_from("!BB", data)
    if cmd not in (1, 2) or version != RIP_VERSION:
        return None
    if struct.unpack_from("!H", data, 4)[0] == 0xffff:
        return None  # No authentication is configured (RFC 2453 section 5.2).
    entries = []
    for afi, tag, addr, mask, hop, metric in struct.iter_unpack("!HHIIII", data[4:]):
        if cmd == 1 and afi == 0:
            if len(data) == 24 and metric == RIP_INF:
                return cmd, version, []
            return None
        if afi != AFI_IP or (cmd == 2 and not 1 <= metric <= RIP_INF):
            continue
        first_octet = addr >> 24
        if (first_octet in (0, 127) or first_octet >= 224) and (addr, mask) != (0, 0):
            continue
        prefix = v4_mask_to_prefix(int_to_v4(mask))
        if mask == v4_mask(prefix):
            if hop >> 24 in (0, 127) or hop >> 24 >= 224:
                hop = 0  # An unusable advisory next hop means use the sender.
            dst = int_to_v4(addr & mask if mask else addr)
            entries.append((dst, prefix, int_to_v4(hop), metric))
    return (cmd, version, entries) if entries else None


def build_ripng_response(entries):
    packet = bytearray(struct.pack("!BBH", 2, RIPNG_VERSION, 0))
    originator = bytes(16)
    current_hop = originator
    for dst, prefix, nexthop, metric in entries:
        addr = v6_pack(dst)
        if (prefix >= 10 and addr[0] == 0xfe and addr[1] & 0xc0 == 0x80) or (prefix >= 8 and addr[0] == 0xff):
            continue
        hop = v6_pack(nexthop)
        if hop[0] != 0xfe or hop[1] & 0xc0 != 0x80:
            hop = originator
        if hop != current_hop:
            packet.extend(struct.pack("!16sHBB", hop, 0, 0, 255))
            current_hop = hop
        packet.extend(struct.pack("!16sHBB", addr, 0, prefix, metric))
    return bytes(packet)


def parse_ripng(data):
    if len(data) < 24 or (len(data) - 4) % 20:
        return None
    cmd, version, reserved = struct.unpack_from("!BBH", data)
    if cmd not in (1, 2) or version != RIPNG_VERSION or reserved != 0:
        return None
    entries = []
    nexthop = "::"
    for addr, tag, prefix, metric in struct.iter_unpack("!16sHBB", data[4:]):
        link_local = addr[0] == 0xfe and addr[1] & 0xc0 == 0x80
        if metric == 255:
            nexthop = v6_unpack(addr) if link_local else "::"
        elif cmd == 1 and len(data) == 24 and addr == bytes(16) and prefix == 0 and metric == RIP_INF:
            return cmd, version, []
        elif prefix <= 128 and (cmd == 1 or 1 <= metric <= RIP_INF):
            if (prefix >= 10 and link_local) or (prefix >= 8 and addr[0] == 0xff):
                continue
            dst, prefix = v6_network(v6_unpack(addr), prefix)
            entries.append((dst, prefix, nexthop, metric))
    return (cmd, version, entries) if entries else None


# --------------------------------------------------------------------------- #
# Interface endpoints (TX socket per interface; one RX socket per family + PKTINFO)
# --------------------------------------------------------------------------- #
class Endpoint(object):
    """TX endpoint for one (AF, iface, addr/prefix)."""

    def __init__(self, afi, iface, addr, prefix, ifindex):
        self.afi = afi
        self.iface = iface
        self.addr = addr
        self.prefix = prefix
        self.ifindex = ifindex
        self.pending_withdrawals = set()
        self.net = v4_network(addr, prefix) if afi == AFI_IP else v6_network(addr, prefix)
        self.tx = self._make_tx()

    def _make_tx(self):
        if self.afi == AFI_IP:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:                       # RFC 2453: source port 520
                s.bind(("", RIP_PORT))
            except OSError:
                pass
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(self.addr))
            # Disable multicast loopback; otherwise the host receives its own Response.
            try:
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
            except OSError:
                pass
        else:
            s = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            # RFC 2080: RIPng Hop Limit must be 255 (IOS drops other values).
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_HOPS, 255)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:                       # RFC 2080: source port 521
                s.bind(("::", RIPNG_PORT))
            except OSError:
                pass
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF, self.ifindex)
            try:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_LOOP, 0)
            except OSError:
                pass
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, self.iface.encode())
        except OSError:
            pass
        s.settimeout(2.0)
        return s

    def send(self, entries):
        payload = build_ripv2_response(entries) if self.afi == AFI_IP else build_ripng_response(entries)
        if self.afi == AFI_IP:
            self.tx.sendto(payload, (RIP_MCAST, RIP_PORT))
        else:
            self.tx.sendto(payload, (RIPNG_MCAST, RIPNG_PORT, 0, self.ifindex))

    def close(self):
        try:
            self.tx.close()
        except OSError:
            pass


def _cmsg_ifindex(ancdata, afi):
    """Read ifindex from IP_PKTINFO / IPV6_PKTINFO ancillary data."""
    for level, ctype, cdata in ancdata:
        try:
            if afi == AFI_IP and level == socket.IPPROTO_IP and ctype == getattr(socket, "IP_PKTINFO", 8):
                return struct.unpack_from("I", cdata, 0)[0]
            if afi == AFI_IP6 or afi != AFI_IP:
                if level == socket.IPPROTO_IPV6 and ctype == getattr(socket, "IPV6_PKTINFO", 50):
                    return struct.unpack_from("I", cdata, 16)[0]
        except struct.error:
            continue
    return None


def open_rx(afi, endpoints, table, state):
    family = socket.AF_INET if afi == AFI_IP else socket.AF_INET6
    sock = socket.socket(family, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if afi == AFI_IP:
            sock.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_PKTINFO", 8), 1)
            sock.bind(("", RIP_PORT))
            for ep in endpoints:
                group = socket.inet_aton(RIP_MCAST) + socket.inet_aton(ep.addr)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, group)
                # Restrict TX's receive peer so neighbor unicasts go to the shared RX socket.
                ep.tx.connect((RIP_MCAST, RIP_PORT))
        else:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_RECVPKTINFO, 1)
            sock.bind(("::", RIPNG_PORT))
            for ep in endpoints:
                group = v6_pack(RIPNG_MCAST) + struct.pack("=I", ep.ifindex)
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_JOIN_GROUP, group)
                ep.tx.connect((RIPNG_MCAST, RIPNG_PORT, 0, ep.ifindex))
        sock.settimeout(1.0)
    except OSError:
        sock.close()
        raise
    state.local_addrs.update(ep.addr for ep in endpoints)
    return sock, {ep.ifindex: ep for ep in endpoints}


def rx_loop(afi, sock, by_index, table, state):
    port = RIP_PORT if afi == AFI_IP else RIPNG_PORT
    while not STOP.is_set():
        try:
            data, anc, _flags, src = sock.recvmsg(4096, 256)
        except socket.timeout:
            continue
        except OSError:
            break
        ifindex = _cmsg_ifindex(anc, afi)
        ep = by_index.get(ifindex) if ifindex else None
        if ep is None:
            continue
        if src[0] in state.local_addrs:                # Drop packets sent by this host (extra safety)
            continue
        if afi == AFI_IP:
            parsed = parse_ripv2(data)
        else:
            parsed = parse_ripng(data)
        if not parsed:
            log("[rx-%s] dropping malformed packet from %s (%d bytes)" % ("v4" if afi == AFI_IP else "v6", src[0], len(data)))
            continue
        cmd, _version, entries = parsed
        if cmd == 1:                                   # RIP Request -> unicast the full table
            reply = _full_table_entries(state, afi, ep.iface, poison=False)
            try:
                payload = build_ripv2_response(reply) if afi == AFI_IP else build_ripng_response(reply)
                if afi == AFI_IP:
                    ep.tx.sendto(payload, (src[0], port))
                else:
                    ep.tx.sendto(payload, (src[0], port, 0, ep.ifindex))
                log("[rx] Request received; returned %d routes to %s" % (len(reply), src[0]))
            except OSError as exc:
                log("[rx] Request reply failed: %s" % exc)
            continue
        if cmd != 2:
            continue
        log("[rx] Response from %-16s via %-5s: %d entries" % (src[0], ep.iface, len(entries)))
        for dst, prefix, nexthop, metric in entries:
            nh = src[0] if nexthop in ("0.0.0.0", "::") else nexthop
            action = table.update(afi, dst, prefix, nh, metric, ep.iface)
            if action.startswith(("new", "replace", "poisoned")):
                log("      %-32s metric=%-2d → %s" % ("%s/%d" % (dst, prefix), metric, action))


def _full_table_entries(state, afi, iface, poison=False, withdrawals=None):
    nexthop = "0.0.0.0" if afi == AFI_IP else "::"
    entries = []
    if withdrawals is None:
        entries = [(ep.net[0], ep.net[1], nexthop, 1) for ep in state.endpoints
                   if ep.afi == afi and ep.iface != iface]
    with state.table.lock:
        for route in state.table.routes.values():
            if route.afi != afi or (route.iface == iface and not poison):
                continue
            if withdrawals is not None and (route.key not in withdrawals or route.metric != RIP_INF):
                continue
            metric = RIP_INF if route.iface == iface else route.metric
            entries.append((route.dst, route.prefix, nexthop, metric))
    return entries


# --------------------------------------------------------------------------- #
# Main flow
# --------------------------------------------------------------------------- #
class State(object):
    local_addrs = set()

    def __init__(self, update_interval, timeout, flush):
        self.update_interval = update_interval
        self.tx_ready = threading.Condition()
        self.table = RouteTable(timeout, flush)
        self.endpoints = []
        self.sockets = []
        self.final_printed = False
        self.poison_reverse = False


STATE = None


def tx_loop(ep, state):
    """Send periodic tables and coalesce timeout withdrawals between them."""
    log("[tx] %-5s (%s) ready; sending every %gs" % (ep.iface, ep.addr, state.update_interval))
    first = True
    next_periodic = next_trigger = 0
    while True:
        with state.tx_ready:
            if STOP.is_set():
                return
            now = time.time()
            due = min(next_periodic, next_trigger) if ep.pending_withdrawals else next_periodic
            if now < due:
                state.tx_ready.wait(due - now)
                continue
            # A due periodic update already includes every pending withdrawal.
            withdrawals = None if now >= next_periodic else ep.pending_withdrawals
            ep.pending_withdrawals = set()
        entries = _full_table_entries(state, ep.afi, ep.iface, state.poison_reverse, withdrawals)
        if entries:
            try:
                if withdrawals is None:
                    ep.send(entries)
                else:
                    # 25 RTEs fit a RIPv2 response and a minimum-MTU RIPng packet.
                    for start in range(0, len(entries), 25):
                        ep.send(entries[start:start + 25])
            except OSError as exc:
                log("[tx] %s send failed: %s" % (ep.iface, exc))
            else:
                if first:
                    log("[tx] %-5s first send %d entries: %s" % (
                        ep.iface, len(entries),
                        ", ".join("%s/%d m%d" % (d, p, m) for d, p, _nh, m in entries)))
                    first = False
        if withdrawals is None:
            next_periodic = time.time() + state.update_interval
        elif entries:
            next_trigger = time.time() + random.uniform(1, 5)


def aging_loop(state):
    while True:
        expired = state.table.expire()
        if expired:
            with state.tx_ready:
                for ep in state.endpoints:
                    ep.pending_withdrawals.update(route.key for route in expired
                                                  if route.afi == ep.afi and route.iface != ep.iface)
                state.tx_ready.notify_all()
        if STOP.wait(1.0):
            return


def print_table(state, title="CURRENT ROUTE TABLE"):
    snap = state.table.snapshot()
    log("\n==== %s (%d routes) ====" % (title, len(snap)))
    for rt in snap:
        log("  " + str(rt))
    if not snap:
        log("  (empty)")


def watcher(seconds, state):
    if STOP.wait(seconds):
        return
    log("\n==== OJ run time %ds reached; exiting ====" % seconds)
    STOP.set()
    time.sleep(0.5)
    if not state.final_printed:
        state.final_printed = True
        print_table(state, "FINAL ROUTE TABLE")
    sys.stdout.flush()
    time.sleep(0.2)
    sys.exit(0)                                  # C2: os.exit -> sys.exit


def ifindex_of(iface):
    """Get interface ifindex via ioctl (no extra library)."""
    import fcntl
    SIOCGIFINDEX = 0x8933
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        raw = fcntl.ioctl(s.fileno(), SIOCGIFINDEX, struct.pack("256s", iface.encode()[:15]))
        return struct.unpack_from("i", raw, 16)[0]
    finally:
        s.close()


def main(argv=None):
    global STATE
    ap = argparse.ArgumentParser(description="RIPv2 / RIPng simulator (student framework)")
    ap.add_argument("-n", nargs=2, metavar=("IP0", "IP1"), help="IPv4 addresses of the two interfaces")
    ap.add_argument("-i", nargs=2, metavar=("IF0", "IF1"), help="interface names, e.g. eth0 eth1")
    ap.add_argument("-p", nargs=2, type=int, default=[24, 24], metavar=("LEN0", "LEN1"),
                    help="IPv4 prefix lengths (default 24)")
    ap.add_argument("-n6", nargs=2, metavar=("IP6_0", "IP6_1"), help="optional IPv6 addresses; enables RIPng when given")
    ap.add_argument("-p6", nargs=2, type=int, default=[64, 64], metavar=("LEN6_0", "LEN6_1"),
                    help="IPv6 prefix lengths (default 64)")
    ap.add_argument("-t", type=int, default=0, help="run seconds; 0 = daemon (OJ mode)")
    ap.add_argument("-s", type=int, default=0, help="alias of -t (legacy name)")
    ap.add_argument("--update-interval", type=int, default=DEFAULT_UPDATE_INTERVAL)
    ap.add_argument("--route-timeout", type=int, default=DEFAULT_ROUTE_TIMEOUT)
    ap.add_argument("--route-flush", type=int, default=DEFAULT_ROUTE_FLUSH)
    ap.add_argument("--poison-reverse", action="store_true", default=False,
                    help="send learned routes back as metric 16 (default: Cisco-style omission)")
    ap.add_argument("--omit-split-horizon", action="store_true", default=True,
                    help="Cisco-style omission on the incoming interface (default)")
    args = ap.parse_args(argv)

    if not args.i:
        ap.error("please provide two interface names with -i, e.g. -i eth0 eth1")
    if not args.n and not args.n6:
        ap.error("provide at least -n (IPv4) or -n6 (IPv6)")

    runtime = args.t or args.s or 0
    STATE = state = State(max(1, args.update_interval),
                          max(1, args.route_timeout),
                          max(1, args.route_flush))
    state.poison_reverse = bool(args.poison_reverse)

    # Build endpoints
    if args.n:
        for idx, (addr, ifname, plen) in enumerate(zip(args.n, args.i, args.p)):
            idx_if = ifindex_of(ifname)
            ep = Endpoint(AFI_IP, ifname, addr, plen, idx_if)
            state.endpoints.append(ep)
            state.table.add_direct(AFI_IP, ep.net[0], ep.net[1])
    if args.n6:
        for addr, ifname, plen in zip(args.n6, args.i, args.p6):
            idx_if = ifindex_of(ifname)
            ep = Endpoint(AFI_IP6, ifname, addr, plen, idx_if)
            state.endpoints.append(ep)
            state.table.add_direct(AFI_IP6, ep.net[0], ep.net[1])

    if not state.endpoints:
        ap.error("configure at least one IPv4 or IPv6 interface")

    log("=== RIP startup parameters ===")
    for ep in state.endpoints:
        log("  %-5s %-16s %s/%d" % (ep.iface, ep.addr, ep.net[0], ep.net[1]))
    log("  update interval %gs, timeout %ds, flush %ds%s" % (
        state.update_interval, state.table.timeout, state.table.flush,
        "; OJ mode %ds" % runtime if runtime else ""))

    # RX socket (one per family) + threads
    for afi in (AFI_IP, AFI_IP6):
        eps = [ep for ep in state.endpoints if ep.afi == afi]
        if not eps:
            continue
        try:
            sock, by_index = open_rx(afi, eps, state.table, state)
        except OSError as exc:
            log("[rx] %s listen failed: %s" % ("IPv4" if afi == AFI_IP else "IPv6", exc))
            continue
        state.sockets.append(sock)
        threading.Thread(target=rx_loop, args=(afi, sock, by_index, state.table, state),
                         daemon=True).start()

    for ep in state.endpoints:
        threading.Thread(target=tx_loop, args=(ep, state), daemon=True).start()
    threading.Thread(target=aging_loop, args=(state,), daemon=True).start()
    if runtime:
        threading.Thread(target=watcher, args=(runtime, state), daemon=True).start()

    log("RIP started; waiting for convergence (Ctrl+C to stop)")
    try:
        while not STOP.is_set():
            time.sleep(1)
            if not runtime:
                pass
    except KeyboardInterrupt:
        log("\nCtrl+C received; exiting")
        STOP.set()
    finally:
        with state.tx_ready:
            state.tx_ready.notify_all()
        time.sleep(0.3)
        for ep in state.endpoints:
            ep.close()
        for s in state.sockets:
            try:
                s.close()
            except OSError:
                pass
        if not state.final_printed:
            state.final_printed = True
            print_table(state, "FINAL ROUTE TABLE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
