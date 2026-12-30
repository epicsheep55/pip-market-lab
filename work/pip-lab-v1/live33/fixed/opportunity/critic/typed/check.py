"""Reproduce numeric equality across unequal types on a manually changed proof."""
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

LEAD = Path(__file__).resolve().parents[2] / "lead"
SECOND = LEAD / "second/reference_rate.py"
THIRD = LEAD / "third/reference_rate.py"
FINAL = LEAD / "reference_rate.py"
PIN = "f472b47eb278954e3d4c6703f0f8c15314d8ae2a16eb05c582f7dc852559e2e0"
THIRD_PIN = "be9b08682398f9384b8e23516e9bde22ca39cb85bab9dff3004bcaa877e3cc0e"
UNIT = 1_000_000_000


def test(path):
    env = runpy.run_path(str(path))
    c = Box(source="live", mint="unit", pair="pool", dex_id="pumpswap", quote_mint="quote",
            token_program="program", mint_check="verified", mint_decimals=0, observed_at=10000., price=1.)
    stamp = env["Stamp"](10000., UNIT, 0, 0.)
    args = dict(cycle=17, slot=5000, block=4990, raw_usdc=1, price_clock=stamp, mint_clock=stamp)
    proof = env["capture"](c, **args)
    assert type(proof.raw_usdc) is Decimal and type(proof.observation[6]) is int

    def rate(p):
        return env["reference_usdc"](c, p, cycle=17, now=10002., tick_ns=3*UNIT)

    assert rate(proof) == 1.
    wrong = {}
    for name, index, substitute in (
        ("scale_boolean", 6, False), ("scale_float", 6, 0.), ("scale_decimal", 6, Decimal(0)),
        ("price_boolean", 7, True), ("price_integer", 7, 1), ("timestamp_integer", 8, 10000),
        ("timestamp_decimal", 8, Decimal(10000)), ("scale_signal_nan", 6, Decimal("sNaN")),
    ):
        fields = list(proof.observation)
        fields[index] = substitute
        changed = replace(proof, observation=tuple(fields))
        try:
            value = rate(changed)
        except InvalidOperation:
            wrong[name] = "comparison_raised"
        else:
            if value is not None:
                wrong[name] = value
    if rate(replace(proof, raw_usdc=1)) is not None:
        wrong["raw_integer_in_decimal_field"] = 1.
    errors = []
    for key in ("price_clock", "mint_clock"):
        for field, values in (
            ("tick_ns", (False, float(UNIT), -1, 2**64, None)),
            ("wall", (True, 0, float("nan"), float("inf"), 10003.)),
            ("age", (False, 0., -1, 61, None)),
            ("date_age", (False, -1, float("nan"), float("inf"), 61)),
        ):
            for value in values:
                malformed = replace(stamp, **{field: value})
                if rate(replace(proof, **{key: malformed})) is not None:
                    errors.append((key, field, value))
        for invalid in (None, dict(wall=10000., tick_ns=UNIT, age=0, date_age=0.)):
            if rate(replace(proof, **{key: invalid})) is not None:
                errors.append((key, "type"))
    assert not errors, errors
    return wrong


def stalled_wall(path, initial_age=118, elapsed=2):
    env = runpy.run_path(str(path))
    source = Box(source="live", mint="unit", pair="pool", dex_id="pumpswap", quote_mint="quote",
                 token_program="program", mint_check="verified", mint_decimals=6,
                 observed_at=10000.-initial_age, price=1.)
    stamp = env["Stamp"](10000., UNIT, 0, 0.)
    proof = env["capture"](source, cycle=17, slot=5000, block=4990, raw_usdc=1,
                           price_clock=stamp, mint_clock=stamp)
    return [env["reference_usdc"](source, proof, cycle=17, now=10000., tick_ns=(1+elapsed)*UNIT + delta)
            for delta in (0, 1)]


def verify():
    assert sha256(SECOND.read_bytes()).hexdigest() == PIN
    assert sha256(THIRD.read_bytes()).hexdigest() == THIRD_PIN
    previous, corrected, current = test(SECOND), test(THIRD), test(FINAL)
    accepted = {"scale_boolean", "scale_float", "scale_decimal", "price_boolean",
                "price_integer", "timestamp_integer", "timestamp_decimal", "raw_integer_in_decimal_field"}
    assert previous == ({k: 1. for k in accepted} | {"scale_signal_nan": "comparison_raised"})
    assert not corrected and not current
    assert stalled_wall(SECOND) == [1., 1.] and stalled_wall(THIRD) == [1., None]
    assert stalled_wall(THIRD, 89, 1) == [1., 1.]
    assert stalled_wall(FINAL, 89, 1) == [1., None]
    assert stalled_wall(FINAL, 90, 0) == [1., None]
    assert stalled_wall(FINAL) == [None, None]
    return dict(previous_type_aliases=len(accepted), previous_comparison_errors=1,
                revised_withheld=9, clock_rejections_each=44, dex_at_limit=True,
                dex_tick_past_limit=False, archived_dex_limit=120, final_dex_limit=90)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
