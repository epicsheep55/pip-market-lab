import unittest

from data.feeds import _rank, _shortlist
from data.mock import strong


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.pool = [strong(1, mint=str(i), volume_5m=50_000-i*3000, age_minutes=100-i)
                     for i in range(10)]

    def test_activity_leader_young_launch_and_broad_coverage(self):
        previous = {}
        seen = set()
        for tick in range(12):
            picks = [c.mint for c in _shortlist(self.pool, 3, tick, previous)]
            self.assertEqual(picks[0], "0")
            self.assertEqual(len(set(picks)), 3)
            if not tick:
                self.assertEqual(picks[1], "9")
            seen.update(picks)
        self.assertEqual(len(seen), 10)

    def test_pools_outside_risk_targets_do_not_displace_eligible_ones(self):
        prior = {}
        self.assertEqual(_shortlist(self.pool, 0, 1, prior), [])
        self.assertEqual(len(_shortlist(self.pool, 1, 1, prior)), 1)
        self.assertEqual(len(_shortlist(self.pool, 2, 1, prior)), 2)
        self.assertEqual(len(_shortlist(self.pool, 1000, 1, prior)), 6)
        self.assertEqual(len(_shortlist(self.pool[:1], 3, 1, prior)), 1)
        self.assertEqual(prior, {"0": 1})
        for tick in range(10):
            result = _shortlist(self.pool + [strong(1, mint="thin", liquidity_usd=800,
                                 volume_5m=100000)], 3, tick, prior)
            self.assertNotIn("thin", [c.mint for c in result])

    def test_large_inactive_pool_never_displaces_active_leads(self):
        steady = strong(1, mint="steady", volume_5m=100_000, volume_1h=1_200_000, age_minutes=1441)
        young = strong(1, mint="young", volume_5m=1001, volume_1h=None, age_minutes=10)
        surge = strong(1, mint="surge", volume_5m=1000, volume_1h=6500, age_minutes=1441)
        old = strong(1, mint="old", volume_5m=1000, volume_1h=6501, age_minutes=1441)
        quiet = strong(1, mint="quiet", volume_5m=999, volume_1h=999, age_minutes=1440)
        low = strong(1, mint="low", volume_5m=500_000, age_minutes=50, liquidity_usd=24_999)
        self.assertGreater(_rank(surge), _rank(steady))
        self.assertGreater(_rank(young), _rank(steady))
        self.assertGreater(_rank(surge), _rank(old))
        self.assertGreater(_rank(young), _rank(quiet))
        self.assertGreater(_rank(steady), _rank(low))
        group = [steady, old, young, surge, quiet, low]
        previous = {}
        for tick in range(4):
            self.assertEqual([c.mint for c in _shortlist(group, 1, tick, previous)], ["surge"])
            self.assertEqual([c.mint for c in _shortlist(group, 2, tick, previous)], ["surge", "young"])
        self.assertEqual(len(_shortlist(group, 4, 5, previous)), 4)

    def test_age_and_volume_boundaries_and_incomplete_hourly_volume(self):
        for age, hour, volume, active in (
                (9, 15000, 1000, False), (10, 15000, 1000, True), (1440, None, 1000, True),
                (1440.1, None, 1000, False), (1441, 900, 1000, False), (1441, 1000, 1000, True),
                (1441, 6500, 1000, True), (1441, 6501, 1000, False), (30, 999, 999, False)):
            lead = strong(1, age_minutes=age, volume_1h=hour, volume_5m=volume)
            self.assertEqual(_rank(lead)[1], active)
