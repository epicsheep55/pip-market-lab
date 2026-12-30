"""PIP-78. Invented two-pool examples only. No observation reader or application imports."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import json
from math import floor
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
STUDY = LAB / "screen_size"
STAGED = LAB / "entry_clock/boundary3/scratch"
PIN = "42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828"
TEXT = {
    "data/entry_quotes.py":"2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/route_preview.py":"efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "data/migration.py":"fda17e49f6c5e224151e967cc180f585bc17a48fa2fafe5dd7473cd92d8b15a9",
    "live/exchange.py":"a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11",
    "live/preflight.py":"378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7",
    "live/routes.py":"28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
    "live/admission.py":"c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
}


def check(ok):
    if not ok:
        raise ValueError("example mismatch")


def pinned(path, digest):
    check(path.resolve() == path and path.is_file())
    data = path.read_bytes()
    check(sha256(data).hexdigest() == digest)
    return data


def pure_counts():
    design = json.loads(pinned(STUDY / "Design.json", PIN))["method"]
    check(design["periods"] == [[1798423200+7200*i,1798430400+7200*i] for i in range(10)])
    for name, digest in TEXT.items():
        pinned(STAGED / name, digest)
    pinned(STAGED / "live/tokens.py", design["public_definitions"])
    # Only the sealed, pure PIP-70 arithmetic and grouping functions run.
    # No application, scanner, decision reader or period report is loaded.
    code = pinned(STUDY / "prices.py", design["files"]["prices.py"])
    scope = {}
    exec(compile(code, "prices.py", "exec"), scope)
    return scope["count_groups"], design["periods"][0]


def world(group, period, approved_denomination):
    a,b = period
    visits = {}
    for i, denomination in enumerate(("direct", "wrapped")):
        approved = denomination == approved_denomination
        visits[i] = [dict(at=a+100+i, approved=approved, clean=True, yes=set(range(10 if approved else 8)),
                          denomination=denomination, proposed=620000, quote_kind="bound",
                          lot=dict(price=Decimal(1), entry=620000, proceeds=605000, par=False))]
    original = group(SimpleNamespace(VETOES=(0,1)), visits, a, b, Counter())
    direct = sum(int(v["approved"] and v["denomination"] == "direct") for rr in visits.values() for v in rr)
    check(original["scan"]["approvals"] == original["groups"]["approved"]["anchors"] == 1)
    check(all(v["anchors"] == 1 for v in original["quoted_by_asset"].values()))
    return json.dumps(original, sort_keys=True, separators=(",",":")).encode(), direct


def costs(width, bridge):
    # Whole micro-USDC endpoints at par. The extra amount is a hypothetical sensitivity only.
    lamports = sum((128+w)*2575 for w in ([width,90]+([165] if bridge else [])))
    setup = Fraction(lamports * 60, 1000)
    fee = 3000
    lower = max(420000, floor((85*(setup+fee) + 100*fee)/12) + 1)
    upper = floor(820000 - fee - setup)
    # Independent integer checks on either side of the strict and inclusive endpoints.
    def mark(p):
        return 97*p*1000 - 100*fee*1000 > 85*((p+fee)*1000 + lamports*60)

    def cap(p):
        return (p+fee)*1000 + lamports*60 <= 820000*1000

    check(mark(lower) and not mark(lower-1))
    check(cap(upper) and not cap(upper+1))
    check((lower <= 620000 <= upper) == (not bridge))
    check((lower <= upper) == (not bridge))
    return dict(width=width, new_bridge=bridge, setup_lamports=lamports, stop_floor=lower, cap_ceiling=upper)


def main():
    group, period = pure_counts()
    left, yes = world(group, period, "direct")
    right, no = world(group, period, "wrapped")
    check(left == right and yes == 1 and no == 0)
    return dict(synthetic_only=True, same_original_summary=True, common_digest=sha256(left).hexdigest(),
                usdc_approvals_out_of_one=[yes,no], cost_controls=[costs(w,b) for w in (165,170) for b in (False,True)])


if __name__ == "__main__":
    print(json.dumps(main(), sort_keys=True, indent=2))
