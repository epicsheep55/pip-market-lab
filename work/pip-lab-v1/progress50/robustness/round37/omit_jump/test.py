import json
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from module import analyze


def row(day, delay, prior, holding, symbol="ETH", units="1"):
    if not isinstance(holding, tuple):
        holding = (holding,) * 4
    o1 = D(100) + D(delay)
    marks = {h: dict(raw_exit=str(o1 + D(change)), gross=str(D(units) * D(change)))
             for h, change in zip((1, 4, 12, 24), holding, strict=True)}
    return dict(decision=f"2026-08-{day:02d}T00:00Z", symbol=symbol,
                c2=str(100 - D(prior)), c1="100", o0="100", c0=str(o1), o1=str(o1),
                units=units, marks=marks)


def run(rows):
    key = ("restart", "kucoin", "0")
    result = analyze({key: rows})
    return json.loads(json.dumps(result, allow_nan=False))["|".join(key)]


class Omission(unittest.TestCase):
    def test_empty_and_singleton(self):
        result = run([row(1, 1, 0, 0)])
        self.assertIsNone(result["zec"]["1"]["weakest"])
        for group in ("all", "zec"):
            x = result[group]["1"]
            self.assertFalse(x["robust"] or x["prior_robust"] or x["stable"])
            self.assertEqual(x["passes"], 0)

    def test_robust_all_horizons(self):
        result = run([row(3, 2, 0, 1), row(1, 2, 0, 1)])
        for x in result["all"].values():
            self.assertTrue(x["robust"] and x["prior_robust"] and x["joint_robust"])
            self.assertEqual(x["weakest"]["decision"], "2026-08-01T00:00Z")

    def test_same_row_both_sides(self):
        x = run([row(1, 10, 9, 9), row(3, 1, 0, 0)])["all"]["1"]
        self.assertEqual((x["passes"], x["prior_passes"]), (2, 2))

    def test_positive_required(self):
        x = run([row(1, -1, -2, -3), row(3, 0, -1, -1)])["all"]["1"]
        self.assertEqual((x["passes"], x["prior_passes"]), (0, 0))
        self.assertTrue(x["stable"] and x["prior_stable"])

    def test_control_and_holding_need_same_deletion(self):
        x = run([row(1, 1, 0, 1), row(3, 1, 1, 0)])["all"]["1"]
        self.assertEqual((x["passes"], x["prior_passes"], x["joint_passes"]), (1, 1, 0))
        self.assertFalse(x["joint_robust"])

    def test_negative_omission_can_reverse_verdict(self):
        x = run([row(1, -6, 0, 0), row(3, 1, 0, 0), row(5, 2, 0, 0)])["all"]["1"]
        self.assertEqual((x["n"], x["passes"], x["original"], x["stable"]), (3, 1, False, False))

    def test_small_strict_margin_and_tie(self):
        x = run([row(1, "1.000000000001", 1, 1), row(3, 1, 1, 1)])["all"]["4"]
        self.assertEqual((x["passes"], x["prior_passes"], x["weakest"]["margin"]), (1, 1, "0"))
        self.assertEqual(x["weakest"]["decision"], "2026-08-01T00:00Z")

    def test_brute_force_all_cohorts(self):
        rows = [row(1, 2, 1, (1, 4, -3, 0), units=".21"),
                row(3, -2, -3, (-2, 0, 2, 4), "ZEC", ".6"),
                row(5, 3, 3, (1, 2, 4, 2), "XRP", ".3"),
                row(7, 1, -1, (4, 0, 1, -7), "ZEC", ".7"),
                row(9, 1, 1, (0, -1, -4, 0), units=".111")]
        result = run(rows)
        for group in ("all", "zec", "other"):
            cohort = [r for r in rows if group == "all" or (group == "zec") == (r["symbol"] == "ZEC")]
            for h in (1, 4, 12, 24):
                checks = []
                for excluded in cohort:
                    delay = prior = holding = D(0)
                    for r in cohort:
                        if r is excluded:
                            continue
                        q = D(r["units"])
                        delay += q * (D(r["o1"]) - D(r["c1"]))
                        prior += q * (D(r["c1"]) - D(r["c2"]))
                        holding += q * (D(r["marks"][h]["raw_exit"]) - D(r["o1"]))
                    checks.append((delay > 0 and delay > holding, delay > 0 and delay > prior))
                x = result[group][str(h)]
                self.assertEqual(x["n"], len(cohort))
                self.assertEqual(x["passes"], sum(a for a, _ in checks))
                self.assertEqual(x["prior_passes"], sum(b for _, b in checks))
                self.assertEqual(x["joint_passes"], sum(a and b for a, b in checks))

    def test_missing_and_inconsistent_inputs(self):
        for key, value in (("o1", None), ("c2", "NaN"), ("units", "0"), ("execution", "binance")):
            with self.subTest(field=key), self.assertRaises(ValueError):
                run([dict(row(1, 1, 0, 2), **{key: value})])
        bad = row(1, 1, 0, 2)
        bad["marks"][4]["gross"] = "0"
        with self.assertRaises(ValueError):
            run([bad])
        del bad["marks"][4]
        with self.assertRaises(ValueError):
            run([bad])
        with self.assertRaises(ValueError):
            run([row(1, 1, 0, 2)] * 2)


if __name__ == "__main__":
    unittest.main()
