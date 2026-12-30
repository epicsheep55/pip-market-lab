"""Constructed comparisons and the existing selection ledger only."""
import unittest
from fractions import Fraction as Q

from timing import pair, peer_slots, summary, selections, required_keys, money


def fake(d, delta, symbol="SOL"):
    return dict(decision=d, month=d[:7], symbol=symbol, net=Q(1, 5),
                difference=Q(delta) if delta is not None else None, peers=3 if delta is not None else 0)


class TimingTests(unittest.TestCase):
    def test_first_calendar_month(self):
        times = list(peer_slots("early", "2024-07-08T18:00Z"))
        self.assertEqual(len(times), 23)
        self.assertEqual((times[0], times[-1]), ("2024-07-09T18:00Z", "2024-07-31T18:00Z"))

    def test_final_calendar_month(self):
        self.assertEqual(len(list(peer_slots("early", "2025-07-23T18:00Z"))), 22)
        self.assertEqual(len(list(peer_slots("later", "2026-12-26T18:00Z"))), 25)
        for p, instant in (("early", "2025-07-24T00:00Z"), ("recent", "2026-12-27T00:00Z"),
                           ("later", "2025-08-02T07:00Z"), ("recent", "2026-07-31T18:00Z")):
            with self.assertRaises(ValueError):
                list(peer_slots(p, instant))

    def test_restart_clock(self):
        own = "2026-08-01T12:00Z"
        recent = list(peer_slots("recent", own))
        self.assertEqual(recent, list(peer_slots("later", own)))
        self.assertEqual(len(recent), 30)
        self.assertNotIn(own, recent)
        self.assertTrue(all(t.startswith("2026-08-") and t.endswith("T12:00Z") for t in recent))

    def test_exact_peers_and_entry_rejections(self):
        t = dict(period="early", micro="200", decision="2024-07-08T00:00Z", symbol="ETH", net="0.75")
        keys = [("early", 200, d, "ETH") for d in peer_slots("early", t["decision"])]
        prices = dict.fromkeys(keys, "close")
        prices[keys[0]], prices[keys[1]], prices[keys[2]] = Q(1, 3), Q(2, 3), "open"
        result = pair(t, prices)
        self.assertEqual((result["peers"], result["peer_mean"], result["difference"]), (2, Q(1, 2), Q(1, 4)))
        self.assertEqual((result["close_rejects"], result["open_rejects"]), (20, 1))
        self.assertEqual(result["peer_dates"], "2024-07-09T00:00Z|2024-07-10T00:00Z")
        prices[keys[0]] = prices[keys[1]] = "close"
        self.assertIsNone(pair(t, prices)["difference"])
        prices[keys[0]] = "unresolved"
        with self.assertRaises(ValueError):
            pair(t, prices)
        del prices[keys[0]]
        with self.assertRaises(KeyError):
            pair(t, prices)

    def test_best_tie_and_distinct_month(self):
        rows = [fake("2024-08-02", 4), fake("2024-07-09", -1), fake("2024-08-01", 3), fake("2024-07-08", 4)]
        out, _ = summary("early", 0, "all", rows)
        self.assertEqual((out["mean"], out["median"]), (Q(5, 2), Q(7, 2)))
        self.assertEqual((out["best_decision"], out["best_month"]), ("2024-07-08", "2024-08"))
        self.assertEqual((out["no_best"], out["no_month"]), (Q(2), Q(3, 2)))

    def test_month_tie_unpaired_and_partitions(self):
        rows = [fake("2024-08-05", 2, "ZEC"), fake("2024-07-09", None), fake("2024-07-08", 2)]
        out, counts = summary("early", 0, "all", rows)
        self.assertEqual((out["best_month"], out["net"], out["unpaired"]), ("2024-07", Q(3, 5), 1))
        self.assertEqual((len(counts), counts[0]["selections"]), (31, 1))
        zec, _ = summary("early", 0, "zec", rows)
        rest, _ = summary("early", 0, "other", rows)
        self.assertEqual((zec["selections"], rest["selections"]), (1, 2))
        self.assertIsNone(zec["no_best"])
        self.assertIsNone(zec["no_month"])

    def test_nonpositive_never_removed(self):
        rows = [fake("2024-08-03", 0), fake("2024-08-02", -2), fake("2024-07-09", -1)]
        out, _ = summary("early", 0, "all", rows)
        self.assertEqual((out["mean"], out["no_best"], out["no_month"]), (-1, -1, -1))
        self.assertEqual((out["best_month"], out["best_decision"], out["positive"]), ("", "", 0))

    def test_precision(self):
        self.assertEqual(money(Q(1, 3)), "0." + "3" * 50)

    def test_known_selection_coverage(self):
        records, unique, _ = selections()
        self.assertEqual(sum(len(x) for x in records.values()), 907)
        self.assertEqual(len(unique), 821)
        self.assertEqual(len(required_keys(records, unique)), 16986)


if __name__ == "__main__":
    unittest.main(verbosity=2)
