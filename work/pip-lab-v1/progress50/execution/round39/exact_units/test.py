"""Isolated comparison on invented split quotes. No live app imports or requests."""
import ast
from collections import Counter
from copy import deepcopy
from decimal import Decimal, localcontext
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import re
import runpy
from types import SimpleNamespace

here = Path(__file__).resolve().parent
screen = here.parents[2] / "steps/screen"
seed_path = here.parents[1] / "round37/seed.py"
assert sha256(seed_path.read_bytes()).hexdigest() == "64d599e1f2ca822f0b2b7fd54342d7c6840aed5b9ef0617f44b0cfee92a661cd"
s = runpy.run_path(str(seed_path))


def load(folder, pin):
    raw = (screen / folder / "data/entry_quotes.py").read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("Static source changed")
    tree = ast.parse(raw).body
    names = {"_BridgeMismatch", "_raw", "_impact", "_route", "_screen_metadata"}
    nodes = [n for n in tree if n.lineno in (26, 27) or getattr(n, "name", None) in names]
    env = dict(Decimal=Decimal, localcontext=localcontext, re=re, MAX_SLIPPAGE_PCT=1,
               Candidate=SimpleNamespace, USDC=s["U"], WSOL=s["W"], Unavailable=ValueError,
               mint_address=lambda v: v in (s["B"], s["C"]))
    exec(compile(ast.Module(nodes, []), "pure amount checks", "exec"), env)
    assert ("_screen_metadata" in env) == (folder == "revision")
    leg, = [n for n in tree if getattr(n, "name", None) == "_leg"]
    first = 305 if folder == "before" else 370
    checks = [n for n in leg.body if first <= n.lineno <= first + 17]
    assert len(checks) == 8 and not any(isinstance(v, ast.Await) for n in checks for v in ast.walk(n))
    return env, compile(ast.Module(checks, []), "pure quote checks", "exec")


readers = (load("before","2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"),
           load("revision","f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035"))


def read(reader, r):
    env, predicate = reader
    labels = {}
    candidate = SimpleNamespace(**r["candidate"])
    units = r["quantity"]
    for side in ("buy", "sale"):
        a, b = (s["U"], s["T"]) if side == "buy" else (s["T"], s["U"])
        q = r[side]
        ns = dict(env, data=q, src=a, dst=b, raw=units)
        try:
            exec(predicate, ns)
            assert ns["impact"] <= 1
            env["_route"](candidate, q, a, b, units, ns["out"])
            if "_screen_metadata" in env:
                env["_screen_metadata"](q, a, b, units, ns["out"], labels)
        except ValueError as e:
            return str(e)
        units = ns["minimum"]
    return "ok"


def write_total(hops, key, value):
    for i, h in enumerate(hops):
        h[key] = str(value // len(hops) + (i < value % len(hops)))


def fixture(side, style, rate, gross, mint, declared):
    row = s["seed"]("split", "keep", "consistent", "synthetic", quantity=500003, split=True)
    q = row[side]
    src, dst = q["inputMint"], q["outputMint"]
    raw = int(q["inAmount"])
    first = [st["swapInfo"] for st in q["routePlan"] if st["swapInfo"]["inputMint"] == src]
    last = [st["swapInfo"] for st in q["routePlan"] if st["swapInfo"]["outputMint"] == dst]
    charge = int(Fraction((raw if style == "input" else gross) * rate, 10000))
    write_total(first, "inAmount", raw - charge if style == "input" else raw)
    write_total(last, "outAmount", gross)
    net = gross if style == "input" else gross - charge
    q.update(outAmount=str(net), otherAmountThreshold=str((net * 9926 + 9999)//10000),
             feeBps=rate, platformFee={"feeBps":rate})
    if mint != "omit":
        q["feeMint"] = src if mint == "src" else dst if mint == "dst" else mint
    if declared != "omit":
        q["platformFee"]["amount"] = {"exact": str(charge), "next": str(charge + 1),
                                       "padded": "0" + str(charge)}.get(declared, declared)
    if side == "buy":
        row["sale"] = s["leg"](int(q["otherAmountThreshold"]), False, split=True)
    return row

groups = Counter()


def trial(name, args, expected, nested=False):
    for side in ("buy", "sale"):
        obj = fixture(side, *args)
        if nested:
            q = obj[side]
            q["platformFee"]["feeMint"] = q.pop("feeMint")
        actual = tuple(read(reader, deepcopy(obj)) for reader in readers)
        assert actual == expected, (name, side, actual)
        groups[actual] += 1
    print(name, *expected)


both = ("ok", "ok")
no_mint = ("invalid platform fee", "invalid platform fee")
wrong_units = ("ok", "unverified platform fee units")
wrong_amount = ("ok", "conflicting platform fee amount")
noncanonical = ("ok", "invalid platform fee amount")
for style, mint in (("input","src"), ("output","dst")):
    for level, gross in ((37, 1000003), (101, 899999)):
        for field, verdict in (("exact",both), ("next",wrong_amount), ("omit",both), ("padded",noncanonical)):
            trial(style + "_" + field, (style,level,gross,mint,field), verdict)
        trial(style + "_missing", (style,level,gross,"omit","exact"), no_mint)
        trial(style + "_nested_only", (style,level,gross,mint,"exact"), no_mint, True)
    for field, verdict in (("omit",both), ("exact",wrong_units), ("0",wrong_units)):
        trial("gross_through_" + field, ("output",37 if style=="input" else 101,1000003,"src",field), verdict)

for mint in ("omit","src","dst"):
    for amount, verdict in (("omit",both), ("0",both), (0,both), ("1",wrong_amount)):
        trial("zero_" + mint + "_" + repr(amount), ("output",0,1000003,mint,amount), verdict)
for bad in (False, 7, [], {}, "", s["W"]):
    trial("malformed_or_unrelated_" + str(type(bad)), ("output",0,1000003,bad,"0"), both)

for mint in ("src","dst"):
    for gross in (269,270,271):
        verdict = wrong_units if mint=="src" and gross==271 else both
        trial("rounded_" + mint + "_" + str(gross), ("output",37,gross,mint,"exact"), verdict)
print("pair comparisons", sum(groups.values()), dict(groups))
