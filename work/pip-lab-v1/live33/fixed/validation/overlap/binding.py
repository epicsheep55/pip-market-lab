"""Reproduce simultaneous drift against the original proposal and the v2 pair binding."""
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from math import inf, nextafter
from pathlib import Path
import runpy


def verify(proposal=None):
    if not __debug__:
        raise ValueError("Assertions required")
    root = Path(__file__).resolve().parents[1]
    path = Path(proposal) if proposal else root / "recheck.py"
    source = path.read_bytes()
    digest = sha256(source).hexdigest()
    assert digest == "752438ca6a201916a83621086ad9e605350414d74410f94b0e980ba3f3d7249c"
    r = {}
    exec(compile(source, "<recheck v2>", "exec"), r)
    p = runpy.run_path(str(root / "parity.py"))
    u = runpy.run_path(str(root.parent / "opportunity/lead/reference_rate.py"))
    e = p["load"]()
    plan = e["Plan"](.5, 1)
    stamp = u["Stamp"](999., 10_000_000_000, 0, 0.)

    def proof(c, rate):
        return u["capture"](c, cycle=8, slot=800, block=800, raw_usdc=Decimal(str(rate)),
                            price_clock=stamp, mint_clock=stamp)

    def guard(c, now, ns):
        rate = u["reference_usdc"](c, latest, cycle=8, now=now, tick_ns=ns)
        return type(rate) is float and rate == c.quote_usdc_price

    def check(c, test):
        return r["recheck"](c, plan, test, 1003., 14_000_000_000,
                            clear_quote=e["clear_quote"], quote_problem=e["quote_problem"])

    kept = rejected = 0
    for rate, direction in ((.995, inf), (1., inf), (1., -inf), (1.005, -inf)):
        f = p["EXEC"]["run"](rate=rate)
        matched = p["candidate"](e, f, "Build")
        latest = proof(matched, rate)
        bound = r["bind_pair"](guard, matched)
        sibling = replace(matched, notes=("synthetic enrichment",), liquidity_usd=50000.)
        for c in (matched, sibling):
            assert check(c, bound) is c
            kept += 1
        step = nextafter(rate, direction)
        changed = replace(sibling, quote_usdc_price=step, quote_check="Two-way quote checked")
        latest = proof(changed, step)
        assert check(changed, guard) is changed
        for c in (sibling, changed):
            erased = check(c, bound)
            assert erased.quote_status == r["INVALID"] and erased.quote_check == ""
            assert erased.quote_full is False and erased.quote_usdc_price is None
            assert erased.quote_at is erased.exit_quote_at is None
            assert erased.entry_quote_raw is erased.tokens_quote_raw is erased.return_quote_raw is None
            rejected += 1
    return dict(version=digest[:12], retained=kept, rejected=rejected,
                simultaneous_drift_rejected=rejected//2)


if __name__ == "__main__":
    print(verify())
