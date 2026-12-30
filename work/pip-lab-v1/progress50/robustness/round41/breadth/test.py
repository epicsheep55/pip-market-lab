"""Synthetic intersection and exact-mean checks. No archived records are read."""
from fractions import Fraction as F
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def observation(feed, day=1, coin="ETH", year=2026, hour="00", fee="0",
                picked=F(1, 3), peer=F(-1, 7)):
    return dict(feed=feed, micro=fee, phase=hour, restart=str(int(year == 2026)),
                decision=f"{year}-08-{day:02d}T{hour}:00Z", symbol=coin,
                picked=picked, peer=peer, diff=picked-peer, peer_net="0.00",
                peer_symbols="SOL ZEC", terms={})


K, B = "kucoin", "binance"


class Common(unittest.TestCase):
    def test_every_empty_key_serializable(self):
        out = json.loads(json.dumps(analyze([])))
        self.assertEqual(len(out), 64)
        for result in out.values():
            for name in ("common", "same_pick"):
                self.assertEqual(result[name], dict(n=0, picked=None, peer=None, diff=None))

    def test_nomination_mismatch_is_still_common(self):
        out = analyze([observation(K), observation(B, coin="SOL", picked=F(-1, 8))])
        k, b = (out[f"full|{feed}|0|00|all"] for feed in (K, B))
        self.assertEqual(k["common"], dict(n=1, picked="1/3", peer="-1/7", diff="10/21"))
        self.assertEqual(b["common"]["picked"], "-1/8")
        self.assertEqual(b["same_pick"]["n"], 0)

    def test_exclude_zec_before_intersection_preserve_peer(self):
        rows = [observation(K, coin="ZEC"), observation(B),
                observation(K, 2), observation(B, 2)]
        out = analyze(rows)
        for feed in (K, B):
            self.assertEqual(out[f"full|{feed}|0|00|all"]["common"]["n"], 2)
            cell = out[f"full|{feed}|0|00|other"]
            self.assertEqual(cell["common"], dict(n=1, picked="1/3", peer="-1/7", diff="10/21"))
            self.assertEqual(cell["same_pick"], cell["common"])

    def test_restart_and_exact_means(self):
        out = analyze([observation(f, year=y, picked=p)
                       for f in (K, B) for y, p in [(2025, F(1, 9)), (2026, F(1, 5))]])
        self.assertEqual(out["full|kucoin|0|00|all"]["common"]["picked"], "7/45")
        self.assertEqual(out["restart|kucoin|0|00|all"]["common"]["picked"], "1/5")

    def test_no_cross_fee_or_cross_phase(self):
        rows = [observation(K), observation(B, fee="200"), observation(B, hour="06")]
        self.assertFalse(any(v["common"]["n"] for v in analyze(rows).values()))

    def test_unmatched_excluded(self):
        r = dict(observation(B), picked=None, peer=None, diff=None)
        self.assertEqual(analyze([observation(K), r])["full|kucoin|0|00|all"]["common"]["n"], 0)

    def test_duplicate_decision(self):
        with self.assertRaises(ValueError):
            analyze([observation(K), observation(K, coin="SOL")])

    def test_partial_amounts(self):
        with self.assertRaises(ValueError):
            analyze([dict(observation(K), peer=None)])

    def test_bad_difference(self):
        with self.assertRaises(ValueError):
            analyze([dict(observation(K), diff=F(0))])

    def test_wrong_decision_hour(self):
        with self.assertRaises(ValueError):
            analyze([dict(observation(K), phase="06")])


if __name__ == "__main__":
    unittest.main()
