"""Offline independent controls. Run with Python 3.12 -I -B -S."""
from collections import Counter
from contextlib import redirect_stdout
from copy import deepcopy
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import combinations_with_replacement, permutations
import json
import math
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fixtures as fx
from fixtures import OP, LOT, ROLES, T, arrange, row
import oracle
import verify

RANDOM_RUNS = 256


def result(*rows, group="approved", delay="quarter"):
    return OP.count(ROLES, arrange(*rows), group, T, *oracle.WINDOWS[delay])


def random_pool(seed):
    rng = Random(seed)
    out = []
    changes = [{}, {"clean": False}, {"rate": None}, {"scale": None}, {"amount": 0.4},
               {"raw": 999}, {"raw": 1001}, {"full": False, "status": "exit HTTP 429"},
               {"edits": {"quote_pool": "mismatch"}}, {"back": 1}, {"scale": 5},
               {"rate": .994}, {"principal": 820000}, {"sale_age": 14},
               {"cycle": 1}, {"full": False, "status": "unexplained"}]
    delays = [0, 899.999999, 900, 900.000001, 905, 910, 1200, 1800, 1800.000001, 2400,
              2699.999999, 2700, 2750, 2750, 3300, 3300.000001]
    for p in range(6):
        offset = rng.choice([0, .25, 3, 100, 3500, 3599.75, 3600])
        entries = [0] + rng.choices(delays, k=rng.randint(0, 10))
        for j, delta in enumerate(entries):
            votes = rng.choice([5, 7, 10, 12])
            change = rng.choice(changes) if rng.random() < .72 else {}
            out.append(row(offset + delta, pool=str(p), votes=votes,
                           approved=votes >= 10 and rng.random() < .7, **change))
    # Preserve lookback duplicate filtering before the count. In this synthetic reader
    # the clean flag is supplied directly rather than estimated from event histories.
    return LOT.prepare(ROLES, out, Counter(), T, T + 7200)[0]


class Decisions(unittest.TestCase):
    def audit(self, data):
        before = deepcopy(data)
        actual = fx.all_groups(data)
        self.assertEqual(actual, fx.all_groups(data, method=fx.reference))
        self.assertEqual(before, data)
        verify.groups(actual)
        verify.reconcile(actual, fx.original(data), 0)
        return actual

    def test_fractional_decision_edges(self):
        for label, (lo, hi) in oracle.WINDOWS.items():
            for endpoint in (lo, hi):
                for direction in (-math.inf, None, math.inf):
                    t = T + endpoint + .25
                    candidate = t if direction is None else math.nextafter(t, direction)
                    gap = D(str(candidate)) - T
                    valid = lo <= gap - D(".25") <= hi
                    groups = self.audit(arrange(row(.25, approved=True), row(gap)))
                    self.assertEqual(groups["approved"][label]["first"], {"exact" if valid else "absent": 1})

    def test_sale_clock_independent(self):
        for label, (lo, hi) in oracle.WINDOWS.items():
            for when, age, verdict in [(lo, .000001, "sale_time"), (lo, 0, "exact"),
                                       (lo + .001, .001, "exact"), (hi, 0, "exact")]:
                group = self.audit(arrange(row(approved=True), row(when, sale_age=age)))["approved"][label]
                self.assertEqual(group["first"], {verdict: 1})
                self.assertEqual(group["original"], {"same_bound_covers": 1})
            self.assertEqual(result(row(approved=True), row(hi + 1, sale_age=1), delay=label)["first"], {"absent": 1})

    def test_original_anchor_precedence(self):
        a = row(approved=True, cycle=1, full=False)
        t = row(approved=True, cycle=2)
        g = self.audit(arrange(a, t, row(1100)))["approved"]
        self.assertEqual(g["quarter"]["first"], {"anchor_tie": 1})
        self.assertEqual(g["quarter"]["original"], {"anchor_quote": 1})
        self.assertEqual(g["late"]["original"], {"anchor_quote": 1})
        self.assertEqual(g["late"]["first"], {"absent": 1})
        # With default cycle the unclean row follows t, so the clean t is selected.
        self.assertEqual(result(row(approved=True, clean=False), t, row(1000))["first"], {"anchor_tie": 1})
        self.assertEqual(result(row(approved=True, clean=False, cycle=1), t, row(1000))["first"], {"anchor_history": 1})

    def test_conflicting_followup_and_cycle(self):
        origin = row(approved=True, cycle=10)
        for a, b in [(11, 12), (12, 11)]:
            g = self.audit(arrange(origin, row(920, cycle=a, raw=1), row(920, cycle=b),
                                   row(1000, cycle=14)))["approved"]["quarter"]
            self.assertEqual(g["visits"], {"later_tie": 2, "exact": 1})
            self.assertEqual(g["availability"], {"later_only": 1})
            self.assertEqual(g["rescued"], 0)
        self.assertEqual(result(origin, row(920, cycle=9, clean=False, full=False))["first"], {"cycle": 1})
        self.assertEqual(result(origin, row(920, cycle=11, clean=False, full=False))["first"], {"later_history": 1})

    def test_lookback_duplicate_and_wrong_pool(self):
        # A second occurrence in the lookback invalidates the first candidate.
        rows = [row(-1, cycle=1), row(cycle=1, approved=True), row(950, cycle=2)]
        prepared, audit = LOT.prepare(ROLES, rows, Counter(), T, T + 7200)
        self.assertEqual(audit, Counter(duplicate=2))
        self.assertEqual(self.audit(prepared)["approved"]["quarter"]["n"], 0)
        x, y = row(approved=True), row(1100, pool="b")
        self.assertRaises(ValueError, OP.grade, [x, y], x, y, 900, 1800)
        self.assertEqual(result(x, y)["first"], {"absent": 1})

    def test_first_group_membership_never_looks_ahead(self):
        props = [row(votes=6, rate=None), row(50, votes=NAMES_WITHOUT_VETO),
                 row(80, votes=7), row(100, approved=True), row(980), row(1050, raw=1001)]
        groups = self.audit(arrange(*props))
        self.assertEqual(groups["quoted"]["quarter"]["first"], {"anchor_quote": 1})
        self.assertEqual(groups["risk"]["quarter"]["first"], {"exact": 1})
        self.assertEqual(groups["approved"]["quarter"]["first"], {"larger": 1})
        self.assertEqual(result(row(3599.999999, approved=True), row(4500))["n"], 1)
        self.assertEqual(result(row(3600, approved=True), row(4500))["n"], 0)
        starts = [row(approved=True, scale=None), row(10, approved=True), row(950)]
        self.assertEqual(result(*starts)["first"], {"anchor_scale": 1})
        self.assertEqual(result(row(votes=NAMES_WITHOUT_VETO), group="risk")["n"], 0)

    def test_wrong_size_and_non_affordability(self):
        a = row(approved=True)
        for changes, want in [({"raw": 1}, "smaller"), ({"raw": 1001}, "larger"),
                              ({"raw": 10000, "scale": 7}, "later_scale"), ({"scale": None}, "later_scale"),
                              ({"amount": .41}, "later_quote"), ({"rate": None}, "later_quote"),
                              ({"principal": 420000}, "exact"), ({"back": 1}, "exact")]:
            g = self.audit(arrange(a, row(990, **changes), row(1100)))["approved"]["quarter"]
            self.assertEqual(g["first"], {want: 1})
            self.assertEqual(g["rescued"], 0)
            self.assertEqual(g["missing"], {})
        outside = result(row(approved=True, principal=820000), row(1000, back=1))
        self.assertEqual(outside["original"], {"same_outside": 1})
        self.assertEqual(outside["first"], {"exact": 1})
        for denom in ("direct", "wrapped", "unrecognized"):
            r = result(row(approved=True, denomination=denom), row(1050, denomination=denom))
            self.assertEqual(r["first"], {"anchor_quote" if denom == "unrecognized" else "exact": 1})

    def test_verified_full_failure_and_weak_labels(self):
        a = row(approved=True)
        for changes in [{"edits": {"quote_pool": "wrong"}}, {"edits": {"quote_mint_in_scope": "wrong"}},
                        {"buy_age": 61, "sale_age": 60}, {"buy_age": 13}, {"raw": True},
                        {"rate": 1.006}, {"edits": {"impact_pct": 1.01}}, {"scale": -1}]:
            g = result(a, row(1000, **changes), row(1100))
            self.assertEqual(g["missing"], {"verified_full": 1})
            self.assertEqual(g["rescued"], 1)
        causes = {
            "entry on cooldown": "quote_unavailable",
            "entry requires public market client": "quote_unavailable",
            "exit HTTP 429": "quote_unavailable",
            "entry HTTP 400": "quote_unavailable",
            "entry HTTP 200": "quote_unavailable",
            "exit quote timed out": "quote_unavailable",
            "Quote skipped after a failed safety check": "skipped_safety",
            "Quote skipped · no verified recent independent sale": "skipped_sale",
            "Quote skipped · account is unavailable or full": "skipped_account",
            "Quote deferred · required Sniper chart check failed": "skipped_chart",
            "Quote deferred · at least three independent checks cannot pass": "deferred_votes",
            "Quoted size changed": "other_quote_issue",
            "entry HTTP 429 retrying": "unknown",
            None: "unknown",
        }
        for status, state in causes.items():
            g = result(a, row(915, full=False, status=status), row(930, full=False, status="unexplained"), row(950))
            self.assertEqual(g["missing"], {state: 1})
            self.assertEqual(g["rescued"], 1)
            self.assertEqual(g["visits"], {"later_quote": 2, "exact": 1})
        # A first missed quote alone does not imply an anchor with a bound rate.
        invalid = result(row(approved=True, rate=None), row(910, full=False), row(980))
        self.assertEqual(invalid["missing"], {"unknown": 1})
        self.assertEqual(invalid["first"], {"anchor_quote": 1})
        self.assertEqual(invalid["rescued"], 0)

    def test_impossible_buy_time(self):
        a, z = row(approved=True), row(920)
        # Inject out-of-order lot after validating it. Such a lot cannot survive the original reader.
        z["lot"]["buy"] = D(T)
        self.assertEqual(OP.grade([a, z], a, z, 900, 1800), "unordered")
        self.assertEqual(result(a, z)["original"], {"unordered": 1})
        self.assertRaises(ValueError, verify.section, result(a, z))
        self.assertIsNone(row(920, sale_age=919, buy_age=920)["lot"])

    def test_identical_original_different_reasons(self):
        pairs = []
        details = set()
        for variant in range(4):
            data = fx.counterexample(0, variant)
            pair, gap = fx.packet(0, data)
            self.audit(data)
            pairs.append(fx.encode(pair))
            q = gap["groups"]["approved"]["quarter"]
            self.assertEqual(q["original"], {"later_quote": 1})
            details.add((next(iter(q["missing"])), q["rescued"]))
        self.assertEqual(len(set(pairs)), 1)
        self.assertEqual(len(details), 4)

    def test_rescue_is_not_identified_by_histograms(self):
        rows1, rows2 = fx.exchanged(False), fx.exchanged(True)
        self.assertEqual(fx.encode(fx.original(rows1)), fx.encode(fx.original(rows2)))
        left, right = self.audit(rows1), self.audit(rows2)
        for group in oracle.GROUPS:
            self.assertEqual(left[group]["quarter"].pop("rescued"), 0)
            self.assertEqual(right[group]["quarter"].pop("rescued"), 1)
        self.assertEqual(left, right)

    def test_randomized_independent_counts(self):
        for seed in range(RANDOM_RUNS):
            with self.subTest(seed=seed):
                self.audit(random_pool(seed))


NAMES_WITHOUT_VETO = set(fx.NAMES[1:])


def save(path, obj):
    payload = fx.encode(obj)
    path.write_bytes(payload)
    return sha256(payload).hexdigest()


def synthetic(directory, n, skipped=()):
    ids = []
    early, fresh = [], []
    for i in range(n):
        if i in skipped:
            ids.append("missing")
            continue
        pools = fx.counterexample(i, i % 4)
        if i in {0, 1}:
            # Increase the exploratory denominator to make even equal-length mixed cohorts observable.
            pools.update(arrange(row(7200 * i + 3, pool="b", approved=True), row(7200 * i + 950, pool="b")))
        pair, gap = fx.packet(i, pools)
        check_hash = save(directory / f"Pair-{i}.json", pair)
        verify.need(check_hash == gap["source"], "fixture digest")
        ids.append(save(directory / f"Gap-{i}.json", gap))
        (early if i < 2 else fresh).append(gap["groups"])
    return dict(pin=verify.PIN, n=n, inputs=ids, missing=list(skipped),
                early=fx.LIB.merge(early) if early else None, fresh=fx.LIB.merge(fresh) if fresh else None)


class Reports(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="synthetic_", dir=HERE)
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.pairfile = self.directory / "Pair-0.json"
        self.gapfile = self.directory / "Gap-0.json"
        self.pair, self.gap = fx.packet(0, fx.counterexample(0, 0))
        self.source = save(self.pairfile, self.pair)
        self.expected = save(self.gapfile, self.gap)

    def test_period_checks_and_cli(self):
        self.assertEqual(verify.period(self.gapfile, self.expected, self.source), self.gap)
        self.assertEqual(verify.period(self.gapfile, self.expected, self.source,
                                       parent_file=self.pairfile), self.gap)
        output = StringIO()
        with patch.object(sys, "argv", ["verify.py", str(self.gapfile), self.expected, self.source,
                                         "--pin", verify.PIN, "--parent-file", str(self.pairfile)]), redirect_stdout(output):
            verify.main()
        self.assertTrue(json.loads(output.getvalue())["parent_file"])
        wrong = "0" * 64
        for hashes in [(wrong, self.source), (self.expected, wrong), (self.expected, self.source, wrong)]:
            self.assertRaises(ValueError, verify.period, self.gapfile, *hashes)
        self.assertRaises(ValueError, verify.period, self.gapfile, self.expected, self.source,
                          parent_file=self.gapfile)
        self.assertRaises(ValueError, verify.period, self.directory / "Gap-10.json", self.expected, self.source)

    def test_parent_reconciliation(self):
        for change in ["period", "n", "record", "anchor", "profile", "boolean", "usable", "history"]:
            pair = deepcopy(self.pair)
            g = pair["outcome"]["groups"]["approved"]
            if change == "period":
                pair["start"] += 1
            elif change == "n":
                g["checks"]["quarter"]["attempts"] += 1
            elif change == "record":
                pair["outcome"]["scan"]["rows"] = 2
            elif change == "anchor":
                g["anchors"] = 0
            elif change == "profile":
                g["checks"]["quarter"]["counts"] = {"absent": 1}
            elif change == "usable":
                pair["outcome"]["scan"]["grades"]["usable"] = 1
            elif change == "history":
                g["history"] = 0
            else:
                g["checks"]["quarter"]["counts"] = {"later_quote": True}
            source = save(self.pairfile, pair)
            h = save(self.gapfile, dict(self.gap, source=source))
            self.assertRaises(ValueError, verify.period, self.gapfile, h, source, parent_file=self.pairfile)

    def test_bad_shapes_and_numbers(self):
        bad = [
            dict(self.gap, index=False), dict(self.gap, index=1), dict(self.gap, pin=self.source),
            dict(self.gap, groups={}), dict(self.gap, extra=0),
        ]
        for patch_value in [dict(availability={"later_only": 1, "none": 0}), dict(n=True), dict(n=1.0),
                            dict(extra=1), dict(missing={"invented": 1}), dict(rescued=False),
                            dict(rescued=-1), dict(visits={"later_quote": 1, "exact": 1, "absent": 1})]:
            data = deepcopy(self.gap)
            data["groups"]["approved"]["quarter"].update(patch_value)
            bad.append(data)
        for doc in bad:
            self.assertRaises(ValueError, verify.period, self.gapfile, save(self.gapfile, doc), self.source)
        for extra in [b'"index":0,', b'"index":NaN,', b'"index":1e40,']:
            raw = b"{" + extra + fx.encode(self.gap)[1:]
            self.gapfile.write_bytes(raw)
            self.assertRaises(ValueError, verify.period, self.gapfile, sha256(raw).hexdigest(), self.source)

    def test_independent_constraints(self):
        normal = self.gap["groups"]["approved"]["quarter"]
        # All examples satisfy the operator's own arithmetic checks. They fail stronger joint conditions.
        impossible = [
            dict(normal, first={"smaller": 1}, visits={"smaller": 1, "exact": 1}),
            dict(normal, first={"anchor_scale": 1}, visits={"anchor_scale": 1, "exact": 1}),
            dict(normal, visits={"later_quote": 1, "exact": 1, "later_tie": 1}),
            dict(normal, visits={"later_quote": 1, "exact": 1, "anchor_scale": 1}),
            dict(normal, rescued=0, availability={"none": 1}),
            dict(normal, n=2, original={"later_quote": 1, "anchor_history": 1},
                 first={"later_quote": 1, "anchor_history": 1}, visits={"later_quote": 1, "anchor_history": 1, "exact": 1},
                 rescued=0, availability={"later_only": 1, "none": 1}),
        ]
        for bad in impossible:
            OP.validate(bad)
            self.assertRaises(ValueError, verify.section, bad)
        # A mixed combination that really is possible, with one of two later-only cases rescued.
        valid = dict(normal, n=2, original={"later_quote": 1, "larger": 1},
                     first={"later_quote": 1, "larger": 1}, visits={"later_quote": 1, "larger": 1, "exact": 2},
                     rescued=1, availability={"later_only": 2})
        verify.section(valid)

    def test_joint_counts_against_exhaustive_allocation(self):
        # In this small universe, exactly the non-anchor failures may have a later observation.
        # Compare the flow against direct enumeration of every pairing and every rescue assignment.
        allowed = {"later_quote": {"later_quote", "anchor_scale"},
                   "larger": {"later_quote", "anchor_scale", "larger"},
                   "later_history": {"anchor_scale", "later_history"}}
        new = sorted(set.union(*allowed.values()))
        for old in combinations_with_replacement(allowed, 3):
            for first in combinations_with_replacement(new, 3):
                possible = set()
                for labels in set(permutations(first)):
                    if not all(y in allowed[x] for x, y in zip(old, labels)):
                        continue
                    for mask in range(8):
                        later = [i for i in range(3) if mask & (1 << i)]
                        if all(labels[i] != "anchor_scale" for i in later):
                            possible.add((len(later), sum(old[i] == "later_quote" for i in later)))
                for later in range(4):
                    for rescue in range(later + 1):
                        try:
                            verify.compatible(Counter(old), Counter(first), later, rescue)
                            ok = True
                        except ValueError:
                            ok = False
                        self.assertEqual(ok, (later, rescue) in possible, (old, first, later, rescue))

    def test_totals_header_and_split(self):
        for n, missing in [(5, [2, 4]), (10, [2, 4, 6, 8])]:
            obj = synthetic(self.directory, n, missing)
            path = self.directory / f"Total-{n}.json"
            h = save(path, obj)
            self.assertEqual(verify.total(path, h, parent_dir=self.directory, inputs=obj["inputs"]), obj)
            self.assertRaises(ValueError, verify.total, path, h, inputs=obj["inputs"][::-1])
            self.assertRaises(ValueError, verify.total, path, h, "0" * 64)
            output = StringIO()
            with patch.object(sys, "argv", ["verify.py", str(path), h, "--parent-dir", str(self.directory),
                                             "--pin", verify.PIN, "--inputs", *obj["inputs"]]), redirect_stdout(output):
                verify.main()
            self.assertEqual(json.loads(output.getvalue())["missing"], missing)
            for inconsistent in [dict(obj, n=n + 1), dict(obj, missing=[]), dict(obj, pin="0" * 64),
                                 dict(obj, early=obj["fresh"], fresh=obj["early"]),
                                 dict(obj, fresh=None), dict(obj, extra=1),
                                 dict(obj, inputs=["0" * 64] + obj["inputs"][1:])]:
                self.assertRaises(ValueError, verify.total, path, save(path, inconsistent))

    def test_absent_and_omitted_intervals(self):
        for missing in [[0, 1], [2, 3, 4], list(range(5))]:
            with TemporaryDirectory(prefix="synthetic_", dir=HERE) as temp:
                directory = Path(temp)
                path = directory / "Total-5.json"
                obj = synthetic(directory, 5, missing)
                h = save(path, obj)
                self.assertEqual(verify.total(path, h, parent_dir=directory), obj)
                save(directory / f"Gap-{missing[0]}.json", self.gap)
                self.assertRaises(ValueError, verify.total, path, h)


if __name__ == "__main__":
    unittest.main(verbosity=2)
