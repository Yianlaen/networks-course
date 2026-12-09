import unittest
from contextlib import ExitStack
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
        self.assertEqual(self.announce(30, 16, gateway="10.0.0.1"), "poisoned")
        self.announce(200, 16, gateway="10.0.0.1")
        self.assertEqual(self.table.routes[self.prefix].gc_deadline, 270)
        self.announce(269)
        self.age(270)
        self.assertEqual(self.table.routes[self.prefix].metric, 2)
        self.assertIsNone(self.table.routes[self.prefix].gc_deadline)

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


if __name__ == "__main__":
    unittest.main()
