"""Independent integer lookup for the four prespecified synthetic frames only."""
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from math import inf, nan, nextafter
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
PLANNER = HERE.parent / "lead" / "paper_plan.py"
PIN = "30ab2da76187e01fcb9b9994a3cf0c2431c4400ba71de6dcb6213d4b4eb69d51"


# Each row is equity, free cash, floor, minimum, maximum, then the three
# targets. Values are whole cents. No allocation calculation is imported.
ROWS = {
    ("balance_no_pause", "eight"): (800, 740, 0, 40, 80, (40, 60, 80)),
    ("balance_no_pause", "reference"): (1000, 1000, 0, 40, 80, (50, 75, 80)),
    ("fixed", "eight"): (800, 740, 850, 50, 100, (50, 60, 80)),
    ("fixed", "reference"): (1000, 1000, 850, 50, 100, (50, 75, 100)),
}
EDGE = dict(liquidity_usd=100000, whale_wallets=3, btc_change_pct=-2,
            sol_change_pct=-3, volatility_pct=12)


def _cases():
    yield dict(EDGE, liquidity_usd=10**20, whale_wallets=10**9), 2, 2
    yield dict(EDGE, volatility_pct=1000), 0, 3
    # Exercise each depth threshold on both sides, jointly with the count gate.
    for depth, whales in product((0, 30000, 49999.99, 50000, 50000.01, 99999.99,
                                  100000, 100000.01), (0, 2, 3, 4)):
        tier = 0 if depth < 50000 else 2 if depth >= 100000 and whales >= 3 else 1
        yield dict(EDGE, liquidity_usd=depth, whale_wallets=whales), tier, 2
    # Vary one macro observation at a time, use adjacent representable values.
    for field, low, high in (("btc_change_pct", -2, 100), ("sol_change_pct", -3, 100),
                             ("volatility_pct", 0, 12)):
        for x in (low, nextafter(low, inf), nextafter(high, -inf), high):
            if x != EDGE[field]:
                yield dict(EDGE, **{field: x}), 2, 2
        yield dict(EDGE, **{field: nextafter(high, inf)}), 0, 3
        if field != "volatility_pct":
            for x in (nextafter(low, -inf), -100, 1000):
                yield dict(EDGE, **{field: x}), 0, 3


def _invalid():
    substitutions = dict(
        profile=("balance", "FIXED", False, None, []),
        frame=("8", "Reference", True, None, {}),
        liquidity_usd=(-1, 10**20 + 1, False, "100000", nan, -inf, inf, None),
        whale_wallets=(-1, 10**9 + 1, True, 3.0, "3", nan, inf, None),
        volatility_pct=(-1, nextafter(1000, inf), False, "12", nan, -inf, inf, None),
    )
    for key in ("btc_change_pct", "sol_change_pct"):
        substitutions[key] = (nextafter(-100, -inf), nextafter(1000, inf),
                              True, "0", nan, -inf, inf, None)
    for field, values in substitutions.items():
        for value in values:
            yield field, value


def check(paper_plan):
    # At 80 cents two minimum gas estimates already consume 5%. The actual
    # positive 0.30% proportional fee makes this strict, even at zero slip.
    if (80 - 2) * Fraction(997, 1000)**2 - 2 >= 76:
        raise AssertionError("Small-ticket bound")
    # Only the $1 tier has a chance. Depth >= 100000 bounds slip by 0.102%.
    if (100 - 2) * (Fraction(997, 1000) * Fraction(99898, 100000))**2 - 2 < 95:
        raise AssertionError("Dollar-ticket bound")
    report = {}
    probes = [dict(EDGE, liquidity_usd=49999.99), dict(EDGE, liquidity_usd=50000),
              dict(EDGE, liquidity_usd=99999.99), dict(EDGE, whale_wallets=2),
              EDGE, dict(EDGE, volatility_pct=nextafter(12, inf))]
    valid = passing = rejected = 0
    for (profile, frame), (equity, cash, floor, low, high, targets) in ROWS.items():
        seen, amounts = set(), [None] * len(probes)
        for inputs, tier, gas in _cases():
            cents = targets[tier]
            expected = dict(amount_raw=cents * 10000, gas_micro=gas * 10000,
                            minimum_raw=low * 10000, maximum_raw=high * 10000,
                            floor_micro=floor * 10000, floor_ok=equity >= floor,
                            equity_micro=equity * 10000, cash_micro=cash * 10000,
                            estimated_round_trip_ok=cents == 100)
            actual = paper_plan(profile=profile, frame=frame, **inputs)
            if type(actual) is not dict:
                raise AssertionError("Expected a plain dictionary")
            if actual.get("profile") != profile or actual.get("frame") != frame:
                raise AssertionError("Profile or frame changed")
            for key, value in expected.items():
                if type(actual.get(key)) is not type(value) or actual[key] != value:
                    raise AssertionError((profile, frame, inputs, key, value, actual.get(key)))
            seen.add(actual["amount_raw"])
            if inputs in probes:
                amounts[probes.index(inputs)] = actual["amount_raw"]
            valid += 1
            passing += int(actual["estimated_round_trip_ok"])
        if seen != {n * 10000 for n in targets}:
            raise AssertionError("Missing allocation tier")
        if None in amounts:
            raise AssertionError("Missing boundary example")
        report[f"{profile}/{frame}"] = dict(amounts=sorted(seen), floor_ok=equity >= floor,
                                          probe_amounts_raw=amounts)
    for field, value in _invalid():
        args = dict(EDGE, profile="balance_no_pause", frame="eight")
        args[field] = value
        try:
            paper_plan(**args)
        except ValueError:
            rejected += 1
        else:
            raise AssertionError(("Malformed input accepted", field, value))
    return dict(synthetic=True, cases=valid, fields_per_case=9, labels_per_case=2,
                invalid_rejected=rejected, estimate_passes=passing, frames=report,
                probes=probes)


def run():
    if sha256(PLANNER.read_bytes()).hexdigest() != PIN:
        raise AssertionError("Sizing function changed")
    return dict(planner_sha256=PIN, oracle_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                **check(run_path(str(PLANNER))["paper_plan"]))


def verify():
    actual = run()
    expected = json.loads((HERE / "Checked.json").read_text(encoding="utf-8"))
    if expected != actual:
        raise AssertionError("Sizing receipt changed")
    return actual


if __name__ == "__main__":
    result = verify()
    print("Verified", result["cases"], "valid and", result["invalid_rejected"], "invalid inputs")
