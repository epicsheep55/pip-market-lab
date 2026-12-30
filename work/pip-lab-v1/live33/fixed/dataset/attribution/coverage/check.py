"""Differential of synthetic edge failures. No scanner modules or transport."""

from __future__ import annotations
import ast
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

LIVE = Path(__file__).resolve().parents[4]
SPLIT = "unsupported route split"
EXTRA = "unsupported intermediate asset"
PARTIAL = "partial or inconsistent route"


class Refusal(Exception):
    pass


def need(ok, message):
    if not ok:
        raise ValueError(message)


def reader(observe=None):
    raw = (LIVE / "operator/trial02/data/entry_quotes.py").read_bytes()
    need(sha256(raw).hexdigest() == "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
         "reader changed")
    tree = ast.parse(raw)
    tree.body = [n for n in tree.body if getattr(n, "name", "") in
                 ("_route", "_raw", "_BridgeMismatch", "_reject_split_detour") or
                 (isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in ("_DEXES", "_RAYDIUM"))]
    need(len(tree.body) == 6 and not any(isinstance(n, (ast.Await, ast.Import, ast.ImportFrom))
                                        for n in ast.walk(tree)), "unsafe source selection")
    if observe:
        branch, = [n for n in ast.walk(tree) if isinstance(n, ast.If) and n.lineno == 207]
        need(ast.literal_eval(branch.body[0].exc.args[0]) == SPLIT, "wrong hook")
        branch.body.insert(0, ast.parse("_note_split(step, audited, src == USDC if type(src) is str else None)").body[0])
    scope = dict(USDC="C", WSOL="S", Unavailable=Refusal, _note_split=observe,
                 mint_address=lambda s: s in ("B", "X", "Y", "Z"))
    exec(compile(tree, "<isolated route predicates>", "exec"), scope)
    return scope["_route"]


def step(a, b, pool="P", **extra):
    return dict(swapInfo=dict(inputMint=a, outputMint=b, inAmount="10", outAmount="10",
                              ammKey=pool, label="Pump.fun Amm" if pool == "P" else "Raydium CLMM"),
                **({"bps": 10000} | extra))


def cases():
    for side, a, b in (("entry", "C", "T"), ("exit", "T", "C")):
        # Which hop is audited depends on edge endpoints, not the pool claimed
        # in malformed input or the position of the step in the itinerary.
        def path():
            return [step(a, "S", "B" if a == "C" else "P"), step("S", b, "P" if b == "T" else "B")]
        plain = path()
        yield side, "clean", plain, {}, "ok", None
        for index in (0, 1):
            audited = (a == "T") == (index == 0)
            for value, alternatives, cause in (
                (None, 3, "malformed"), (False, 3, "malformed"), (10000.0, 1, "malformed"),
                (0, 0, "bad_bps"), (10001, 0, "bad_bps"), (-1, 3, "both3"),
                (10001, 4, "both_other"), (10000, 1, "alternatives_other"),
                (10000, 3, "alternatives3"), (10000, 4, "alternatives_other")):
                p = path()
                p[index].update(bps=value, candidateSwaps=[None] * alternatives)
                # Attribution must survive a wrong pool which is tested later.
                p[index]["swapInfo"]["ammKey"] = "B" if audited else "P"
                yield side, "simultaneous", p, {}, SPLIT, (cause, audited)
            p = path()
            p[index]["candidateSwaps"] = {}
            yield side, "alternatives_type", p, {}, SPLIT, ("malformed", audited)
            p[index]["bps"] = 0
            yield side, "two_bad_types", p, {}, SPLIT, ("malformed", audited)
        p = path()
        p[0].update(bps=0)
        p[1].update(candidateSwaps=[{}])
        yield side, "two_faulty_hops", p, {}, SPLIT, ("bad_bps", a == "T")
        yield side, "fee_first", p, {"feeBps": -1}, "invalid platform fee", None
        for key in ("inputMint", "outputMint"):
            broken = deepcopy(p)
            del broken[1]["swapInfo"][key]
            yield side, "later_shape_masks", broken, {}, "malformed", None
        p = path()
        p[0]["bps"] = 9999
        p[1]["bps"] = 0
        yield side, "prior_totals_mask", p, {}, PARTIAL, None
        del p[1]["bps"]
        yield side, "next_bps_lookup_first", p, {}, "malformed", None
        p = path()
        p[1].update(candidateSwaps=[{}])
        p[1]["swapInfo"].update(inputMint=b, outputMint="S")
        yield side, "wrong_edge", p, {}, PARTIAL, None
        yield side, "empty", [], {}, "missing or unsupported route", None
        yield side, "extra_asset", [step(a, "X", bps=0)], {}, EXTRA, None
        yield side, "unknown_hop", [None], {}, "malformed", None
        detour = [step("C", "S", "B", bps=None), step("C", "X", "Y"),
                  step("X", "S", "Z"), step("S", "T")]
        yield side, "detour_mask", detour, {}, EXTRA, None


def outcome(fn, side, steps, extra):
    candidate = SimpleNamespace(mint="T", pair="P", quote_mint="S", dex_id="pumpswap")
    src, dst = ("C", "T") if side == "entry" else ("T", "C")
    try:
        fn(candidate, dict(routePlan=steps, **extra), src, dst, 10, 10)
    except Refusal as exc:
        return str(exc)
    except (TypeError, KeyError, IndexError, AttributeError):
        return "malformed"
    return "ok"


def differential(helper):
    original = reader()
    calls = []
    def hook(step, audited, entry):
        calls.append(1)
        helper["_note_split"](step, audited, entry)
    instrumented = reader(hook)
    counts = Counter()
    for side, name, steps, extra, expected, detail in cases():
        calls.clear()
        initial = deepcopy(steps)
        before = outcome(original, side, steps, extra)
        with helper["capture_split"]() as observed:
            need(observed == [], "previous result leaked")
            after = outcome(instrumented, side, steps, extra)
        need(before == expected == after and initial == steps, "changed decision " + side + "/" + name)
        code = [] if not detail else [side + ("_candidate_" if detail[1] else "_bridge_") + detail[0]]
        need(observed == code and len(calls) == len(code), "attribution " + side + "/" + name)
        counts[side] += 1
        counts["preserved"] += 1
        counts["split" if detail else "other"] += 1
        if detail:
            counts["audited" if detail[1] else "bridge"] += 1
        if name in ("later_shape_masks", "detour_mask", "prior_totals_mask", "fee_first", "wrong_edge"):
            counts["masked"] += 1
    return dict(sorted(counts.items()))


def check():
    helper = run_path(str(Path(__file__).resolve().parent.parent / "cause.py"))
    totals = differential(helper)
    direct = helper["_split_code"]
    # Orientations must never be inferred from the truthiness of another type.
    for step_arg, hop, direction in (
            (None, True, True), ({}, True, True), ({"bps": 10000}, True, True),
            ({"bps": 10000, "candidateSwaps": []}, True, True),
            ({"bps": 0}, None, True), ({"bps": 0}, 1, True), ({"bps": 0}, True, 1),
            ({"bps": 0}, True, None)):
        unknown = "entry_candidate_unknown" if hop is True and direction is True else "unknown"
        need(direct(step_arg, hop, direction) == unknown, "unguarded direct attribution")
        totals["unknown_controls"] = totals.get("unknown_controls", 0) + 1
    # Force a refusal to unwind the entire context. The code remains bound to
    # this attempt and a subsequent clean observation must start empty.
    observed_route = reader(helper["_note_split"])
    candidate = SimpleNamespace(mint="T", pair="P", quote_mint="C", dex_id="pumpswap")
    plan = [step("C", "T", bps=0, candidateSwaps=[None] * 3)]
    try:
        with helper["capture_split"]() as failed:
            observed_route(candidate, dict(routePlan=plan), "C", "T", 10, 10)
    except Refusal as err:
        need(str(err) == SPLIT and failed == ["entry_candidate_both3"], "failed context")
    else:
        raise AssertionError("expected refusal")
    helper["_note_split"](plan[0], True, False)
    with helper["capture_split"]() as clean:
        observed_route(candidate, dict(routePlan=[step("T", "C")]), "T", "C", 10, 10)
    need(clean == [], "residual attribution")
    totals["empty_after_refusal"] = 1
    totals["propagated_refusal"] = 1
    return totals


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
