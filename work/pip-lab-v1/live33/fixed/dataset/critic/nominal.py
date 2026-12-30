"""Price-band differential against isolated trial02 code. No provider or decoder."""
from __future__ import annotations
import ast
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as Box


HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[2] / "operator/trial02"


def need(condition):
    if not condition:
        raise AssertionError("nominal/minimum differential failed")


def oracle():
    env = dict(D=Decimal, localcontext=localcontext)
    for name, pin, names in (
        ("agents/common.py", "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
         {"number"}),
        ("live/admission.py", "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
         {"Blocked", "require", "validate_route_price"}),
    ):
        raw = (TRIAL / name).read_bytes()
        need(sha256(raw).hexdigest() == pin)
        defs = [n for n in ast.parse(raw).body if getattr(n, "name", "") in names]
        need(len(defs) == len(names))
        exec(compile(ast.Module(defs, type_ignores=[]), "<isolated price guard>", "exec"), env)

    def valid(i, leg, dp, price, fx):
        intent = Box(buy=i == 0, raw=leg["debit"], price=price)
        try:
            env["validate_route_price"](intent, dp, leg["minimum"], leg["decoded_out"],
                                        price, usdc=fx, checking_exit=i == 1)
            return True
        except env["Blocked"]:
            return False
    return valid


def retained(quoted):
    # Subtract the whole-unit haircut, independently of the decoder's ceiling formula.
    return quoted - quoted*3//400


def pair(dp, price, fx, enter, leave, perturb=None):
    identity = dict(run=object(), ticket=object(), cycle=1, slot=1,
                    source="build", asset="sample", pool="pool")
    legs, raw = [], 500000
    for i, (side, quoted) in enumerate((("entry", enter), ("exit", leave))):
        m = retained(quoted) - int(perturb == i)
        t = 100 + 3*i
        legs.append(dict(identity, side=side, phase="accepted", debit=raw, minimum=m,
                         wire_in=raw, wire_out=quoted, decoded_out=quoted, decoded_minimum=m,
                         wire_minimum=m, bps=75, at=t, end=t+1,
                         at_ns=t*10**9, end_ns=(t+1)*10**9))
        raw = m
    scan = dict(identity, reference_only=True, plan_amount=.5, quote_coverage=True,
                quote_full=True, quote_status="Two-way quote checked", quote_pool="pool",
                quote_mint_in_scope="sample", decimals=dp, price=price, quote_usdc_price=fx,
                quote_at=100, status_quote_at=100, exit_quote_at=103, status_exit_quote_at=103,
                entry_quote_raw=500000, tokens_quote_raw=legs[0]["minimum"], return_quote_raw=raw,
                review_at=105, published_at=106, observed_at=107,
                review_ns=105*10**9, published_ns=106*10**9, observed_ns=107*10**9)
    return scan, legs


def check():
    valid = oracle()
    d = run_path(str(HERE.parent / "diagnostic.py"))
    probe = d["build_trace"]
    counts = dict(price_pairs=0, accepted=0, minimum_only_failures=0, nominal_only_failures=0,
                  altered_minima_rejected=0, exact_boundaries=0, altered_wire_minima_rejected=0)
    for dp, price, fx in ((6, 1, 1), (0, 1e-6, .995), (9, .013, 1.005), (18, 1, .997)):
        target = F(10**dp, 2) * F(str(fx)) / F(str(price))
        center = ceil(target)
        if dp == 6:
            # Force both references to exactly 500000 for inclusive endpoint tests.
            center = (500000 - 1)*400//397 + 1
        for i in range(2):
            ideal = target if not i else F(retained(center)*500000, 1) / target
            lower, upper = ideal*F(97, 100), ideal*F(103, 100)
            # First nominal whose rounded minimum can clear the lower bound.
            low = (ceil(lower) - 1)*400//397 + 1
            high = floor(upper)
            for q in (low - 1, low, high, high + 1):
                enter = center if i else q
                leave = q if i else ceil(F(retained(enter)*500000, 1) / target)
                scan, legs = pair(dp, price, fx, enter, leave)
                actual = [valid(j, leg, dp, price, fx) for j, leg in enumerate(legs)]
                above, below = q > upper, retained(q) < lower
                need(actual[1-i] and actual[i] == (not above and not below))
                need(d["receipt"](scan, legs)["result"] == "pair")
                result = probe(scan, legs)
                need((result is not None) == all(actual))
                if result is not None:
                    need(result == dict(d["receipt"](scan, legs), nominal_and_minimum_checked=True))
                    legs[i]["wire_minimum"] += 1
                    need(probe(scan, legs) is None)
                    counts["altered_wire_minima_rejected"] += 1
                counts["price_pairs"] += 1
                counts["accepted"] += int(all(actual))
                counts["exact_boundaries"] += int(retained(q) == lower or q == upper)
                counts["minimum_only_failures"] += int(below and lower <= q <= upper)
                counts["nominal_only_failures"] += int(above and lower <= retained(q) <= upper)
            # Shift every echo of one retained minimum coherently by one unit.
            scan, legs = pair(dp, price, fx, center, ceil(F(retained(center)*500000, 1)/target), i)
            need(all(valid(j, leg, dp, price, fx) for j, leg in enumerate(legs)))
            need(d["receipt"](scan, legs)["result"] == "pair" and probe(scan, legs) is None)
            counts["altered_minima_rejected"] += 1
    need(counts == dict(price_pairs=32, accepted=16, minimum_only_failures=8,
                        nominal_only_failures=8, altered_minima_rejected=8, exact_boundaries=8,
                        altered_wire_minima_rejected=16))
    return counts


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))

