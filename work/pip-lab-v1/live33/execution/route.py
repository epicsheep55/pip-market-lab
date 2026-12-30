"""PIP-461. Compare one hypothetical alternate encoding. No acceptance or I/O path."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace

LAB = Path(__file__).resolve().parents[2]
OLDER = LAB / "progress50/execution/round49"
SOURCES = LAB / "progress50/steps/screen/before"
# Compared byte for byte with installed public source during the initial audit.
PINS = {
    "data/entry_quotes.py":"2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/market_checks.py":"7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
    "data/route_preview.py":"efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "core/pipeline.py":"0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
    "agents/proof.py":"74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
}
for name, expected in PINS.items():
    if sha256((SOURCES/name).read_bytes()).hexdigest() != expected:
        raise RuntimeError("changed archive")


def read_tool(name, pin):
    source = OLDER / name
    if sha256(source.read_bytes()).hexdigest() != pin:
        raise RuntimeError("changed reader")
    return runpy.run_path(str(source))


P = read_tool("predicates.py", "95bcfbd8336c8a1285976256120b398d2eae225a110b39ce8d69a658ec6285ce")
F = read_tool("fixtures.py", "6036d60242e02163556bf0892a4e6406b1cc75530f5e68600456ea1898f0a786")
USDC, SOL = P["USDC"], P["SOL"]
BODY = {"inputMint","outputMint","inAmount","outAmount","otherAmountThreshold","slippageBps",
        "router","swapMode","priceImpact","routePlan"}
INF = {"ammKey","label","inputMint","outputMint","inAmount","outAmount"}
ERRORS = (P["Hold"], KeyError, TypeError, ValueError, ArithmeticError, AttributeError, RecursionError)


def fixture(side="buy", kind="direct"):
    if side not in ("buy","sale") or kind not in ("direct","bridge"):
        raise ValueError
    t = F["fixture"]()
    x = t["candidates"][0]
    c = SimpleNamespace(mint=x["mint"], pair=x["pool"], dex_id="pumpswap",
                        quote_mint=USDC if kind == "direct" else SOL)
    e = t["events"][int(side == "sale")]
    data = json.loads(e["body"])
    if kind == "direct":
        hop = data["routePlan"][int(side == "buy")]
        hop["swapInfo"].update({k:data[k] for k in ("inputMint","outputMint","inAmount","outAmount")})
        data["routePlan"] = [hop]
    for hop in data["routePlan"]:
        del hop["bps"]
    return dict(c=c, data=data, src=e["src"], dst=e["dst"], raw=e["raw"], out=int(data["outAmount"]))


def parse(p, strict=False):
    # Original _leg field checks and route reader plus an explicit 1% observation ceiling.
    body = F["wire"](p["data"])
    event = dict(src=p["src"], dst=p["dst"], raw=p["raw"], body=body)
    return P["tests"]("strict" if strict else "before")(p["c"], event, {})


def normalized(p):
    # Closed teaching example, one unbranched edge per hop. No fees, optional fields or fallback.
    if type(p) is not dict or set(p) != {"c","data","src","dst","raw","out"}:
        raise ValueError
    c, data = p["c"], p["data"]
    if (type(c) is not SimpleNamespace or set(vars(c)) != {"mint","pair","dex_id","quote_mint"}
            or c.dex_id != "pumpswap" or c.quote_mint not in (USDC,SOL)
            or not all(P["address"](k) for k in (c.mint,c.pair))
            or len({USDC,SOL,c.mint,c.pair}) != 4
            or (p["src"], p["dst"]) not in ((c.mint,USDC),(USDC,c.mint))
            or type(data) is not dict or set(data) != BODY
            or any(type(p[k]) is not int or not 0 < p[k] < 2**64 for k in ("raw","out"))
            or data["outAmount"] != str(p["out"])):
        raise ValueError
    steps = data["routePlan"]
    if type(steps) is not list or len(steps) != (2 if c.quote_mint == SOL else 1):
        raise ValueError
    for step in steps:
        if (type(step) is not dict or set(step) != {"percent","swapInfo"}
                or type(step["percent"]) is not int or step["percent"] != 100
                or type(step["swapInfo"]) is not dict or set(step["swapInfo"]) != INF):
            raise ValueError
    clone = deepcopy(p)
    for step in clone["data"]["routePlan"]:
        step["bps"] = 10000
    return clone


def challenge(p):
    try:
        clone = normalized(p)
        if parse(clone) == parse(clone, True):
            return "equivalent"
    except ERRORS:
        pass
    return "hold"


def check():
    summary = {}
    for kind in ("direct","bridge"):
        minima = []
        for side in ("buy","sale"):
            p = fixture(side,kind)
            before = deepcopy(p)
            try:
                parse(p)
            except KeyError as err:
                assert err.args == ("bps",)
            else:
                raise AssertionError("legacy key expectation changed")
            assert challenge(p) == "equivalent" and p == before
            canonical = normalized(p)
            assert challenge(canonical) == "hold"  # Outside the experiment, valid in production.
            minima.append(parse(canonical))
        assert minima == [992600,486374]
        assert minima[0] == fixture("sale",kind)["raw"]
        summary[kind] = dict(missing_bps_held=2, normalized_comparisons=2, exact_reverse=True)
    return dict(examples=summary, verified_provider_shape=False, active_change=False, calls=0)


def pair_control():
    # Use original, complete bps-bearing synthetic controls for monetary review.
    # Never send a diagnostic recovery or inferred weight to the next stage.
    t = F["fixture"]()
    a = t["candidates"][0]
    c = SimpleNamespace(mint=a["mint"], pair=a["pool"], dex_id="pumpswap", quote_mint=SOL)
    b, s = t["events"][:2]
    legs = [json.loads(e["body"]) for e in (b,s)]
    for version in ("before", "strict"):
        parse_leg, labels = P["tests"](version), {}
        units = parse_leg(c,b,labels)
        assert units == s["raw"] == a["tokens"]
        back = parse_leg(c,s,labels)
        assert back == a["back"]
    assert b["slip_bps"] == s["slip_bps"] == legs[0]["slippageBps"] == legs[1]["slippageBps"] == 74
    assert legs[0]["priceImpact"] == legs[1]["priceImpact"] == .25
    return dict(entry_quote_raw=b["raw"], tokens_quote_raw=units, reverse_input_raw=s["raw"],
                return_quote_raw=back, impact_pct=str(legs[0]["priceImpact"]),
                requested_bps=b["slip_bps"], reported_bps=legs[0]["slippageBps"],
                synthetic=True, live_authority=False, verified_trades=0)
