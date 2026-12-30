"""Binding checks against both unapplied reference-rate revisions. Python 3.12 -B -I -S."""
import ast
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
FIX = runpy.run_path(str(HERE.parent / "binding/fixture.py"))
require = FIX["require"]
CLOCK = 10_000.
TICK = 100_000_000_000
CYCLE = 51


def cycle_boundary():
    fns = FIX["PRIOR"]["functions"](ast.walk(FIX["source"]("core/pipeline.py")))
    screen, = (item for item in ast.walk(fns["live_cycle"]) if isinstance(item, ast.Call)
               and ast.unparse(item.func) == "screen")
    require(ast.unparse(screen.args[2]) == "self.cycle", "screen cycle")
    advance, = (item for item in fns["process"].body if isinstance(item, ast.AugAssign)
                and ast.unparse(item) == "self.cycle += 1")
    planned, = (item for item in ast.walk(fns["process"]) if isinstance(item, ast.Call)
                and ast.unparse(item.func) == "self._routes")
    require(advance.lineno < planned.lineno, "cycle update before quotes")


def exercise(path, dex_ttl=120):
    api = runpy.run_path(str(path))
    stamp, bind, read = (api[k] for k in ("Stamp", "capture", "reference_usdc"))
    clock = stamp(CLOCK, TICK, 0, 0.)
    fields = dict(cycle=CYCLE, slot=1_000, raw_usdc=Decimal("1.001"), block=1_005,
                  price_clock=clock, mint_clock=clock)
    c = FIX["candidate_type"]()("asset", "", 1., CLOCK-5, pair="pool", quote_mint="unit",
                              token_program="program", mint_check="verified",
                              mint_decimals=6, dex_id="pumpswap")
    proof = bind(c, **fields)
    require(proof is not None, "valid artificial projection")
    options = dict(cycle=CYCLE, now=CLOCK, tick_ns=TICK)

    def rate(token=c, evidence=proof, **updates):
        return read(token, evidence, **(options | updates))

    require(rate() == 1.001, "baseline")
    try:
        proof.cycle = CYCLE+1
    except FrozenInstanceError:
        pass
    else:
        raise ValueError("mutable proof")
    require(rate(evidence=bind(c, **(fields | dict(cycle=CYCLE-1)))) is None,
            "raw screen cycle leaked into the next decision")
    for other in (CYCLE-1, CYCLE+1, 51., True, None):
        require(rate(cycle=other) is None, "mismatched cycle")
    mismatches = dict(mint="fallback", pair="replacement", quote_mint="bridge",
                      dex_id="raydium", token_program="alternate", source="mock",
                      mint_check="unverified", observed_at=c.observed_at+1,
                      price=1.0000000000000002, mint_decimals=7)
    for field, value in mismatches.items():
        require(rate(replace(c, **{field: value})) is None, field)
    for invalid in (dict(mint_decimals=True), dict(mint_decimals=6.), dict(mint_decimals=None),
                    dict(mint_decimals=19), dict(source="unknown"), dict(mint_check=""),
                    dict(mint_check="unverified"), dict(pair=c.mint), dict(price=float("nan")),
                    dict(price=True), dict(observed_at=False)):
        bad = replace(c, **invalid)
        require(bind(bad, **fields) is None and rate(bad) is None, "invalid key")
    other = replace(c, mint="fallback", pair="different")
    require(rate(c, bind(other, **fields)) is None and rate(other) is None, "fallback")
    require(rate(evidence=None) is None, "missing evidence")
    for field in ("mint_decimals", "price", "observed_at", "pair"):
        moved = FIX["complete_projection"](c, CLOCK, **{field: mismatches[field]})
        require(rate(moved) is None, "changed completion input")
    audit = FIX["complete_projection"](c, CLOCK, audit_at=CLOCK-1, dev_at=CLOCK-1)
    require(audit != c and rate(audit) == 1.001, "unrelated enrichment")
    adverse = FIX["complete_projection"](c, CLOCK, contract_safe=False)
    require(adverse.contract_safe is False and rate(adverse) == 1.001, "independent safety state")
    for field, limit in (("price_clock", 60), ("mint_clock", 30)):
        for before in (replace(clock, age=limit), replace(clock, date_age=float(limit))):
            frozen = bind(c, **(fields | {field: before}))
            require(rate(c, frozen) == 1.001 and rate(c, frozen, tick_ns=TICK+1) is None
                    and rate(c, frozen, now=CLOCK+0.001) is None, "timing bound")
    require(rate(now=CLOCK-1) is None and rate(tick_ns=TICK-1) is None, "clock reversal")
    exact = replace(c, observed_at=CLOCK-dex_ttl)
    p = bind(exact, **fields)
    require(rate(exact, p) == 1.001 and rate(exact, p, now=CLOCK+.0001) is None,
            f"{dex_ttl}-second boundary")
    with localcontext(prec=3):
        leak = rate(exact, p, now=CLOCK+.0001) is not None
    return dict(dex_seconds=dex_ttl, rejected_field_substitutions=len(mismatches), rejected_audit_substitutions=4,
                preserved_unrelated_audit=True, stale_at_low_precision_accepted=leak)


def verify():
    cycle_boundary()
    first = FIX["PROPOSAL"].parent / "first/reference_rate.py"
    require(sha256(first.read_bytes()).hexdigest() ==
            "041768882695ce4f744581dbe00c10c794229fe445bda0c3b2f7334f82b6ff77", "first revision")
    old = exercise(first)
    second = exercise(FIX["PROPOSAL"].parent / "second/reference_rate.py")
    third = exercise(FIX["PROPOSAL"].parent / "third/reference_rate.py")
    new = exercise(FIX["PROPOSAL"], dex_ttl=90)
    require(old["stale_at_low_precision_accepted"]
            and all(not x["stale_at_low_precision_accepted"] for x in (second, third, new)),
            "precision regression")
    return dict(first=old, second=second, third=third, revised=new,
                revised_sha256=sha256(FIX["PROPOSAL"].read_bytes()).hexdigest())


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
