"""Counterexamples for the sealed Order labels. Pure response parsing only."""
from __future__ import annotations
import ast
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from decimal import Decimal, localcontext
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace as Row
from solders.pubkey import Pubkey


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
STUDY = FIXED / "operator/study"
TRIAL = FIXED / "operator/trial02"
PINS = {
    "Research.json": "b3d42a179cbcfc0a405af8da6d061b0c1b8bafde73db5a1c835e2e8682c3314c",
    "Observations.json": "fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3",
    "Detail.json": "a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f",
}


def need(ok, why):
    if not ok:
        raise AssertionError(why)


def pinned(path, digest):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == digest, ("changed input", path.name))
    return raw


def archive():
    study, observations, detail = (json.loads(pinned(STUDY/"one"/key, digest))
                                   for key, digest in PINS.items())
    rows = [(c["position"], row["slot"], row["attempt"])
            for c in observations["cycles"] for row in c["rows"] if row["attempt"] is not None]
    checks = {(d["position"], d["slot"]): d for d in detail["details"]}
    order = {}
    build = []
    for position, slot, entry in rows:
        measured = checks[position, slot]
        need(entry["event"] == "entry_refused" and measured["dispatches"] == 1
             and measured["measures"] is None, "unexpected pair")
        if entry["method"] == "order":
            need(entry["bps"] == 74 and entry["reason"] not in order, "Order row")
            order[entry["reason"]] = entry["amount"]
        else:
            need(entry["method"] == "build" and entry["bps"] == 75, "Build row")
            build.append(entry["reason"])
    need(order == {"entry_route_refused": 750000, "entry_wrong_pool": 750000,
                   "entry_response": 500000, "entry_impact": 750000}
         and build == ["entry_impact"] and len(rows) == detail["statuses"]["entry_200"] == 5,
         "unexpected closed labels")
    need(study["network_retries"] == 0, "different release")
    return study, order, build


def selected(tree, names):
    wanted = set(names.split())
    result = [n for n in tree.body if
              isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in wanted
              or isinstance(n, ast.Assign) and getattr(n.targets[0], "id", None) in wanted]
    need(len(result) == len(wanted), names)
    return result


def execute(nodes, env):
    need(not any(isinstance(child, (ast.Await, ast.Import, ast.ImportFrom, ast.AsyncFunctionDef))
                 for node in nodes for child in ast.walk(node)), "non-local definition")
    exec(compile(ast.Module(nodes, []), "<closed response projection>", "exec"), env)


def parser(study):
    pins = study["pins"]
    manifest = json.loads(pinned(TRIAL.with_suffix(".json"), study["trial"]))
    dispatcher = ast.parse(pinned(FIXED/"routing/control/dispatcher.py", pins["route"]))
    collector = ast.parse(pinned(FIXED/"dataset/field/collector.py", pins["collector"]))
    release = ast.parse(pinned(STUDY/"release.py", study["code"]))
    require_trial = [n for n in release.body if isinstance(n, ast.Assign)
                     and getattr(n.targets[0], "id", "") == "LAB"]
    need(len(require_trial) == 1 and ast.unparse(require_trial[0].value) == "HERE.parent / 'trial02'",
         "different staged parser")
    keys = [str(Pubkey.from_bytes(bytes([i])*32)) for i in range(1, 9)]
    env = dict(Pubkey=Pubkey, ContextVar=ContextVar, contextmanager=contextmanager, Decimal=Decimal,
               localcontext=localcontext, re=re, math=math, USDC=keys[0], WSOL=keys[1])
    for path, names in (
        ("core/models.py", "MAX_SLIPPAGE_PCT"),
        ("agents/proof.py", "impact_text"),
        ("data/market_checks.py", "Unavailable mint_address"),
        ("data/entry_quotes.py", "_DEXES _RAYDIUM _raw _impact _route _BridgeMismatch "
                                 "_reject_split_detour _split_seen capture_split _split_code _note_split"),
    ):
        execute(selected(ast.parse(pinned(TRIAL/path, manifest[path])), names), env)
    need(all(env["mint_address"](k) for k in keys), "invalid synthetic public labels")
    env["_impact_text"] = env["impact_text"]
    execute(selected(collector, "Pair"), env)
    execute(selected(release, "explain need envelope valid_units"), env)
    execute(selected(dispatcher, "_order_measure _match_impacts"), env)
    # Exactly the region after the response and before nominal price checks.
    # No request, retry path, pacing function or transport is projected.
    leg, = [n for n in dispatcher.body if getattr(n, "name", "") == "_leg"]
    start = next(i for i,n in enumerate(leg.body) if isinstance(n, ast.If)
                 and ast.unparse(n.test) == "method == 'Order'")
    end = next(i for i,n in enumerate(leg.body) if isinstance(n, ast.Assign)
               and getattr(n.targets[0], "id", "") == "observed")
    block = leg.body[start:end]
    need(not any(isinstance(n, ast.Await) for stmt in block for n in ast.walk(stmt)), "nonlocal block")
    post = compile(ast.Module(block, []), "<response route and impact>", "exec")

    def read(c, data):
        before = deepcopy(data)
        env["envelope"](data, False)
        raw, nominal, minimum = (env["valid_units"](data[k]) for k in
                                 ("inAmount", "outAmount", "otherAmountThreshold"))
        need(nominal >= minimum and data["inputMint"] == keys[0] and data["outputMint"] == c.mint
             and type(data["slippageBps"]) is int and data["slippageBps"] == 74, "invalid envelope")
        args = dict(env, method="Order", data=data, src=keys[0], dst=c.mint,
                    c=c, raw=raw)
        status = None
        with env["capture_split"]() as codes:
            try:
                exec(post, args)
            except env["Unavailable"] as exc:
                status = "entry " + str(exc)
        need(data == before, "parser changed input")
        code = env["explain"](status, codes) if status else "route_pass"
        return code, tuple(codes)
    return keys, read


def check():
    study, order, build = archive()
    (usd, base, mint, pool, ray, clmm, other, wrong), read = parser(study)
    direct = Row(mint=mint, pair=pool, dex_id="pumpswap", quote_mint=usd)
    bridged = Row(mint=mint, pair=pool, dex_id="pumpswap", quote_mint=base)
    count = Counter()

    def step(src=usd, dst=mint, amount=750000, bps=10000, venue="Pump.fun Amm", key=pool, **extra):
        info = dict(inputMint=src, outputMint=dst, ammKey=key, label=venue,
                    inAmount=str(amount), outAmount=str(amount))
        return dict(swapInfo=info, bps=bps, **extra)

    def packet(steps, amount=750000, **extra):
        return dict(inputMint=usd, outputMint=mint, inAmount=str(amount), outAmount=str(amount),
                    otherAmountThreshold=str(amount*9926//10000), slippageBps=74,
                    priceImpactPct="0.001", swapMode="ExactIn", router="metis", routePlan=steps) | extra

    def test(group, c, data, expected, captured=False):
        code, codes = read(c, data)
        need(code == expected and codes == ((expected,) if captured else ()),
             (group, expected, code, codes))
        if expected in order:
            need(int(data["inAmount"]) == order[expected], "not the original size")
        count[group] += 1

    left = step(usd, base, 375000, 5000, "Raydium", ray)
    right = step(usd, base, 375000, 5000, "Raydium CLMM", clmm)
    audited = step(base)
    for one in (step(), step(candidateSwaps=None), step(candidateSwaps=[])):
        test("direct_controls", direct, packet([one]), "route_pass")
    test("multi_venue_bridge", bridged, packet([left, right, audited]), "route_pass")
    # Repeated labels, unverified objects, and distinct venue names all
    # produce the same length-only code. None establishes executable venues.
    alternatives = [{}, {}, {}]
    for choices in (alternatives, [{"label": "A"}]*3,
                    [{"label": v} for v in ("A", "B", "C")]):
        test("dynamic", direct, packet([step(candidateSwaps=choices)]),
             "entry_candidate_alternatives3", True)
    test("dynamic", bridged, packet([left | dict(candidateSwaps=alternatives), right, audited]),
         "entry_bridge_alternatives3", True)
    test("dynamic", bridged, packet([left, right, audited | dict(candidateSwaps=[{}])]),
         "entry_candidate_alternatives_other", True)
    for bps, choices, code in ((0, [], "bad_bps"), (10001, [], "bad_bps"),
                               (True, [], "malformed"), (10000, {}, "malformed"),
                               (0, alternatives, "both3"), (0, [{}], "both_other")):
        test("invalid_step", direct, packet([step(bps=bps, candidateSwaps=choices)]),
             "entry_candidate_"+code, True)

    # Four equal-size non-dynamic explanations. The second audited portion
    # is rejected even when its venue and exact pool are unchanged.
    examples = {
        "entry_route_refused": packet([step(bps=9999)]),
        "entry_wrong_pool": packet([step(amount=375000, bps=5000), step(amount=375000, bps=5000)]),
        "entry_response": packet([step(usd, other, 500000), step(other, mint, 500000)], 500000),
        "entry_impact": packet([step()], priceImpactPct="0.015"),
    }
    for code, payload in examples.items():
        test("without_alternatives", direct, payload, code)

    # A prior validation failure can conceal an unvisited alternative list.
    # These are possible examples, not reconstructions of the missing bodies.
    hidden = step(candidateSwaps=alternatives)
    masks = {
        "entry_route_refused": packet([hidden], router="unsupported"),
        "entry_wrong_pool": packet([step(key=wrong), hidden]),
        "entry_response": packet([step(usd, other, 500000),
                                  step(other, mint, 500000, candidateSwaps=alternatives)], 500000),
        "entry_impact": packet([hidden], priceImpactPct="0.01000000000000000001"),
    }
    for code, payload in masks.items():
        test("unvisited_alternatives", direct, payload, code)
    need(examples.keys() == masks.keys() == order.keys(), "incomplete Order comparison")
    return dict(study_orders=len(order), study_builds=len(build), observed_explicit_split_rejections=0,
                order_labels_requiring_alternatives=0, parser_examples=dict(count),
                observed_routes_reconstructed=0, requests=0, retries=0)


if __name__ == "__main__":
    print(check())
