import socket
import struct
import unittest
from unittest.mock import patch

if __package__:
    from . import RIP
else:
    import RIP


def v4_entry(dst, mask, metric=1, hop="0.0.0.0"):
    return struct.pack("!HH4s4s4sI", 2, 0, socket.inet_aton(dst), socket.inet_aton(mask),
                       socket.inet_aton(hop), metric)


def v6_entry(dst, prefix, metric):
    return struct.pack("!16sHBB", socket.inet_pton(socket.AF_INET6, dst), 0, prefix, metric)


class PacketTests(unittest.TestCase):
    def test_ripv2_valid_entries_survive_invalid_destinations_and_reserved_header(self):
        packet = bytearray(struct.pack("!BBH", 2, 2, 1))
        for dst in ("0.1.2.3", "127.0.0.1", "224.0.0.9", "255.255.255.255"):
            packet.extend(v4_entry(dst, "255.255.255.255"))
        packet.extend(v4_entry("192.0.2.0", "255.255.255.0", hop="224.0.0.9"))
        self.assertEqual(RIP.parse_ripv2(packet), (2, 2, [("192.0.2.0", 24, "0.0.0.0", 1)]))

    def test_unconfigured_authentication_rejects_entire_response(self):
        auth = struct.pack("!HH16s", 0xffff, 2, b"")
        packet = struct.pack("!BBH", 2, 2, 0) + auth + v4_entry("192.0.2.0", "255.255.255.0")
        self.assertIsNone(RIP.parse_ripv2(packet))

    def test_zero_mask_does_not_turn_networks_subnets_or_hosts_into_default_routes(self):
        table = RIP.RouteTable(180, 240)
        table.add_direct(RIP.AFI_IP, "172.16.1.0", 24)
        expected = [("0.0.0.0", 0), ("10.0.0.0", 8), ("172.16.0.0", 16),
                    ("172.16.2.0", 24), ("172.16.2.7", 32), ("192.0.2.0", 24),
                    ("198.51.100.7", 32)]
        packet = struct.pack("!BBH", 2, 2, 0) + b"".join(v4_entry(dst, "0.0.0.0") for dst, _ in expected)
        with patch.object(RIP, "kernel_route_add", return_value=True):
            for dst, prefix, _, metric in RIP.parse_ripv2(packet)[2]:
                table.update(RIP.AFI_IP, dst, prefix, "10.1.1.1", metric, "eth0")
        self.assertEqual(set(table.routes), {(RIP.AFI_IP, dst, prefix) for dst, prefix in expected})

    def test_full_table_and_specific_requests(self):
        v4_request = struct.pack("!BBH", 1, 2, 0)
        wildcard = struct.pack("!HHIIII", 0, 0, 0, 0, 0, 16)
        self.assertEqual(RIP.parse_ripv2(v4_request + wildcard), (1, 2, []))
        v6_request = struct.pack("!BBH", 1, 1, 0)
        self.assertEqual(RIP.parse_ripng(v6_request + v6_entry("::", 0, 16)), (1, 1, []))
        self.assertEqual(RIP.parse_ripv2(v4_request + v4_entry("192.0.2.0", "255.255.255.0", 0))[2],
                         [("192.0.2.0", 24, "0.0.0.0", 0)])
        self.assertEqual(RIP.parse_ripng(v6_request + v6_entry("2001:db8::", 64, 0))[2],
                         [("2001:db8::", 64, "::", 0)])

    def test_ripng_default_and_scoped_prefixes(self):
        header = struct.pack("!BBH", 2, 1, 0)
        packet = header + v6_entry("ff02::9", 0, 1) + v6_entry("fe80::", 64, 1) + v6_entry("ff00::", 8, 1)
        self.assertEqual(RIP.parse_ripng(packet), (2, 1, [("::", 0, "::", 1)]))
        self.assertEqual(RIP.build_ripng_response([("fe80::", 64, "::", 1), ("ff00::", 8, "::", 1),
                                                   ("::", 0, "::", 1)]), header + v6_entry("::", 0, 1))

    def test_ripng_next_hop_resets_to_sender_after_link_local_next_hop(self):
        routes = [("2001:db8:1::", 64, "fe80::1", 2), ("2001:db8:2::", 64, "2001:db8::1", 3)]
        expected = (struct.pack("!BBH", 2, 1, 0) + v6_entry("fe80::1", 0, 255) +
                    v6_entry("2001:db8:1::", 64, 2) + v6_entry("::", 0, 255) + v6_entry("2001:db8:2::", 64, 3))
        self.assertEqual(RIP.build_ripng_response(routes), expected)
        self.assertEqual(RIP.parse_ripng(expected)[2], [routes[0], ("2001:db8:2::", 64, "::", 3)])
