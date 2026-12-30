"""Deterministic, isolated PIP-286 checks. No market files are opened."""
import hashlib
import json
import random
import sys
import unittest
from copy import deepcopy
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fixtures import compact, row, sample
from rebuild import Mismatch, calculate, check, dollars, screen


def case(h, bp=50, arm="liquid"):
    return calculate(h)[arm][str(bp)]


def usd(x):
    n = round(x*1000000)
    return ("-" if n < 0 else "") + "%d.%06d" % divmod(abs(n), 1000000)


def stable():
    return compact([row(i) for i in range(1, 6)])


def reversal():
    return compact([row(1, 10), row(2, 10)], [row(1, 100), row(2, 10)],
                   [row(1, 10), row(2, 10)])


def surge(price):
    return compact([row(1, 1)], [row(1, price)], [row(1, price, False)])


class Challenges(unittest.TestCase):
    def test_full_shaped_synthetic_history(self):
        h = sample()
        self.assertEqual([len(v["rows"]) for v in h["visits"]], [2000]*12)
        results = calculate(h)
        agree = check(h, results)
        self.assertEqual(agree["states"], {"complete": 30})
        self.assertEqual(agree["selections_recomputed"], 36)
        self.assertEqual(agree["fields_checked"], 460)
        for arm in results.values():
            for costs in arm.values():
                self.assertEqual(costs["reserve"]["gross"], costs["matched"]["gross"])
                self.assertEqual(costs["carry"]["buys"], costs["reserve"]["buys"])
                self.assertEqual(costs["reset"]["sales"], costs["matched"]["sales"])
                self.assertEqual(costs["carry"]["sales"]+costs["reset"]["repeats"],
                                 costs["reset"]["sales"])

    def test_selection_order_and_thresholds(self):
        tie = dict(volume="10000000", cap="100000000", h="5", d="0.25", w="60")
        rows = [row(i, **tie) for i in (10, 2, 100, 101)]
        rows += [row(1, h="0"), row(3, d="0.249999"), row(4, d="15.1"),
                 row(5, w="60.1"), row(6, h="5.00001"), row(7, w="0"),
                 row(8, cap="99999999"), row(9, volume="9999999")]
        view = screen(compact(rows)["visits"][0])
        self.assertEqual(view[1], dict(liquid=["2","10","100"], core=["2","10","100"],
                                       broad=["2","10","100","101"]))
        complete = compact(rows)["visits"][0]
        complete["screen"] = {"picks": {**view[1], "broad": ["10", "2", "100", "101"]}}
        with self.assertRaises(Mismatch):
            screen(complete)

    def test_flat_five_closed_form(self):
        for bp in (20, 50):
            c = case(stable(), bp)
            f = Q(bp, 10000)
            k = (1-f)/(1+f)
            self.assertEqual(c["carry"], c["hold"])
            self.assertEqual(c["carry"]["end"], usd(3100*k))
            self.assertEqual(c["reset"]["end"], usd(3100*k**11))
            self.assertEqual(c["reserve"]["end"], usd(600+2500*k))
            self.assertEqual(c["matched"]["end"], usd(600+2500*k-50000*f/(1+f)))
            for label in ("reset", "matched"):
                self.assertEqual(c[label]["sales"], 55)
                self.assertEqual(c[label]["repeats"], 50)
            for label in ("carry", "hold", "reserve"):
                self.assertEqual(c[label]["sales"], 5)
                self.assertEqual(c[label]["repeats"], 0)
            for value in c.values():
                self.assertEqual(value["gross"], "0.000000")
                self.assertLess(Q(value["end"]), 3100)

    def test_every_name_replaced(self):
        h = compact(*[[row(i, 100+i*t, (i<=5) == (t%2 == 0)) for i in range(1, 11)]
                      for t in range(12)])
        for c in calculate(h)["liquid"].values():
            self.assertEqual(c["carry"], c["reset"])
            self.assertEqual(c["reserve"], c["matched"])
            self.assertEqual(c["reset"]["repeats"], 0)

    def test_partial_slots_and_drift_closed_form(self):
        h = compact([row(1, 1), row(2, 1)],
                    [row(1, 3), row(2, "0.5", False), row(3, 4), row(4, 1)],
                    [row(1, "0.5", False), row(2, 1, False), row(3, "4.4", False),
                     row(4, 1, False)])
        for bp in (20, 50):
            k = Q(10000-bp, 10000+bp)
            carry = case(h, bp)["carry"]
            vacant = (1860+310*k)/4
            self.assertEqual(carry["by_id"]["1"], usd(310*k-620))
            self.assertEqual(carry["by_id"]["3"], usd(vacant*(Q(11, 10)*k-1)))
            self.assertEqual(carry["end"], usd(2*vacant+310*k+vacant*k*Q(21, 10)))
            self.assertEqual(carry["sales"], 4)

    def test_fee_saving_can_lose_to_reset(self):
        for c in calculate(reversal())["liquid"].values():
            self.assertLess(Q(c["carry"]["charges"]), Q(c["reset"]["charges"]))
            self.assertLess(Q(c["carry"]["end"]), Q(c["reset"]["end"]))
            self.assertLess(Q(c["carry"]["end"]), 3100)
            self.assertGreater(Q(c["reset"]["end"]), 3100)
            self.assertEqual(c["reserve"]["gross"], c["matched"]["gross"])
            self.assertGreater(Q(c["reserve"]["end"]), Q(c["matched"]["end"]))

    def test_initial_idle_and_late_entry(self):
        h = compact([], [row(1)], [row(1, 300, False)])
        c = case(h)
        self.assertEqual(c["hold"]["end"], "3100.000000")
        self.assertEqual(c["hold"]["sales"], 0)
        self.assertEqual(c["carry"]["end"], usd(2480 + 1860*Q(199, 201)))
        self.assertEqual(c["carry"], c["reset"])

    def test_liquidate_without_last_entry(self):
        h = compact(*([[row(1)]]*11 + [[row(1, 200, False), row(2)]]))
        c = case(h)
        for result in c.values():
            self.assertEqual(set(result["by_id"]), {"1"})
        self.assertEqual(c["carry"]["end"], usd(2480+1240*Q(199, 201)))
        self.assertEqual(c["carry"]["buys"], 1)
        self.assertEqual(c["reset"]["buys"], 11)

    def test_idle_gap_blocks_all(self):
        for step in (0, 6, 11):
            for missing in (True, False):
                h = compact([])
                if missing:
                    h["visits"][step] = None
                else:
                    h["visits"][step]["status"] = "unknown"
                for result in case(h).values():
                    self.assertEqual(result, dict(state="unknown", slot=h["slots"][step],
                                                  end=None, net=None))

    def test_exit_identity_failures(self):
        for rows in ([], [row(2)], [row(1, 0)], [row(1, -1)], [row(1, active=False)],
                     [row(1, rank=None)], [row(1, id=None)], [row(1, symbol=None)],
                     [row(1, slug=None)], [row(1), row(1)], [row(1), row(2, rank=1)],
                     [row(1), row(2, symbol="TEST1")], [dict(row(1), price=None)]):
            with self.subTest(rows=rows):
                for state in case(compact([row(1)], rows)).values():
                    self.assertEqual(state, dict(state="missing", slot="0240", end=None, net=None))
        for changed in (row(1, symbol="ALT"), row(1, slug="alternate")):
            for state in case(compact([row(1)], [changed])).values():
                self.assertEqual(state, dict(state="changed", slot="0240", end=None, net=None))

    def test_entry_only_fields_may_be_lost_on_exit(self):
        h = compact([row(1)], [row(1, cap=None, volume=None, h=None, d=None, w=None)], [])
        c = case(h)
        self.assertEqual(c["carry"], c["reset"])
        self.assertEqual(c["carry"]["end"], usd(2480+620*Q(199,201)))
        self.assertEqual(c["hold"]["state"], "missing")
        self.assertEqual(c["hold"]["slot"], "0440")

    def test_reserve_exactly_exhausted_or_fractionally_short(self):
        c = case(surge("120.6"))
        self.assertEqual(c["matched"]["state"], "complete")
        self.assertEqual(Q(c["reserve"]["end"])-Q(c["matched"]["end"]), 600)
        c = case(surge("120.600000001"))
        self.assertEqual(c["matched"], dict(state="shortfall", slot="0240", end=None, net=None))
        self.assertTrue(all(v["state"] == "complete" for k,v in c.items() if k != "matched"))
        self.assertEqual(case(surge("120.600000001"), 20)["matched"]["state"], "complete")

    def test_failure_precedence(self):
        initial = [row(1,1), row(2,1), row(3,1)]
        changed = [row(1,999), row(2,slug="other")]
        self.assertEqual(case(compact(initial, changed))["matched"]["state"], "missing")
        self.assertEqual(case(compact(initial, changed+[row(3)]))["matched"]["state"], "changed")
        problem = compact(initial, changed, None)
        self.assertEqual(case(problem)["matched"]["slot"], "0240")
        problem["visits"][1]["status"] = "unknown"
        self.assertEqual(case(problem)["matched"]["state"], "unknown")

    def test_ties_and_zero_ids(self):
        for amount in (1, 3, 5, 7, -1, -3, -5, -7):
            x = Q(amount, 2000000)
            self.assertEqual(dollars(x), usd(x))
        c = case(compact([row(1,199)], [row(1,201,False)]))
        self.assertEqual(c["carry"]["by_id"], {"1": "0.000000"})

    def test_disagreement_fails_closed(self):
        h = compact([row(1)])
        results = calculate(h)
        for key, altered in (("buys", True), ("sales", 2), ("repeats", 1),
                             ("by_id", {}), ("net", "-0.000000"), ("extra", 0)):
            fake = deepcopy(results)
            fake["liquid"]["50"]["carry"][key] = altered
            with self.assertRaises(Mismatch):
                check(h, fake)
        gap = compact([], None)
        fake = calculate(gap)
        fake["core"]["20"]["matched"]["end"] = "3100.000000"
        with self.assertRaises(Mismatch):
            check(gap, fake)
        h["slots"][8] = "1641"
        with self.assertRaises(Mismatch):
            calculate(h)

    def test_seeded_direct_products(self):
        """Two closed-form endpoint formulas independent of the rolling books."""
        rng = random.Random(286)
        for trial in range(24):
            prices = [{i:rng.randint(1, 500) for i in range(1, 8)} for _ in range(12)]
            enabled = [[i for i in range(1, 8) if rng.randrange(3)] for _ in range(12)]
            h = compact(*[[row(i, p, i in enabled[t]) for i, p in present.items()]
                          for t, present in enumerate(prices)])
            results = calculate(h)["liquid"]
            for bp in (20, 50):
                observed = results[str(bp)]
                k = Q(10000-bp, 10000+bp)
                reset = Q(3100)
                for t in range(11):
                    ids = enabled[t][:5]
                    ratios = sum(Q(prices[t+1][i],prices[t][i]) for i in ids)
                    reset *= (5-len(ids)+k*ratios)/5
                initial = enabled[0][:5]
                hold = 620*(5-len(initial)+k*sum(Q(prices[-1][i], prices[0][i]) for i in initial))
                self.assertEqual(observed["reset"]["end"], usd(reset))
                self.assertEqual(observed["hold"]["end"], usd(hold))


def evidence(count):
    def digest(name):
        return hashlib.sha256((HERE / name).read_bytes()).hexdigest()
    def select(cases):
        return {p:{k:c[k] for k in ("state","end","net","gross","charges","sales","repeats")
                   if k in c} for p,c in cases.items()}
    return {
        "study": "PIP-286 independent arithmetic only",
        "attribution": "Data provided by [CoinLore](https://www.coinlore.com/)",
        "data": "Invented prices and membership only. No catalog observations read.",
        "test_methods_passed": count,
        "seeded_accounts_checked_by_closed_form": 24*2*2,
        "sources_sha256": {n:digest(n) for n in ("fixtures.py","rebuild.py","challenge.py")},
        "flat_five_50bp": select(case(stable())),
        "reversal_50bp": select(case(reversal())),
        "fractional_shortfall_50bp": case(surge("120.600000001"))["matched"]
    }


def main():
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not __debug__ or sys.argv[1:] not in (["record"], ["check"])):
        raise SystemExit("Use Python 3.12 -B -I -S challenge.py record or check")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Challenges)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit("Synthetic challenge failed")
    receipt = HERE/"Synthetic.json"
    blob = (json.dumps(evidence(result.testsRun), indent=2, sort_keys=True)+"\n").encode()
    if sys.argv[1] == "record":
        with receipt.open("xb") as f:
            f.write(blob)
    if receipt.read_bytes() != blob:
        raise SystemExit("Independent evidence changed")
    print("Synthetic only", hashlib.sha256(blob).hexdigest())


if __name__ == "__main__":
    main()
