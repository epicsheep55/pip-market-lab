"""PIP-387. Synthetic tests only. Does not look for a projection or any outcomes."""
import copy
from decimal import Decimal
import itertools
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest


HERE = Path(__file__).resolve().parent
reader = run_path(str(HERE / "second.py"))
decode = reader["decode"]
calculate = reader["calculate"]
schedule = reader["_schedule"]
START = reader["START"]


def event(seconds, asset="A", size=500000, *, pool=None, prelim=False, approved=False,
          back=None, fee=30000, age=30, **extra):
    at = Decimal(START) + Decimal(str(seconds))
    threshold = size - size // 20 + 2 * fee
    row = dict(
        asset=asset, pool=pool or ("pool-" + asset), at=at, principal=size, fee=fee,
        migration_at=None if age is None else at - Decimal(str(age)),
        dex=True, confirmed=True, source=True, same_mint=True, same_pool=True, covered=True,
        migration=True, rug=prelim or approved, macro=approved, veto=not approved,
        base="SOL", quote=back is not None, route_also=False, exit_skipped=False,
        quote_reason="safety" if back is None else "verified",
        macro_reason="approved" if approved else "cost", inferred="cost", impact_kind="none",
        band="unknown", side="unknown", amount=None if back is None else size, back=back,
        threshold=threshold, ceiling=None if back is None else (back - size + size // 20) // 2)
    row.update(extra)
    return row


def bundle(*events, pad=True):
    """Build anonymous, locally numbered fixtures. Pad with unique veto keys as needed."""
    out = list(copy.deepcopy(events))
    if pad:
        for s in range(0, 900, 120):
            if not any(r["at"] == START + s for r in out):
                out.append(event(s, "gap" + str(s)))
    names = {}
    out.sort(key=lambda r: r["at"])
    for i, row in enumerate(out):
        for k in ("asset", "pool"):
            row[k] = names.setdefault(row[k], len(names) + 1)
        row.update(i=i, cycle=i + 1)
    return out


def encode(rows):
    # Fixtures serialised in this test have integer times.
    return json.dumps(rows, default=int, allow_nan=False).encode()


class Projection(unittest.TestCase):
    def test_plan_and_reader(self):
        old = reader["_reader"]()
        self.assertEqual((old["START"], old["END"]), (1798589400, 1798590300))
        self.assertEqual(old["PLAN"], reader["COVERAGE"])
        for field in ("READER", "PLAN", "COVERAGE"):
            bad = reader["_reader"].__globals__
            digest = bad[field]
            try:
                bad[field] = "0" * 64
                with self.assertRaisesRegex(ValueError, "changed fixed input"):
                    calculate(bundle())
            finally:
                bad[field] = digest

    def test_no_observation_no_estimate(self):
        for value in (None, [], {}, "[]", [None]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                calculate(value)

    def test_duplicate_member_nonfinite(self):
        for sample in (b'[{"a":1,"a":2}]', b'[NaN]', b'[Infinity]', b'[-Infinity]', b'{} {}',
                       b'\xff', '[]', b''):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                decode(sample)

    def test_coverage_inclusive_boundaries(self):
        covered = bundle(*(event(t, str(t)) for t in range(90, 811, 120)), pad=False)
        self.assertEqual(calculate(covered)["original"]["coverage"],
                         dict(ok=True, start_gap_s=90, end_gap_s=90, max_gap_s=120))
        for i, delta in ((0, ".000001"), (-1, "-.000001"), (1, ".000001"),
                         (0, "-90.000001"), (-1, "90")):
            rows = copy.deepcopy(covered)
            rows[i]["at"] += Decimal(delta)
            with self.subTest(row=i), self.assertRaises(ValueError):
                calculate(rows)

    def test_include_first_exclude_end(self):
        good = bundle(event(0), event("899.999999", "B"))
        self.assertEqual(calculate(good)["original"]["coverage"]["start_gap_s"], 0)
        for t in ("-0.000001", 900):
            with self.assertRaises(ValueError):
                calculate(bundle(event(t)))

    def test_hidden_rows_still_validated(self):
        initial = bundle(event(0), event(1, back=482295))
        for k, v in (("i", 2), ("cycle", 1), ("asset", 4), ("pool", 1), ("at", START - 1),
                     ("confirmed", 1), ("quote_reason", "unknown"), ("amount", True),
                     ("macro_reason", "approved"), ("veto", False), ("ceiling", 0), ("threshold", 0),
                     ("base", "other"), ("quote", False), ("extra", "unexpected")):
            rows = copy.deepcopy(initial)
            rows[1][k] = v
            with self.subTest(k=k), self.assertRaises(ValueError):
                calculate(rows)
        del initial[1]["same_pool"]
        with self.assertRaises(ValueError):
            calculate(initial)

    def test_ordinal_order_and_cycle(self):
        for k, v in (("i", True), ("asset", 2), ("cycle", 0), ("at", False),
                     ("at", float("inf")), ("at", Decimal("1e-1000"))):
            rows = bundle()
            rows[0][k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                calculate(rows)
        rows = bundle(event(0), event(5, "B"))
        rows[1]["pool"] = rows[0]["pool"]
        with self.assertRaises(ValueError):
            calculate(rows)

    def test_market_freshness_and_proof(self):
        for age in (None, -1, "90.000001", 90, 0):
            original = calculate(bundle(event(0, approved=True, age=age)))["original"]
            self.assertEqual(original["first"], 0 if age in (0, 90) else None)
        for label in ("dex", "confirmed", "source", "same_mint", "same_pool", "covered", "migration"):
            original = calculate(bundle(event(0, approved=True, **{label: False})))["original"]
            self.assertIsNone(original["first"])
            self.assertEqual(original["totals"]["both_risk"], 1)

    def test_chronology_before_price_or_size(self):
        rows = bundle(event(0, size=750000, approved=True), event(0, "B", approved=True, back=555000))
        original = calculate(rows)["original"]
        self.assertEqual(original["qualified"], [0, 1])
        self.assertEqual(original["first"], 0)
        self.assertFalse(original["first_50"] or original["first_usable"])
        self.assertEqual(original["exact50"]["approved_usable"], 1)

    def test_quote_is_not_approval(self):
        result = calculate(bundle(event(0, prelim=True, back=482295)))
        first = result["original"]
        self.assertIsNone(first["first"])
        self.assertFalse(first["first_50"] or first["first_usable"])
        self.assertEqual(first["guard50"]["usable"], 1)
        self.assertEqual(first["guard50"]["changed"], 1)
        self.assertEqual(first["comparisons"][0]["charged"], 535000)

    def test_no_reordering_or_credit(self):
        rows = bundle(event(0), event(15, approved=True, back=560000))
        source = copy.deepcopy(rows)
        result = calculate(rows)
        self.assertEqual(set(result), {"original", "delay"})
        self.assertEqual(result, calculate(decode(encode(rows))))
        self.assertEqual(rows, source)
        self.assertEqual(result["original"]["first"], 1)
        self.assertTrue(result["original"]["first_50"] and result["original"]["first_usable"])
        self.assertEqual(result["delay"]["hidden_first_approved_market"], [1])
        for summary in result.values():
            self.assertEqual(summary["verified_trades"], 0)
            self.assertIs(summary["live_authority"], False)
        self.assertFalse(result["delay"]["established_safe"])
        json.dumps(result, allow_nan=False)


class Delay(unittest.TestCase):
    def test_exactly_120_is_retained(self):
        rows = bundle(event(0), event(119), event(120), event(121))
        raw = encode(rows).replace(b"1798589519,", b"1798589519.999999999999,")
        delay = calculate(decode(raw))["delay"]
        self.assertEqual(delay["hidden_indices"], [1, 3])
        self.assertEqual(delay["changes"][0]["elapsed_s"], "119.999999999999")
        self.assertEqual(delay["changes"][1]["retained_veto"], 2)

    def test_size_and_pool_independent(self):
        case = bundle(event(0), event(1, size=750000), event(2, pool="other"), event(3),
                      event(3, size=750000), event(3, pool="other"))
        delay = calculate(case)["delay"]
        self.assertEqual(delay["hidden_indices"], [3, 4, 5])
        self.assertEqual([x["retained_veto"] for x in delay["changes"]], [0, 1, 2])
        self.assertEqual(delay["by_amount"]["750000"]["hidden"]["rows"], 1)
        self.assertEqual(delay["by_market"]["1:2"]["hidden"]["rows"], 2)
        self.assertEqual(delay["totals"]["hidden"]["markets"], 2)
        self.assertEqual(delay["totals"]["hidden"]["market_sizes"], 3)

    def test_nonveto_cannot_open_a_timer(self):
        result = calculate(bundle(event(0, approved=True), event(1, approved=True), event(2),
                                  event(119, approved=True), event(122, approved=True), event(123)))
        # A new padding key at 120 separates the last two visits from the hidden one.
        self.assertEqual(result["delay"]["hidden_indices"], [3])
        self.assertEqual(result["delay"]["losses"]["approved"], [3])
        self.assertEqual(result["delay"]["hidden_first_approved_market"], [])

    def test_no_delay_saving_and_no_safety_claim(self):
        no_saving = calculate(bundle())["delay"]
        self.assertEqual(no_saving["reject_reasons"], ["no_reviews_hidden"])
        self.assertTrue(no_saving["reject"])
        quiet = calculate(bundle(event(0), event(30)))["delay"]
        self.assertFalse(quiet["reject"] or quiet["established_safe"])
        self.assertEqual(quiet["information_changed"], [])
        self.assertEqual(quiet["quality_changed"], [])

    def test_first_preliminary_vs_improvements(self):
        result = calculate(bundle(event(0), event(10, prelim=True), event(11), event(12, prelim=True),
                                  event(13, prelim=True), event(14, prelim=True, size=750000)))
        delay = result["delay"]
        self.assertEqual(delay["losses"]["first_preliminary"], [1])
        self.assertEqual(delay["gained_preliminary"], [1, 3, 4])
        self.assertEqual(delay["gained_since_previous"], [1, 3])
        self.assertEqual(delay["reject_reasons"], ["first_preliminary"])
        self.assertEqual(result["original"]["first_indices"]["preliminary"], [1, 5])

    def test_novel_price_requires_market_size_back(self):
        result = calculate(bundle(event(0, back=481000), event(1, back=481000),
                                  event(2, size=750000, back=481000), event(3, back=480999),
                                  event(4, back=480999), event(5, "B", back=481000)))
        self.assertEqual(result["original"]["new_price"], [0, 2, 3, 5])
        delay = result["delay"]
        self.assertEqual(delay["losses"]["new_price"], [3])
        self.assertEqual(delay["losses"]["usable"], [1, 3, 4])
        self.assertEqual(delay["first_hidden"]["usable"], [])
        self.assertEqual(delay["quality_changed"], [])
        self.assertEqual(delay["information_changed"], [3, 4])
        self.assertEqual(delay["previous_information_changed"], [3])
        self.assertEqual(delay["previous_quality_changed"], [])
        self.assertEqual(delay["totals"]["hidden"]["usable50"], 3)

    def test_repeated_usable_is_still_a_loss(self):
        delay = calculate(bundle(event(0, back=481000), event(1, back=481000)))["delay"]
        self.assertEqual(delay["reject_reasons"], ["usable"])
        self.assertEqual(delay["losses"]["new_price"], [])

    def test_hidden_approval_never_replaces_original(self):
        result = calculate(bundle(event(0), event(5, approved=True), event(6, "B", approved=True)))
        self.assertEqual(result["original"]["first"], 1)
        self.assertEqual(result["delay"]["losses"]["approved"], [1])
        self.assertEqual(result["delay"]["totals"]["retained"]["approved"], 1)
        self.assertEqual(result["delay"]["first_hidden"]["approved"], [1])

    def test_information_and_quality_separate(self):
        delay = calculate(bundle(event(0), event(1, quote_reason="other"), event(2, age=91)))["delay"]
        self.assertEqual(delay["quality_changed"], [2])
        self.assertEqual(delay["information_changed"], [1, 2])

    def test_timer_union_and_overlap(self):
        summary = reader["_overlap"]([START, START, START + 1, START + 60, START + 890],
                                     {1: 0, 2: 0}, [0, 3, 4])
        self.assertEqual((summary["union_s"], summary["concurrent_s"], summary["clipped_sum_s"]),
                         ("190", "60", "250"))
        self.assertEqual((summary["mixed_seconds"], summary["hidden_only_seconds"],
                          summary["identical_timestamp_excess"]), (1, 1, 1))
        self.assertEqual((summary["same_second_as_retained_veto"],
                          summary["identical_time_as_retained_veto"]), (1, 1))

    def test_unusable_label_does_not_create_a_price(self):
        delay = calculate(bundle(event(0), event(1, quote_reason="verified"),
                                 event(2, back=481223)))["delay"]
        self.assertEqual(delay["first_hidden"]["usable"], [2])
        self.assertEqual(delay["losses"]["new_price"], [2])
        self.assertEqual(delay["totals"]["hidden"]["usable"], 1)

    def test_changing_diagnostics_cannot_change_the_schedule(self):
        events = [event(0), event(10), event(25), event(119), event(120)]
        expected = calculate(bundle(*events))["delay"]["hidden_indices"]
        events[0] = event(0, age=91, back=456789)
        events[1] = event(10, approved=True, back=560010)
        events[2] = event(25, prelim=True, back=485123)
        events[3] = event(119, quote_reason="bridge")
        res = calculate(bundle(*events))["delay"]
        self.assertEqual(res["hidden_indices"], expected)
        self.assertEqual(res["losses"]["approved"], [1])

    def test_schedule_matches_independent_backward_search(self):
        for cases in itertools.product(range(4), repeat=6):
            times = (0, 0, 1, 119, 120, 121)
            events = [(t, (1, 2, 500000 + 250000 * (code // 2)), bool(code % 2))
                      for t, code in zip(times, cases)]
            expected = {}
            for i, (t, key, _) in enumerate(events):
                prior = next((j for j in range(i - 1, -1, -1) if j not in expected and events[j][1] == key), None)
                if prior is not None and events[prior][2] and t - events[prior][0] < 120:
                    expected[i] = prior
            self.assertEqual(schedule(events), expected)


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.flags.dont_write_bytecode and len(sys.argv) == 1):
        raise SystemExit("Use Python 3.12 -B -I -S with no arguments")
    unittest.main(verbosity=1)
