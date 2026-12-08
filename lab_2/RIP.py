#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CS305 A2 - RIPv2 / RIPng simulator.

Usage (generic documentation addresses; grading uses its own addresses):

    python3 RIP.py -n <IP0> <IP1> -i <IF0> <IF1> -p <LEN0> <LEN1> \
        [-n6 <IP6_0> <IP6_1>] [-p6 <LEN6_0> <LEN6_1>] [-t seconds]

    -t 0: run as a daemon (OJ mode); -t > 0: run N seconds, print FINAL ROUTE TABLE, exit (local debug).
    -s is a legacy alias of -t.
    --poison-reverse: send routes learned on the same interface back as metric 16.
    --omit-split-horizon: Cisco-style omission (default).
"""

import argparse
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
RIP_HEADER = struct.Struct("!BBH")
RIPV2_RTE = struct.Struct("!HHIIII")
RIPNG_RTE = struct.Struct("!16sHBB")
RTPROT_RIP = "189"        # Linux route protocol identifier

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
    return _run_ip(cmd + ["proto", RTPROT_RIP])


def kernel_route_del(afi: int, dst: str, prefix: int) -> bool:
    cmd = ["ip"] if afi == AFI_IP else ["ip", "-6"]
    return _run_ip(cmd + ["route", "flush", "exact", "%s/%d" % (dst, prefix),
                          "proto", RTPROT_RIP])


# --------------------------------------------------------------------------- #
# Routing table
# --------------------------------------------------------------------------- #
class Route(object):
    __slots__ = ("afi", "dst", "prefix", "nexthop", "metric", "iface",
                 "last_update", "gc_deadline", "delete_pending")

    def __init__(self, afi, dst, prefix, nexthop, metric, iface):
        self.afi = afi
        self.dst = dst
        self.prefix = prefix
        self.nexthop = nexthop
        self.metric = metric
        self.iface = iface
        self.last_update = time.monotonic()
        self.gc_deadline = None
        self.delete_pending = False

    @property
    def key(self):
        return (self.afi, self.dst, self.prefix)

    def __str__(self):
        state = " (in garbage collection)" if self.gc_deadline is not None else ""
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
    def _withdraw(self, route, now):
        route.metric = RIP_INF
        route.gc_deadline = now + self.flush
        route.delete_pending = not kernel_route_del(route.afi, route.dst, route.prefix)
        if route.delete_pending:
            log("[route] kernel withdrawal failed for %s/%d, will retry" % (route.dst, route.prefix))

    def update(self, afi, dst, prefix, nexthop, metric, iface) -> str:
        """Apply a received distance, charging one hop for the incoming link."""
        key = (afi, dst, prefix)
        distance = min(metric + 1, RIP_INF)
        with self.lock:
            if self.is_direct(*key):
                return "direct"
            route = self.routes.get(key)
            same_hop = route is not None and (route.nexthop, route.iface) == (nexthop, iface)
            if distance == RIP_INF:
                if same_hop and route.gc_deadline is None:
                    self._withdraw(route, time.monotonic())
                    return "poisoned"
                return "ignored"
            if route is not None and not same_hop and distance >= route.metric:
                return "ignored"
            if same_hop and route.gc_deadline is None:
                route.metric = distance
                route.last_update = time.monotonic()
                return "refreshed"
            if not kernel_route_add(afi, dst, prefix, nexthop, iface):
                log("[route] kernel install failed for %s/%d via %s dev %s" %
                    (dst, prefix, nexthop, iface))
                return "install failed"
            self.routes[key] = Route(afi, dst, prefix, nexthop, distance, iface)
            return "new" if route is None else "replaced"

    # ---- aging ----
    def expire(self):
        with self.lock:
            now = time.monotonic()
            for key, route in list(self.routes.items()):
                if route.gc_deadline is None:
                    if now - route.last_update >= self.timeout:
                        self._withdraw(route, now)
                        log("[aging] timeout %s/%d, metric=16" % (route.dst, route.prefix))
                    continue
                if route.delete_pending:
                    route.delete_pending = not kernel_route_del(*key)
                if now >= route.gc_deadline and not route.delete_pending:
                    del self.routes[key]
                    log("[aging] garbage collected %s/%d" % (route.dst, route.prefix))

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
def _parse_header(data, expected_version):
    if len(data) < RIP_HEADER.size or (len(data) - RIP_HEADER.size) % 20:
        return None
    cmd, version, reserved = RIP_HEADER.unpack_from(data)
    if cmd not in (1, 2) or version != expected_version or reserved != 0:
        return None
    return cmd


def build_ripv2_response(entries):
    packet = bytearray(RIP_HEADER.pack(2, RIP_VERSION, 0))
    for dst, prefix, nexthop, metric in entries:
        packet.extend(RIPV2_RTE.pack(AFI_IP, 0, v4_to_int(dst), v4_mask(prefix),
                                    v4_to_int(nexthop), metric))
    return bytes(packet)


def parse_ripv2(data):
    cmd = _parse_header(data, RIP_VERSION)
    if cmd is None or len(data) > RIP_HEADER.size + 25 * RIPV2_RTE.size:
        return None
    entries = []
    for afi, tag, addr, mask, hop, metric in RIPV2_RTE.iter_unpack(data[RIP_HEADER.size:]):
        if cmd == 1 and afi == 0:
            if len(data) == 24 and (tag, addr, mask, hop, metric) == (0, 0, 0, 0, RIP_INF):
                return cmd, RIP_VERSION, []  # Request for the entire table
            return None
        if afi != AFI_IP or not 1 <= metric <= RIP_INF:
            continue
        prefix = v4_mask_to_prefix(int_to_v4(mask))
        if mask == v4_mask(prefix):
            entries.append((int_to_v4(addr & mask), prefix, int_to_v4(hop), metric))
    if not entries and len(data) > RIP_HEADER.size:
        return None
    return cmd, RIP_VERSION, entries


def build_ripng_response(entries):
    packet = bytearray(RIP_HEADER.pack(2, RIPNG_VERSION, 0))
    current_hop = "::"
    for dst, prefix, nexthop, metric in entries:
        if nexthop != current_hop:
            packet.extend(RIPNG_RTE.pack(v6_pack(nexthop), 0, 0, 0xff))
            current_hop = nexthop
        packet.extend(RIPNG_RTE.pack(v6_pack(dst), 0, prefix, metric))
    return bytes(packet)


def parse_ripng(data):
    cmd = _parse_header(data, RIPNG_VERSION)
    if cmd is None:
        return None
    entries = []
    nexthop = "::"
    for addr, _tag, prefix, metric in RIPNG_RTE.iter_unpack(data[RIP_HEADER.size:]):
        link_local = addr[0] == 0xfe and addr[1] & 0xc0 == 0x80
        if metric == 0xff:  # RFC 2080 next-hop RTE applies to subsequent prefixes.
            nexthop = v6_unpack(addr) if link_local else "::"
        elif prefix <= 128 and 1 <= metric <= RIP_INF and not link_local and addr[0] != 0xff:
            dst, prefix = v6_network(v6_unpack(addr), prefix)
            entries.append((dst, prefix, nexthop, metric))
    if not entries and len(data) > RIP_HEADER.size:
        return None
    return cmd, RIPNG_VERSION, entries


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
        self.net = v4_network(addr, prefix) if afi == AFI_IP else v6_network(addr, prefix)
        self.tx = self._make_tx()

    def _make_tx(self):
        if self.afi == AFI_IP:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("", RIP_PORT))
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
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_UNICAST_HOPS, 255)
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("::", RIPNG_PORT))
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_IF, self.ifindex)
            try:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_MULTICAST_LOOP, 0)
            except OSError:
                pass
        # Multicast output already selects its interface above. Binding TX sockets
        # to the device would also direct incoming unicast requests away from RX.
        s.settimeout(2.0)
        return s

    def send(self, entries, destination=None):
        if self.afi == AFI_IP:
            build = build_ripv2_response
            target = destination or (RIP_MCAST, RIP_PORT)
        else:
            build = build_ripng_response
            target = destination or (RIPNG_MCAST, RIPNG_PORT, 0, self.ifindex)
        # The RIPv2 limit also fits RIPng's minimum link MTU, even with next-hop RTEs.
        for start in range(0, len(entries), 25):
            self.tx.sendto(build(entries[start:start + 25]), target)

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
            if afi == AFI_IP6 and level == socket.IPPROTO_IPV6 and ctype == getattr(socket, "IPV6_PKTINFO", 50):
                return struct.unpack_from("I", cdata, 16)[0]
        except struct.error:
            continue
    return None


def open_rx(afi, endpoints, table, state):
    """Join the RIP group on each interface and request the receiving ifindex."""
    family = socket.AF_INET if afi == AFI_IP else socket.AF_INET6
    sock = socket.socket(family, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if afi == AFI_IP:
            sock.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_PKTINFO", 8), 1)
            sock.bind(("", RIP_PORT))
            for ep in endpoints:
                membership = socket.inet_aton(RIP_MCAST) + socket.inet_aton(ep.addr)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
        else:
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_RECVPKTINFO, 1)
            sock.bind(("::", RIPNG_PORT))
            for ep in endpoints:
                membership = v6_pack(RIPNG_MCAST) + struct.pack("=I", ep.ifindex)
                sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_JOIN_GROUP, membership)
        sock.settimeout(1.0)
    except OSError:
        sock.close()
        raise
    state.local_addrs.update(ep.addr for ep in endpoints)
    return sock, {ep.ifindex: ep for ep in endpoints}


def rx_loop(afi, sock, by_index, table, state):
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
            reply = _full_table_entries(state, afi, ep.iface, poison=state.poison_reverse)
            try:
                ep.send(reply, src)
                log("[rx] Request received; returned %d routes to %s" % (len(reply), src[0]))
            except OSError as exc:
                log("[rx] Request reply failed: %s" % exc)
            continue
        if cmd != 2:
            continue
        log("[rx] Response from %-16s via %-5s: %d entries" % (src[0], ep.iface, len(entries)))
        for dst, prefix, nexthop, metric in entries:
            nh = nexthop
            if nexthop in ("0.0.0.0", "::") or (
                    afi == AFI_IP and v4_network(nexthop, ep.prefix) != ep.net):
                nh = src[0]
            action = table.update(afi, dst, prefix, nh, metric, ep.iface)
            if action.startswith(("new", "replace", "poisoned")):
                log("      %-32s metric=%-2d → %s" % ("%s/%d" % (dst, prefix), metric, action))


def _full_table_entries(state, afi, iface, poison=False):
    # An unspecified next hop directs the neighbor to forward through the sender.
    nexthop = "0.0.0.0" if afi == AFI_IP else "::"
    entries = [(ep.net[0], ep.net[1], nexthop, 1) for ep in state.endpoints
               if ep.afi == afi and ep.iface != iface]
    with state.table.lock:
        for route in state.table.routes.values():
            if route.afi != afi:
                continue
            metric = route.metric
            if route.iface == iface:
                if not poison:
                    continue
                metric = RIP_INF
            entries.append((route.dst, route.prefix, nexthop, metric))
    return entries


# --------------------------------------------------------------------------- #
# Main flow
# --------------------------------------------------------------------------- #
class State(object):
    def __init__(self, update_interval, timeout, flush):
        self.local_addrs = set()
        self.update_interval = update_interval
        self.table = RouteTable(timeout, flush)
        self.endpoints = []
        self.sockets = []
        self.final_printed = False
        self.poison_reverse = False


STATE = None


def tx_loop(ep, state):
    """Periodic multicast; stop_event.wait() is a real sleep (fixes C1 busy-loop)."""
    log("[tx] %-5s (%s) ready; sending every %gs" % (ep.iface, ep.addr, state.update_interval))
    first = True
    while True:
        entries = _full_table_entries(state, ep.afi, ep.iface, poison=state.poison_reverse)
        if entries:
            try:
                ep.send(entries)
            except OSError as exc:
                log("[tx] %s send failed: %s" % (ep.iface, exc))
            else:
                if first:
                    log("[tx] %-5s first send %d entries: %s" % (
                        ep.iface, len(entries),
                        ", ".join("%s/%d m%d" % (d, p, m) for d, p, _nh, m in entries)))
                    first = False
        if STOP.wait(state.update_interval):
            return


def aging_loop(state):
    while True:
        state.table.expire()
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
    ap = argparse.ArgumentParser(description="RIPv2 / RIPng simulator")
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
