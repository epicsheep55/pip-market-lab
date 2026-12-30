"""Hypothetical two-sided notional screen. Offline, integer micros and exact fractions."""
from fractions import Fraction as Q
from pathlib import Path
import json
import math
import sys


HERE = Path(__file__).resolve().parent
SCALE = 1_000_000
MINIMUM = 5 * SCALE
STARTS = (8, 32, 128, 512)
GAPS = (0, 15, 30, 50)
DOCS = "../../../../pip-leap/architecture/"


def raw_mark(ticket, bp, overhead, gap):
    # The separate overhead is held back from the entry budget for both legs.
    return Q(max(0, ticket - overhead) * (100 - gap) * 100, 10_000 + bp)


def threshold(bp, overhead, gap):
    need = math.ceil(Q(MINIMUM * (10_000 + bp), (100 - gap) * 100)) + overhead
    if not raw_mark(need - 1, bp, overhead, gap) < MINIMUM <= raw_mark(need, bp, overhead, gap):
        raise ArithmeticError("Threshold fails the one-micro boundary check")
    return need


def example(ticket, bp, overhead, gap):
    buy = raw_mark(ticket, bp, overhead, 0)
    sell = raw_mark(ticket, bp, overhead, gap)
    state = "below_entry_min" if buy < MINIMUM else "below_exit_min" if sell < MINIMUM else "passes_size_only"
    return dict(ticket_usd_micro=ticket, buy_notional_micro=math.floor(buy),
                adverse_mark_micro=math.floor(sell), state=state,
                conditional_proceeds_micro=math.floor(sell * Q(10_000 - bp, 10_000))
                if state == "passes_size_only" else None)


def scenario(bp, overhead):
    rows = []
    for drop in GAPS:
        t = threshold(bp, overhead, drop)
        feasible = [s for s in STARTS if s * SCALE >= t]
        two = [s for s in STARTS if s * SCALE >= 2 * t]
        rows.append(dict(drop_pct=drop, one_required_micro=t, two_required_micro=2 * t,
                         fits_one_usd=feasible, fits_two_usd=two,
                         at_8=example(8 * SCALE, bp, overhead, drop)))
    return dict(bp_per_side=bp, fixed_round_trip_micro=overhead, thresholds=rows,
                minimum_entry_then_15pct_drop=example(threshold(bp, overhead, 0), bp, overhead, 15))


def build():
    legacy = [dict(start_usd=s, max_all_in_ticket_micro=min(820_000, s * SCALE // 10),
                   passes_entry_size=False) for s in STARTS]
    for row in legacy:
        if row["max_all_in_ticket_micro"] >= MINIMUM:
            raise ArithmeticError("Legacy size result would need recalculation")
    return dict(units="USD-equivalent millionths except named USD, pct or bp",
                historical_descriptions=[DOCS + name for name in ("seven/Design.md", "Protocol.md", "Rules.md")],
                model="Counterfactual pre-fee gross minimum on both sides. Full budget includes entry costs and fixed reserve. No price or fill assertion.",
                gross_minimum_micro=MINIMUM, starts_usd=STARTS, legacy_cap_only=legacy,
                cash_custody="A book allocation is not custody segregation. External movement and its availability are unmodeled.",
                uncapped_sensitivity=[scenario(bp, extra) for bp in (20, 50) for extra in (0, 6129)])


def verify(data):
    if data["legacy_cap_only"][0]["max_all_in_ticket_micro"] != 800_000:
        raise AssertionError("Smallest legacy ticket")
    base, extra, stress, stress_extra = data["uncapped_sensitivity"]
    for low, high in ((base, extra), (stress, stress_extra)):
        for a, b in zip(low["thresholds"], high["thresholds"], strict=True):
            if b["one_required_micro"] - a["one_required_micro"] != 6129:
                raise AssertionError("Fixed expense counted incorrectly")
            if 8 in a["fits_two_usd"] or a["fits_two_usd"] != [32, 128, 512]:
                raise AssertionError("Two-ticket capacity")
        bad = low["minimum_entry_then_15pct_drop"]
        if bad["adverse_mark_micro"] != 4_250_000 or bad["conditional_proceeds_micro"] is not None:
            raise AssertionError("Below-minimum position counted as sold")
    if [r["one_required_micro"] for r in base["thresholds"]] != [5_010_000, 5_894_118, 7_157_143, 10_020_000]:
        raise AssertionError("Primary thresholds")
    if [r["at_8"]["state"] for r in stress_extra["thresholds"]] != ["passes_size_only"] * 3 + ["below_exit_min"]:
        raise AssertionError("Gap eligibility")


if __name__ == "__main__":
    data = build()
    verify(data)
    output = HERE / "capacity.json"
    encoded = (json.dumps(data, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if sys.argv[1:] == ["--check"]:
        if output.read_bytes() != encoded:
            raise SystemExit("capacity.json differs")
    elif not sys.argv[1:]:
        output.write_bytes(encoded)
    else:
        raise SystemExit("Run with no arguments to write or --check to compare")
    print("PASS: 16 exact minimum boundaries, two-ticket checks, blocked exits and overhead")
