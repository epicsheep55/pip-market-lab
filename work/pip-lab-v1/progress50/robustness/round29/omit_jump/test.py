"""Python 3.12 -B. Synthetic paths and static lot limits only."""
import json
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def row(hour, net, symbol="SOL", debit=".62", duration=25):
    def stamp(offset):
        return (datetime(2026, 8, 1, tzinfo=UTC) + timedelta(hours=hour + offset)).strftime("%Y-%m-%dT%H:%MZ")
    return dict(decision=stamp(0), entry=stamp(1), exit=stamp(duration),
                symbol=symbol, debit=debit, net=str(net))


def run(rows, full=False, patch=None):
    case = ("full" if full else "restart", "kucoin", "0")
    name = "|".join(case)
    branches = {}
    for group in ("all", "no_zec"):
        keep = [r for r in rows if group == "all" or r["symbol"] != "ZEC"]
        positive = [r for r in keep if D(r["net"]) > 0]
        constrained = keep if full and len(keep) >= 100 else []
        branches[group] = dict(
            path=[r["decision"] for r in positive], net=str(sum(D(r["net"]) for r in positive)),
            path100=[r["decision"] for r in constrained],
            net100=str(sum(D(r["net"]) for r in constrained)) if constrained else None)
    if patch:
        patch(branches)
    report = analyze({case: rows}, {name: branches})
    return json.loads(json.dumps(report, allow_nan=False))[name]


class Funding(unittest.TestCase):
    def test_static_limits(self):
        rules = json.loads((Path(__file__).resolve().parents[4] / "teams/quantity_hold/Rules.json").read_bytes())
        self.assertEqual(len(rules), 7)
        for r in rules.values():
            self.assertGreater(D(r["tick"]), 0)
            self.assertLess(D(".62") / D(r["tick"]), D(r["maximum"]))
            self.assertLess(D(".62"), D(r["quote_max"]))
            self.assertGreater(D(r["step"]), 0)

    def test_empty_restart(self):
        result = run([])["all"]
        self.assertIsNone(result["path100"])
        self.assertFalse(result["path"]["positive"])

    def test_same_path_subtraction(self):
        x = run([row(0, "0.02", "ZEC"), row(30, "0.01")])["all"]["path"]
        self.assertEqual((x["count"], x["no_zec_count"], D(x["no_zec_net"])), (2, 1, D(".01")))
        self.assertTrue(x["funded"] and x["positive"] and x["no_zec_positive"])

    def test_zec_only(self):
        self.assertFalse(run([row(0, "0.01", "ZEC")])["all"]["path"]["no_zec_positive"])

    def test_equal_exit_rejected(self):
        with self.assertRaises(ValueError):
            run([row(0, ".1", duration=6), row(6, ".1")])

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            run([row(0, ".01")] * 2)

    def test_wrong_sum_rejected(self):
        with self.assertRaises(ValueError):
            run([row(0, ".1")], patch=lambda b: b["all"].update(net="0.100000000001"))

    def test_no_zec_leak(self):
        with self.assertRaises(ValueError):
            run([row(0, ".1", "ZEC")], patch=lambda b: b["no_zec"].update(b["all"]))

    def test_full_not_reachable(self):
        self.assertIsNone(run([row(30*i, ".01") for i in range(99)], True)["all"]["path100"])

    def test_short_count_rejected(self):
        with self.assertRaises(ValueError):
            run([row(0, ".01")], True,
                lambda b: b["all"].update(net100=".01", path100=[row(0, ".01")["decision"]]))

    def test_exactly_100_positive(self):
        x = run([row(30*i, ".01") for i in range(100)], True)["all"]["path100"]
        self.assertEqual((x["count"], x["wins"]), (100, 100))
        self.assertTrue(x["conditional_tight"])

    def test_forced_loss_at_boundary(self):
        book = [row(30*i, "-.10" if i < 18 else ".03") for i in range(100)]
        x = run(book, True)["all"]["path100"]
        self.assertEqual(D(x["min_cash"]), D("6.20"))
        self.assertEqual(x["conditional_ceiling"], x["net"])
        self.assertTrue(x["funded"] and x["conditional_tight"])

    def test_first_reduced_cap(self):
        book = [row(30*i, "-.10" if i < 19 else ".03") for i in range(100)]
        x = run(book, True)["all"]["path100"]
        self.assertLess(D(x["min_headroom"]), 0)
        self.assertFalse(x["funded"] or x["conditional_tight"] or x["downsizing_ruled_out"])

    def test_small_debit_not_prior_close_proof(self):
        book = [row(30*i, "-.10" if i < 19 else ".03", debit=".60") for i in range(100)]
        x = run(book, True)["all"]["path100"]
        self.assertTrue(x["funded"])
        self.assertFalse(x["full_terms_verified"])

    def test_reduced_size_on_negative_unit_spread(self):
        # Pure algebra on synthetic units. The same fixed charge applies to both.
        score = lambda q: D(q) * D("-.01") - D(".0004")
        self.assertTrue(score(6) < score(5) < 0)

    def test_restart_count_not_required_even_if_available(self):
        book = [row(6*i, ".01", duration=5) for i in range(100)]
        self.assertIsNone(run(book)["all"]["path100"])


if __name__ == "__main__":
    unittest.main()
