import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import RIP
else:
    import RIP


class RouteTimerTests(unittest.TestCase):
    prefix = (RIP.AFI_IP, "198.51.100.0", 24)
    gateway = "10.0.0.3"

    def setUp(self):
        self.table = RIP.RouteTable(180, 240)
        patches = ExitStack()
        self.addCleanup(patches.close)
        self.clock = patches.enter_context(patch.object(RIP.time, "time", return_value=0))
        patches.enter_context(patch.object(RIP, "kernel_route_add", return_value=True))
        self.delete = patches.enter_context(patch.object(RIP, "kernel_route_del", return_value=True))
        patches.enter_context(patch.object(RIP, "log"))

    def announce(self, at, metric=1, *, gateway=gateway):
        self.clock.return_value = at
        return self.table.update(*self.prefix, gateway, metric, "eth0")

    def age(self, at):
        self.clock.return_value = at
        self.table.expire()

    def test_alternative_with_equal_metric_does_not_refresh_route(self):
        self.announce(0)
        self.assertEqual(self.announce(170, gateway="10.0.0.2"), "ignored")
        self.age(179)
        self.assertEqual(self.table.routes[self.prefix].metric, 2)
        self.age(180)
        self.assertEqual(self.table.routes[self.prefix].metric, 16)
        self.delete.assert_called_once_with(*self.prefix)
        self.age(419)
        self.assertIn(self.prefix, self.table.routes)
        self.age(420)
        self.assertNotIn(self.prefix, self.table.routes)

    def test_explicit_withdrawal_of_known_prefix_and_recovery(self):
        self.announce(0)
        self.assertEqual(self.announce(30, 16), "poisoned")
        self.announce(200, 16)
        self.assertEqual(self.table.routes[self.prefix].gc_deadline, 270)
        self.announce(269)
        self.age(270)
        self.assertEqual(self.table.routes[self.prefix].metric, 2)
        self.assertIsNone(self.table.routes[self.prefix].gc_deadline)

    def test_other_neighbors_poison_does_not_withdraw_or_refresh(self):
        for key, current, other in [
            (self.prefix, self.gateway, "10.0.0.1"),
            ((RIP.AFI_IP6, "2001:db8::", 64), "fe80::1", "fe80::2"),
        ]:
            with self.subTest(key=key):
                self.clock.return_value = 0
                self.table.update(*key, current, 1, "eth0")
                self.clock.return_value = 170
                for gateway, iface in [(other, "eth0"), (current, "eth1")]:
                    self.assertEqual(self.table.update(*key, gateway, 16, iface), "ignored")
                route = self.table.routes[key]
                self.assertEqual((route.metric, route.last_update, route.gc_deadline), (2, 0, None))
        self.delete.assert_not_called()
        self.age(180)
        self.assertEqual(self.delete.call_count, 2)

    def test_late_poison_does_not_postpone_gc_between_aging_scans(self):
        self.announce(0)
        self.announce(180.5, 16)
        self.assertEqual(self.table.routes[self.prefix].gc_deadline, 420)
        self.age(420)
        self.assertNotIn(self.prefix, self.table.routes)

    def test_alternate_route_can_replace_expired_route_before_next_scan(self):
        self.announce(0)
        self.assertEqual(self.announce(179, 4, gateway="10.0.0.2"), "ignored")
        self.assertEqual(self.announce(180.5, 4, gateway="10.0.0.2"), "replaced")
        route = self.table.routes[self.prefix]
        self.assertEqual((route.nexthop, route.metric), ("10.0.0.2", 5))
        self.assertIsNone(route.gc_deadline)

    def test_periodic_updates_keep_the_route_past_both_deadlines(self):
        self.announce(0)
        for second in range(30, 601, 30):
            self.age(second)
            self.assertEqual(self.announce(second), "refreshed")
        self.age(779)
        self.assertEqual(self.table.routes[self.prefix].metric, 2)
        self.delete.assert_not_called()

    def test_rejected_kernel_install_does_not_replace_active_route(self):
        self.announce(0)
        self.announce(30, 4)
        with patch.object(RIP, "kernel_route_add", return_value=False):
            self.assertEqual(self.announce(40, 1, gateway="10.0.0.2"), "install failed")
        route = self.table.routes[self.prefix]
        self.assertEqual((route.nexthop, route.metric, route.last_update), (self.gateway, 5, 30))

    def test_timeout_notifies_only_the_other_interface_and_skips_recovered_routes(self):
        state = RIP.State(30, 180, 240)
        state.table = self.table
        state.endpoints = [SimpleNamespace(afi=afi, iface=iface, pending_withdrawals=set())
                           for afi, iface in [(RIP.AFI_IP, "eth0"), (RIP.AFI_IP, "eth1"), (RIP.AFI_IP6, "eth1")]]
        self.announce(0)
        self.clock.return_value = 180
        with patch.object(RIP.STOP, "wait", return_value=True):
            RIP.aging_loop(state)
        self.assertEqual([ep.pending_withdrawals for ep in state.endpoints], [set(), {self.prefix}, set()])
        self.assertEqual(self.table.expire(), [])
        self.assertEqual(RIP._full_table_entries(state, RIP.AFI_IP, "eth1", withdrawals={self.prefix}),
                         [(self.prefix[1], 24, "0.0.0.0", 16)])
        self.announce(181)
        self.assertEqual(RIP._full_table_entries(state, RIP.AFI_IP, "eth1", withdrawals={self.prefix}), [])

    def test_trigger_coalescing_preserves_periodic_deadline(self):
        state = RIP.State(10, 180, 240)
        ep = SimpleNamespace(afi=RIP.AFI_IP, iface="eth1", addr="11.0.0.1", pending_withdrawals=set(),
                             send=lambda entries: None)
        keys = [(RIP.AFI_IP, f"192.0.{i}.0", 24) for i in range(5)]
        arrivals = [(1, keys[0]), (2, keys[1]), (3, keys[2]), (7, keys[3]), (9.5, keys[4])]
        sends = []

        def wake(timeout):
            deadline = self.clock.return_value + timeout
            if arrivals and arrivals[0][0] <= deadline:
                deadline, key = arrivals.pop(0)
                ep.pending_withdrawals.add(key)
            self.clock.return_value = deadline

        def build(_state, _afi, _iface, _poison, withdrawals):
            sends.append((self.clock.return_value, withdrawals))
            return [("192.0.2.0", 24, "0.0.0.0", 16)]

        with ExitStack() as patches:
            patches.enter_context(patch.object(state.tx_ready, "wait", side_effect=wake))
            patches.enter_context(patch.object(RIP.random, "uniform", return_value=4))
            patches.enter_context(patch.object(RIP, "_full_table_entries", side_effect=build))
            stop = patches.enter_context(patch.object(RIP, "STOP"))
            stop.is_set.side_effect = lambda: bool(sends and sends[-1][0] >= 10)
            RIP.tx_loop(ep, state)
        self.assertEqual(sends, [(0, None), (1, {keys[0]}), (5, {keys[1], keys[2]}),
                                 (9, {keys[3]}), (10, None)])
        self.assertFalse(ep.pending_withdrawals)


if __name__ == "__main__":
    unittest.main()
