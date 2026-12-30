"""Offline caller comparison. Evaluate only pinned local predicates on invented records."""

import ast
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace as NS

HERE = Path(__file__).resolve().parent
OLD, NEW = (HERE.parents[i] / "operator" / "trial02" for i in (3, 2))
PINS = {
    "data/market_checks.py": ("776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635",
                              "3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76"),
    "core/pipeline.py": ("bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1",
                         "ee62dfeae4c93f650512806f03a84eaa80d248c1022911dfbbbada5528c55090"),
    "data/entry_quotes.py": ("2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
                             "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107"),
}


def need(value, reason):
    if not value:
        raise ValueError(reason)


def read(root, key):
    path = root / key
    need(path.resolve() == path, key)
    raw = path.read_bytes()
    if key in PINS:
        need(sha256(raw).hexdigest() == PINS[key][int(root == NEW)], key)
    return raw


def func(root, key, name):
    node, = [n for n in ast.walk(ast.parse(read(root, key))) if
             isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    return node


def execute(nodes, **env):
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "lab predicates", "exec"), env)
    return env


def complete(job):
    try:
        job.send(None)
    except StopIteration as done:
        return done.value
    raise ValueError("unexpected asynchronous work")


@dataclass(frozen=True)
class Token:
    source: str = "live"
    mint: str = "coin"
    pair: str = "pool"
    quote_mint: str = "USDC"
    token_program: str = "legacy"
    dex_id: str = "pumpswap"
    mint_check: str = "verified"
    mint_decimals: int = 0
    price: float = .8
    observed_at: int = 999
    quote_check: str = ""
    quote_status: str = ""
    quote_full: bool = False


def screen(root, active, plan=True, inputs=False, rate=Decimal(".9999")):
    calls = []

    async def gather(*jobs):
        return [await job for job in jobs]

    async def mints(_, candidates, **options):
        calls.append(["mint", bool(options)])
        if options:
            options["_inputs"].update(mint=(1000, 100, 0, 0))
        return candidates, "verified", 2000

    async def marks(_, names, **options):
        calls.append(["marks", bool(options)])
        if options:
            options["_inputs"].update(price=(1000, 100, 0, 0), raw=rate)
        return {"coin": (.8, 2000), "USDC": (float(rate), 2001)}

    async def round_trip(_, name):
        calls.append(["indicative", False])
        return {"quoted_return_usdc": .49}

    node = func(root, "data/market_checks.py", "screen")
    extra = {}
    if inputs:
        data = read(NEW, "data/reference_rate.py")
        need(sha256(data).hexdigest() == "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
             "reference proof")
        # Supply the staged, standard-library-only proof functions directly.
        raw = {}
        exec(compile(data, "staged proof", "exec"), raw)
        extra = {"Stamp": raw["Stamp"], "capture": raw["capture"]}
        branch, = [n for n in ast.walk(node) if isinstance(n, ast.If)
                   and any(isinstance(x, ast.ImportFrom) for x in n.body)]
        need(branch.body[0].module == "data.reference_rate", "proof import")
        branch.body.pop(0)
    fn = execute([node], asyncio=NS(gather=gather), verify_mints=mints, usd_quotes=marks,
                 WSOL="WSOL", USDC="USDC", MIN_ENTRY=.50, replace=replace, time=NS(time=lambda: 1000),
                 round_trip=round_trip, rug_issues=lambda *_: (), **extra)["screen"]
    result = complete(fn(None, [Token()], 7, active, plan, **({"include_inputs": True} if inputs else {})))
    return result, calls


def caller():
    key = "core/pipeline.py"
    old, new = (func(root, key, "_routes") for root in (OLD, NEW))
    need(new.args.kwonlyargs.pop().arg == "reference" and
         ast.literal_eval(new.args.kw_defaults.pop()) is None, "optional argument")
    branch, = [n for n in ast.walk(new) if isinstance(n, ast.Try)
               and any(isinstance(k, ast.If) and ast.unparse(k.test) == "reference is not None"
                       for k in n.body)]
    need(ast.unparse(branch.body[-1]) == "return await check()", "ordinary reader")
    branch.body.pop(-2)
    need(ast.dump(old) == ast.dump(new), "old routing decisions changed")

    # Exercise the real split refusal and its optional public status note.
    env = execute([func(NEW, "data/entry_quotes.py", n)
                   for n in ("capture_split", "_split_code", "_note_split", "_route")],
                  contextmanager=contextmanager, _split_seen=ContextVar("scope", default=None),
                  Candidate=Token, USDC="USDC", WSOL="WSOL", Unavailable=RuntimeError)
    item = dict(bps=10000, candidateSwaps=[{}, {}, {}],
                swapInfo=dict(inputMint="USDC", outputMint="coin"))

    async def reject(_, c, book, **options):
        need(options == {"defer": False}, "unexpected proof on ordinary path")
        try:
            env["_route"](c, {"routePlan": [item]}, "USDC", "coin", 100, 10)
        except RuntimeError as exc:
            need(str(exc) == "unsupported route split", "refusal")
            return replace(c, quote_status="entry " + str(exc))
        raise ValueError("unexpected route")

    stage = func(NEW, key, "process")
    route, = [n for n in stage.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "route"]
    args, = [n for n in stage.body if isinstance(n, ast.FunctionDef) and n.name == "route_args"]
    publish, = [n for n in ast.walk(stage) if isinstance(n, ast.For)
                and ast.unparse(n.iter) == "split_details.items()"]
    outputs = {}
    for label, reference in (("armed", False), ("pending_reference", True)):
        book = dict(connected=True, authorized=True, armed=not reference,
                    pending=reference, reference_only=reference)
        row = dict(quote_coverage=False, reference_only=reference, approved=False,
                   cycle=8, evidence_hash="synthetic")
        view = NS(watching=True, mode="live", _routes=reject, status={"scans": [row]})
        setup = execute([args, route], tokens=[Token()], self=view, book=book, reference_inputs=(),
                        client=None, deferred=set(), split_details={}, capture_split=env["capture_split"])
        result = complete(setup["route"](0))
        row["quote_status"] = result.quote_status
        setup["tokens"][0] = result
        exec(compile(ast.Module(body=[publish], type_ignores=[]), "public status", "exec"), setup)
        outputs[label] = row.get("reference_split", [None])[-1]
    need(outputs == {"armed": None, "pending_reference": "entry_candidate_alternatives3"}, "status only")
    return outputs


def verify():
    identical = ("data/feeds.py", "data/route_preview.py", "agents/trade.py",
                 "agents/proof.py", "live/watch.py")
    need(all(read(OLD, p) == read(NEW, p) for p in identical), "unexpected comparison difference")
    for active in (True, False):
        for plan in (True, False):
            need(screen(OLD, active, plan) == screen(NEW, active, plan), "ordinary screen")
    armed, calls = screen(NEW, True, inputs=True)
    need(armed[2] == (None,) and calls == [["mint", False]], "active public observation")
    normal, calls = screen(NEW, False, inputs=True)
    need(normal[:2] == screen(OLD, False)[0] and normal[2][0].cycle == 8 and
         normal[2][0].observation[6] == 0 and calls == [["mint", True], ["marks", True]],
         "public receipt")
    outside, _ = screen(NEW, False, inputs=True, rate=Decimal("1.005000000000000001"))
    need(outside[:2] == normal[:2] and outside[2] == (None,), "rounded mark is insufficient")
    return dict(unchanged=list(identical), ordinary_screens_matched=4, active_price_mark_calls=0,
                rounded_out_of_band_receipt_refused=True, original_route_branches_unchanged=True,
                ordinary_split_status=caller(), actual_requests=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
