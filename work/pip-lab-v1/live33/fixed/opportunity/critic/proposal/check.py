"""Adversarial test of the unapplied public rate helper. No external I/O."""
from decimal import Decimal
import json
import math
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

MODULE = Path(__file__).resolve().parents[2] / "lead/reference_rate.py"
C = Box(source="live", mint="unit", pair="pool", dex_id="pumpswap", quote_mint="quote",
        token_program="program", mint_check="verified", mint_decimals=6, observed_at=10000., price=1.)


def cases(env):
    stamp, capture, use = (env[key] for key in ("Stamp", "capture", "reference_usdc"))
    base = stamp(10000., 1000000000, 0, 0.)
    args = dict(cycle=17, slot=5000, raw_usdc=Decimal("0.9998"), block=4990,
                price_clock=base, mint_clock=base)

    def check(name, allow, *, now=10002., tick_ns=3000000000, **overrides):
        proof = capture(C, **(args | overrides))
        result = use(C, proof, cycle=17, now=now, tick_ns=tick_ns)
        expected = float(overrides.get("raw_usdc", args["raw_usdc"])) if allow else None
        yield name, expected, result

    yield from check("valid", True)
    for field, ttl in (("price_clock", 60), ("mint_clock", 30)):
        for source, age, date_age in (("age", ttl-2, 0.), ("date", 0, ttl-2.),
                                      ("both", ttl-2, ttl-2.)):
            tag = field + "_" + source
            change = {field: stamp(10000., 1000000000, age, date_age)}
            yield from check(tag + "_exact", True, **change)
            yield from check(tag + "_tick_over", False, tick_ns=3000000001, **change)
            yield from check(tag + "_wall_over", False, now=math.nextafter(10002., math.inf), **change)
        for source, age, date_age in (("age", ttl-1, 0.), ("date", 0, ttl-1.)):
            yield from check(field + "_" + source + "_old", False,
                             **{field: stamp(10000., 1000000000, age, date_age)})
    for raw in ("0.995", "1.005", "0.99980", "1.0000000000000002"):
        yield from check(raw, True, raw_usdc=Decimal(raw))
    for raw in ("0.994999999999999999", "1.005000000000000001",
                "1.000000000000000001", "0.999999999999999999", "NaN", "Infinity"):
        yield from check(raw, False, raw_usdc=Decimal(raw))
    for index, raw in enumerate((0.9998, "0.9998", True, None)):
        yield from check("wrong_type_" + str(index), False, raw_usdc=raw)
    yield from check("integer_par", True, raw_usdc=1)
    for off in (-181, -180, 96, 97):
        yield from check("offset_" + str(off), -180 <= off <= 96, block=5000 + off)
    for field in ("slot", "block"):
        for index, bad in enumerate((True, None, 0, 5000., 2**64)):
            yield from check(field + str(index), False, **{field: bad})
    yield from check("wall_regressed", False, now=9999.)
    yield from check("tick_regressed", False, tick_ns=999999999)
    yield from check("negative_date_age", False, price_clock=stamp(10000., 1000000000, 0, -1.))
    yield from check("invalid_age", False, mint_clock=stamp(10000., 1000000000, True, 0.))
    # Start the price clock when headers are received. With 57s of prior age,
    # one second of transfer and three more seconds, 61s exceeds its TTL.
    yield from check("original_header_stamp", False, now=10004., tick_ns=5000000000,
                     price_clock=stamp(10000., 1000000000, 57, 0.))
    # A caller substituting the later body receipt time would lose a second.
    yield from check("substituted_body_stamp", True, now=10004., tick_ns=5000000000,
                     price_clock=stamp(10001., 2000000000, 57, 0.))


def verify():
    rows = list(cases(runpy.run_path(str(MODULE))))
    assert len({name for name, _, _ in rows}) == len(rows) == 58
    errors = [name for name, expected, result in rows
              if type(result) is not type(expected) or expected != result]
    assert not errors, errors
    passed = sum(expected is not None for _, expected, _ in rows)
    assert passed == 15
    return dict(cases=len(rows), returned_rate=passed, withheld=len(rows)-passed,
                price_ttl=60, mint_ttl=30, extra_ns_rejected=True,
                header_stamp_age61="withheld", substituted_body_stamp_age60="returns rate")


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
