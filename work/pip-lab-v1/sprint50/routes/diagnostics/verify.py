"""Offline comparison of typed refusal causes and route stage, Python 3.12."""
from __future__ import annotations

import ast
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Use Python 3.12 -B -I -S")

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2] / "live33/fixed"
PINS = {
    "operator/trial02/data/entry_quotes.py": "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107",
    "operator/trial02/data/market_checks.py": "3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76",
    "operator/trial02/agents/proof.py": "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b",
    "operator/trial02/core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "operator/study/release.py": "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
    "routing/control/dispatcher.py": "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
    "execution/closed/detail.py": "16f3d71bf31841c177c055231e52dc2e04559a371b2641831a6bcccb4c4e7b5a",
    "dataset/field/collector.py": "205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e",
    "operator/study/Seals.json": "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8",
}


def pinned(name, digest):
    body = (FIXED / name).read_bytes()
    assert sha256(body).hexdigest() == digest, name
    return body


sources = {Path(p).stem: pinned(p, h) for p, h in PINS.items()}
seals = json.loads(sources["Seals"])
assert len(seals) == 6
archive = {n: json.loads(pinned("operator/study/one/" + n, h)) for n, h in seals.items()}
meta = archive["Research.json"]
assert meta["code"] == PINS["operator/study/release.py"]
assert meta["pins"]["route"] == PINS["routing/control/dispatcher.py"]
assert meta["pins"]["collector"] == PINS["dataset/field/collector.py"]
attempts = [(c["position"], r["slot"], r["attempt"]) for c in archive["Observations.json"]["cycles"]
            for r in c["rows"] if r["attempt"]]
assert len(attempts) == 5
reference = [(p, s, a) for p, s, a in attempts if a["method"] == "order"
             and a["amount"] == 500000 and a["bps"] == 74]
assert len(reference) == 1
position, slot, original = reference[0]
assert (position, slot, original["reason"], original["event"]) == (4, 3, "entry_response", "entry_refused")
detail = archive["Detail.json"]
record, = [r for r in detail["details"] if (r["position"], r["slot"]) == (position, slot)]
assert record["dispatches"] == 1 and record["measures"] is None
assert detail["counts"].get("sale", 0) == 0


class Unavailable(Exception):
    pass


def subset(name, body, env):
    exec(compile(ast.Module(body=body, type_ignores=[]), name, "exec"), env)


trees = {k: ast.parse(v) for k, v in sources.items() if k != "Seals"}
env = dict(Unavailable=Unavailable, USDC="U", WSOL="W", re=re, Decimal=Decimal, localcontext=localcontext)
for key, names in (("models", {"MAX_SLIPPAGE_PCT"}), ("entry_quotes", {"_RAYDIUM", "_DEXES", "_SLIP"}),
                   ("collector", {"REASONS"})):
    picked = [n for n in ast.walk(trees[key]) if isinstance(n, ast.Assign)
              and isinstance(n.targets[0], ast.Name) and n.targets[0].id in names]
    assert len(picked) == len(names)
    subset(key, sorted(picked, key=lambda n: n.lineno), env)
assert (env["MAX_SLIPPAGE_PCT"], env["_SLIP"]) == (1.0, 74)
env["Pair"] = SimpleNamespace(REASONS=env["REASONS"])
for key, names in (("proof", {"impact_text"}), ("entry_quotes", {"_raw", "_impact", "_route"}),
                   ("dispatcher", {"_order_measure", "_match_impacts"}), ("release", {"explain"})):
    picked = [n for n in trees[key].body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(picked) == len(names)
    subset(key, picked, env)
env["_impact_text"] = env["impact_text"]
route = env["_route"]
guards = [n for n in ast.walk(trees["market_checks"]) if isinstance(n, ast.If) and n.lineno == 100]
leg, = [n for n in trees["dispatcher"].body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_leg"]
tail = [n for n in leg.body if 152 <= n.lineno <= 156]
assert len(guards) == 1 and [n.lineno for n in tail] == [152, 153, 155]
proposal = {}
subset("detail", trees["detail"].body, proposal)
candidate = SimpleNamespace(mint="T", pair="P", dex_id="pumpswap", quote_mint="U")


def probe(packet, observe):
    stage = "before_route"

    def marked(*args):
        nonlocal stage
        try:
            route(*args)
        except Unavailable:
            stage = "route_refused"
            raise
        stage = "route_passed"

    env["_route"] = marked if observe else route
    env["data"] = packet
    try:
        subset("market_checks", guards, env)
        minimum, impact = env["_order_measure"](candidate, packet, "U", "T", 500000)
        assert minimum == 992600
        env["impact"] = impact
        subset("dispatcher", tail, env)
        return "through_impact", None, stage
    except Unavailable as exc:
        code = env["explain"]("entry " + str(exc), [])
        trace = exc.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        origin = (trace.tb_frame.f_code.co_filename, trace.tb_lineno)
        precise = None
        if origin == ("entry_quotes", 114):
            precise = proposal["detail"](proposal["Cause"].PRECISE_LIMIT, "entry", code)
            assert precise == "exact_decimal_impact_limit"
        return code, precise, stage


def packet(kind="direct", **fields):
    step = {"inputMint": "U", "outputMint": "T", "inAmount": "500000",
            "outAmount": "1000000", "ammKey": "P", "label": "Pump.fun Amm"}
    if kind == "wrong_pool":
        step["ammKey"] = "Q"
    if kind == "extra_asset":
        step["outputMint"] = "X"
    if kind == "bad_flow":
        step["inAmount"] = "499999"
    data = dict(router="metis", swapMode="ExactIn", inputMint="U", outputMint="T",
                inAmount="500000", outAmount="1000000", otherAmountThreshold="992600",
                slippageBps=74, routePlan=[dict(swapInfo=step, bps=10000)])
    data.update(fields)
    return data


over = Decimal("1.00000000000000001")
ratio = "0.0100000000000000001"
assert over == Decimal(ratio) * 100 > 1 and float(over) == 1
cases = [
    ("primary_over", packet(priceImpact=over), "entry_impact", "before_route"),
    ("mirror_over", packet(priceImpact=1, priceImpactPct=ratio), "entry_impact", "route_passed"),
    ("ratio_only_over", packet(priceImpactPct=ratio), "entry_impact", "before_route"),
    ("wrong_pool_primary_over", packet("wrong_pool", priceImpact=over), "entry_impact", "before_route"),
    ("wrong_pool_mirror_over", packet("wrong_pool", priceImpact=1, priceImpactPct=ratio), "entry_wrong_pool", "route_refused"),
    ("wrong_pool_ordinary_over", packet("wrong_pool", priceImpact=Decimal("1.01")), "entry_wrong_pool", "route_refused"),
    ("ordinary_over", packet(priceImpact=Decimal("1.01")), "entry_impact", "route_passed"),
    ("missing", packet(), "entry_impact_unknown", "before_route"),
    ("conflict", packet(priceImpact=1, priceImpactPct="0.005"), "entry_impact_unknown", "route_passed"),
    ("nonobject", [], "entry_response", "before_route"),
    ("extra_asset", packet("extra_asset", priceImpact=1), "entry_response", "route_refused"),
    ("bad_router", packet(router="other", priceImpact=1), "entry_route_refused", "before_route"),
    ("bad_flow", packet("bad_flow", priceImpact=1), "entry_route_refused", "route_refused"),
    ("boundary", packet(priceImpact=-1, priceImpactPct="-0.01"), "through_impact", "route_passed"),
]
rows = []
for case, data, expected, expected_stage in cases:
    plain = probe(data, False)
    code, tag, stage = probe(data, True)
    assert (code, tag) == plain[:2] and (code, stage) == (expected, expected_stage), case
    rows.append(dict(case=case, legacy=code, route_stage=stage, precise_tag=tag))
assert {r["route_stage"] for r in rows if r["precise_tag"]} == {"before_route", "route_passed"}
result = dict(original_reference=dict(position=position, slot=slot, **original, reverse_requests=0),
              synthetic_only=rows, original_outcome_matches=len(rows), new_prices=0,
              verifier_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
output = HERE / "Result.json"
if sys.argv[1:] == ["record"]:
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2) + "\n")
else:
    assert sys.argv[1:] == [] and json.loads(output.read_text(encoding="utf-8")) == result
print(f"{len(rows)} control outcomes preserved, 6 sealed files checked, 0 new prices.")
