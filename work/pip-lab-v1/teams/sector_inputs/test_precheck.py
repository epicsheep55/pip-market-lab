"""Offline synthetic tests. Never opens any market file."""

from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

from reader import (
    BASKETS, HEADER, MONTHS, InvalidInput, crosscheck, month_limits,
    usable_hours, verified_month,
)

ROOT = Path(__file__).resolve().parent
JANUARY = 1735689600
MS, US = 1000, 1_000_000
PAIR = "ADAUSDT"
MONTH = "2025-01"
PRICES = tuple(map(Decimal, ("10", "11", "9", "10")))


def bar(start=JANUARY, unit=US, **overrides):
    fields = dict(
        left=str(start * unit), o="10", h="11", l="9", c="10", base="2",
        right=str((start + 3600) * unit - 1), quote="20", trades="2",
        bought="1", paid="10", ignore="0",
    )
    if not overrides.keys() <= fields.keys():
        raise AssertionError("unknown fixture field")
    fields.update(overrides)
    return ",".join(fields.values()) + "\n"


def packed(rows, month=MONTH, name=None, extra=False):
    raw = BytesIO()
    with ZipFile(raw, "w", compression=8) as z:
        z.writestr(name or f"{PAIR}-1h-{month}.csv", rows)
        if extra:
            z.writestr("second.csv", rows)
    return raw.getvalue()


def load(rows, month=MONTH, **options):
    blob = packed(rows, month, **options)
    return verified_month(blob, sha256(blob).hexdigest(), PAIR, month)


def evaluate(rows):
    tally = Counter()
    hours = list(usable_hours(load(rows), tally))
    return hours, tally


def prepared(lines, expected, group="upper"):
    return crosscheck(StringIO(",".join(HEADER) + "\n" + lines), group, expected)


def csv_line(utc=JANUARY, pair=PAIR, values="10.0,11,9,10"):
    return f"{pair},{utc},{values}\n"


class Checks(unittest.TestCase):
    def test_calendar_and_membership(self):
        self.assertEqual((MONTHS[0], MONTHS[-1]), ("2024-01", "2026-11"))
        self.assertEqual(len(set(MONTHS)), 35)
        self.assertEqual(month_limits("2024-02"), (1706745600, 1709251200))
        self.assertEqual(month_limits(MONTHS[0])[0], 1704067200)
        self.assertEqual(month_limits(MONTHS[-1])[1], 1796083200)
        self.assertTrue(all(month_limits(a)[1] == month_limits(b)[0]
                            for a, b in zip(MONTHS, MONTHS[1:])))
        for group in BASKETS.values():
            self.assertEqual(tuple(sorted(set(group))), group)
            self.assertEqual(len(group), 7)
            self.assertTrue(all(s.endswith("USDT") and s != "ZECUSDT" for s in group))
        self.assertEqual(len(set(BASKETS["upper"] + BASKETS["next"])) * len(MONTHS), 490)

    def test_millisecond_to_microsecond_transition(self):
        old = load(bar(JANUARY - 3600, MS), "2024-12")
        new = load(bar())
        self.assertEqual(list(usable_hours(old + new, Counter())),
                         [(JANUARY - 3600, PRICES), (JANUARY, PRICES)])

    def test_wrong_unit_rejected_at_either_endpoint(self):
        for start, month, wrong in [(JANUARY - 3600, "2024-12", US), (JANUARY, MONTH, MS)]:
            with self.assertRaises(InvalidInput):
                load(bar(start, wrong), month)
            with self.assertRaises(InvalidInput):
                load(bar(start, US if wrong == MS else MS,
                         right=str((start + 3600) * wrong - 1)), month)

    def test_opening_outside_month_fails(self):
        for instant in (JANUARY - 1, 1738368000):
            with self.assertRaisesRegex(InvalidInput, "outside month"):
                load(bar(instant))

    def test_single_tick_truncation_leaves_gap(self):
        for duration in (-2, 0):
            hours, counts = evaluate(bar(right=str((JANUARY + 3600) * US + duration)))
            self.assertEqual((hours, counts["endpoint"]), ([], 1))

    def test_off_hour_and_absent_hours_never_filled(self):
        hours, counts = evaluate(bar() + bar(JANUARY + 3601) + bar(JANUARY + 4 * 3600))
        self.assertEqual([s for s, _ in hours], [JANUARY, JANUARY + 4 * 3600])
        self.assertEqual((counts["discarded_rows"], counts["off_hour"]), (1, 1))

    def test_temporal_overlap_removes_both(self):
        hours, counts = evaluate(bar() + bar(JANUARY + 3599) + bar(JANUARY + 7200))
        self.assertEqual(hours, [(JANUARY + 7200, PRICES)])
        self.assertEqual((counts["overlap"], counts["discarded_rows"], counts["off_hour"]),
                         (2, 2, 1))

    def test_nested_overlaps_include_every_row(self):
        rows = bar(right=str((JANUARY + 10800) * US - 1))
        rows += "".join(bar(JANUARY + n * 3600) for n in (1, 2, 3))
        hours, counts = evaluate(rows)
        self.assertEqual(hours, [(JANUARY + 10800, PRICES)])
        self.assertEqual((counts["overlap"], counts["endpoint"]), (3, 1))

    def test_overlap_across_year_boundary(self):
        old = load(bar(JANUARY - 3600, MS, right=str(JANUARY * MS)), "2024-12")
        counts = Counter()
        self.assertEqual(list(usable_hours(old + load(bar()), counts)), [])
        self.assertEqual(counts["overlap"], 2)

    def test_misordered_and_duplicate_opening(self):
        for second in (JANUARY, JANUARY + 3600):
            with self.assertRaisesRegex(InvalidInput, "source order"):
                load(bar(JANUARY + 3600) + bar(second))

    def test_inclusive_ohlc_endpoints(self):
        self.assertEqual(evaluate(bar(o="9", c="11"))[1]["usable_hours"], 1)
        for value in [dict(o="8.99999999999999999999"), dict(c="11.00000000000000000001"),
                      dict(l="0"), dict(h="-1")]:
            self.assertEqual(evaluate(bar(**value))[1]["prices"], 1)

    def test_total_volume_both_inclusive_limits(self):
        for q in ("17.982", "22.022"):
            self.assertEqual(evaluate(bar(quote=q))[1]["usable_hours"], 1)
        for q in ("17.981999999999999999999", "22.022000000000000000001"):
            self.assertEqual(evaluate(bar(quote=q))[1]["turnover"], 1)

    def test_taker_both_inclusive_limits(self):
        for q in ("8.991", "11.011"):
            self.assertEqual(evaluate(bar(paid=q))[1]["usable_hours"], 1)
        for q in ("8.990999999999999999999", "11.011000000000000000001"):
            self.assertEqual(evaluate(bar(paid=q))[1]["taker"], 1)

    def test_zero_and_excessive_taker(self):
        for bought, paid in [("0", "0"), ("2", "20")]:
            self.assertEqual(evaluate(bar(bought=bought, paid=paid))[1]["usable_hours"], 1)
        for bought, paid in [("0", "1"), ("1", "0"), ("-1", "1"), ("1", "-1"),
                             ("2.01", "20"), ("2", "20.01")]:
            self.assertEqual(evaluate(bar(bought=bought, paid=paid))[1]["taker"], 1)

    def test_no_trade_activity(self):
        for field in ("trades", "base", "quote"):
            hours, counts = evaluate(bar(**{field: "0"}))
            self.assertEqual((hours, counts["activity"], counts["discarded_rows"]), ([], 1, 1))

    def test_non_numeric_fields_block_read(self):
        for data in [bar(c="NaN"), bar(o="Infinity"), bar(left="1735689600.0"),
                     bar(right="1.735e15"), bar(trades="2.3"), bar(ignore=""), "0,1,2\n"]:
            with self.assertRaises(InvalidInput):
                load(data)

    def test_checksum_precedes_decoding(self):
        with self.assertRaisesRegex(InvalidInput, "checksum"):
            verified_month(b"not a zip", "0" * 64, PAIR, MONTH)

    def test_wrong_or_extra_member(self):
        for option in ({"name": "../ADAUSDT-1h-2025-01.csv"}, {"extra": True}):
            with self.assertRaises(InvalidInput):
                load(bar(), **option)

    def test_byte_limit_both_layers(self):
        payload = bytes(250_001)
        with self.assertRaisesRegex(InvalidInput, "archive byte limit"):
            verified_month(payload, sha256(payload).hexdigest(), PAIR, MONTH)
        with self.assertRaisesRegex(InvalidInput, "member byte limit"):
            load("0" * 350_001)

    def test_prepared_decimal_equivalence_and_inactive_members(self):
        seen = prepared(csv_line(), [(PAIR, JANUARY, PRICES)])
        self.assertEqual((len(seen), seen[PAIR], sum(seen.values())), (7, 1, 1))
        self.assertEqual(sum(prepared("", [], "next").values()), 0)

    def test_wrong_prepared_values_times_and_membership(self):
        for line in (csv_line(values="10,11,9,10.00000000001"), csv_line(values="10,8,9,10"),
                     csv_line(pair="ZECUSDT"), csv_line(pair="TONUSDT"), csv_line(utc=JANUARY * MS),
                     csv_line(utc=JANUARY - 1), csv_line(utc=1796083200)):
            with self.assertRaises(InvalidInput):
                prepared(line, [(PAIR, JANUARY, PRICES)])

    def test_prepared_order_and_header(self):
        with self.assertRaisesRegex(InvalidInput, "header"):
            crosscheck(StringIO("utc,symbol,open,high,low,close\n"), "upper", [])
        for pair, utc in [(PAIR, JANUARY), (PAIR, JANUARY + 3600), ("BTCUSDT", JANUARY)]:
            with self.assertRaisesRegex(InvalidInput, "prepared order"):
                prepared(csv_line(utc, pair) + csv_line(),
                         [(pair, utc, PRICES), (PAIR, JANUARY, PRICES)])

    def test_missing_or_invented_prepared_hours(self):
        with self.assertRaisesRegex(InvalidInput, "length"):
            prepared("", [(PAIR, JANUARY, PRICES)])
        with self.assertRaisesRegex(InvalidInput, "length"):
            prepared(csv_line(), [])


def main():
    if sys.version_info[:2] != (3, 12) or not sys.dont_write_bytecode:
        raise SystemExit("Run with Python 3.12 -B")
    if sys.argv[1:] not in ([], ["--seal"]):
        raise SystemExit("Only --seal is supported")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    cases = [case._testMethodName for case in suite]
    results = unittest.TextTestRunner(verbosity=1).run(suite)
    if not results.wasSuccessful() or results.testsRun != len(cases) or results.skipped:
        raise SystemExit(1)
    if sys.argv[1:]:
        files = [ROOT / "reader.py", ROOT / "test_precheck.py", ROOT / "../../sectors/Sources.md",
                 ROOT / "../extension_transfer/Protocol.md"]
        receipt = {
            "purpose": "PIP-48 synthetic input checks only. No observed market data.",
            "utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "python": sys.version.split()[0],
            "passed": results.testsRun, "cases": cases,
            "sha256": {f.name: sha256(f.read_bytes()).hexdigest() for f in files},
        }
        with (ROOT / "Precheck.json").open("x", encoding="utf-8", newline="\n") as out:
            json.dump(receipt, out, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
