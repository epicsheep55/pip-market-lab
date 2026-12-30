"""Isolated exact-in route arithmetic. Only synthetic records and static public code."""
import ast
from collections import Counter
from copy import deepcopy
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from types import SimpleNamespace
import runpy

here = Path(__file__).resolve().parent


def pinned(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("Changed source " + path.name)
    return data


src = pinned(here.parents[6] / "outputs/crypto_consensus/data/entry_quotes.py",
             "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c")
pinned(here.parent / "cases.py", "6a22997a75be16ea2f0433a8ef6a6c3e44ffb8b911d67cb00af38355eb9ee32a")
pinned(here.parents[1] / "seed.py", "64d599e1f2ca822f0b2b7fd54342d7c6840aed5b9ef0617f44b0cfee92a661cd")
seed = runpy.run_path(str(here.parents[1] / "seed.py"))
rows = {r["id"]: r for r in runpy.run_path(str(here.parent / "cases.py"))["cases"]()}
env = dict(USDC=seed["U"], WSOL=seed["W"], Candidate=SimpleNamespace, Unavailable=ValueError,
           mint_address=lambda value: value == seed["B"], Decimal=Decimal, localcontext=localcontext,
           MAX_SLIPPAGE_PCT=1)
nodes = ast.parse(src).body
pure = [n for n in nodes if n.lineno in (26, 27, 56, 86, 93, 158)]
assert [n.lineno for n in pure] == [26, 27, 56, 86, 93, 158]
exec(compile(ast.Module(pure, []), "static arithmetic", "exec"), env)
leg, = [n for n in nodes if getattr(n, "name", "") == "_leg"]
fields = [n for n in leg.body if 305 <= n.lineno <= 322]
assert [n.lineno for n in fields] == [305, 308, 311, 314, 315, 316, 318, 322]
predicates = compile(ast.Module(fields, []), "static quote predicates", "exec")


def read(r):
    candidate = SimpleNamespace(**r["candidate"])
    amount = r["quantity"]
    for side in ("buy", "sale"):
        a, b = (seed["U"], seed["T"]) if side == "buy" else (seed["T"], seed["U"])
        data = r[side]
        args = dict(env, src=a, dst=b, raw=amount, data=data)
        try:
            exec(predicates, args)
            assert args["impact"] <= 1
            env["_route"](candidate, data, a, b, amount, args["out"])
        except ValueError as e:
            return side + " " + str(e)
        amount = args["minimum"]
    return "accepted"


def priority(q):
    """Independent single-path model. Observable input reduction takes priority."""
    raw = int(q["inAmount"])
    routed = int(q["routePlan"][0]["swapInfo"]["inAmount"])
    gross = int(q["routePlan"][-1]["swapInfo"]["outAmount"])
    rate = Fraction(q.get("feeBps", 0), 10000)
    if routed == raw:
        expected = ceil(gross * (1 - rate))
    elif q.get("feeMint") == q["inputMint"] and routed == ceil(raw * (1 - rate)):
        expected = gross
    else:
        return False
    return expected == int(q["outAmount"])


results = {name: read(row) for name, row in rows.items()}
assert len(results) == 64
for k, r in rows.items():
    assert (results[k] == "accepted") == (priority(r["buy"]) and priority(r["sale"])), k
changed = {k: results[k] for k, r in rows.items() if (results[k] != "accepted") != (r["kind"] == "original_hold")}
assert changed == {k: "buy inconsistent route output" for k in ("buy_100_99", "buy_100_99_declared_plus")}
print("Frozen", dict(Counter(results.values())), "corrections", changed)


def output_control(gross, net, declaration, rate=100):
    r = deepcopy(rows["buy_100_99"])
    q = r["buy"]
    q["feeBps"] = q["platformFee"]["feeBps"] = rate
    q["platformFee"]["amount"] = str(declaration)
    q["routePlan"][-1]["swapInfo"]["outAmount"] = str(gross)
    q["outAmount"] = str(net)
    units = str(ceil(Fraction(net * 9926, 10000)))
    q["otherAmountThreshold"] = r["sale"]["inAmount"] = units
    r["sale"]["routePlan"][0]["swapInfo"]["inAmount"] = units
    return read(r)


controls = {(1000000, 990000, 0): True, (1000000, 990000, 1): True,
            (1000000, 989999, 0): False, (1000000, 990001, 0): False,
            (99, 99, 0): True, (100, 100, 0): False, (100, 99, 0): True,
            (1000000, 1000000, 0, 0): True}
for t, ok in controls.items():
    assert output_control(*t) == ("accepted" if ok else "buy inconsistent route output"), t
assert results["buy_100_100"] == results["sale_100_99"] == "accepted"
print(len(controls), "additional controls matched, unchanged 99 input, synthetic only")
