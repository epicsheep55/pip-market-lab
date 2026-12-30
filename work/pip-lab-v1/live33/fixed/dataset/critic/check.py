"""Execute isolated trial routing functions with an inert supplier and virtual clock."""
from __future__ import annotations
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

ROOT = Path(__file__).resolve().parents[3]
ENTRY = ROOT / "operator/trial02/data/entry_quotes.py"
DETAIL = ROOT / "field/routing/split_detail.py"


def need(test, why):
    if not test:
        raise AssertionError(why)


class Context:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class Refusal(Exception):
    pass


def run(code, scenario, detail):
    seen = Box(at=1000, checks=0, calls=0, accepted=0, splits=[])

    async def sleep(seconds):
        seen.at += seconds

    def eligible(candidate, at):
        seen.checks += 1
        # Calls 1, 2, 3, 4 correspond to preflight, entry, exit, final review.
        return seen.checks != {"before_exit": 3, "after_exit": 4}.get(scenario)

    def measure(data, *args, **kwargs):
        # Stand-in for an already validated value. No provider or decoder used.
        seen.accepted += 1
        return int(data["outAmount"]), 0.0

    async def supply(client, method, endpoint, **kwargs):
        seen.calls += 1
        need(endpoint == "synthetic-build" and seen.calls <= 2, "unexpected endpoint")
        src, dst, raw = kwargs["params"]
        info = dict(inputMint=src, outputMint=dst, inAmount=str(raw), outAmount=str(raw),
                    ammKey="fictional", label="Pump.fun Amm")
        step = dict(swapInfo=info, bps=10000)
        if scenario == "bad_basis" or (scenario == "exit_basis" and seen.calls == 2):
            step["bps"] = None
        if scenario == "alternatives":
            step["candidateSwaps"] = [{}]
        return dict(outAmount=str(raw), routePlan=[step])

    client = type("Inert", (), dict(params={}, auth=None, headers={},
                   build_request=lambda *_: Box(headers={})))()
    preview = Box(BUILD="synthetic-build", eligible=eligible, priced=lambda *_: True,
                  placeholder=lambda: "stub", params=lambda _, *args: args,
                  measure=measure, ImpactLimit=type("Limit", (Exception,), {}))
    env = dict(time=Box(time=lambda: seen.at, monotonic=lambda: seen.at),
               asyncio=Box(timeout=lambda _: Context(), sleep=sleep), Decimal=Decimal,
               _PACING={}, _COOL={}, _GAP=2.1, _BATCH_SECONDS=20, _request=supply,
               _Pace=lambda: Box(lock=Context(), due=0), Unavailable=Refusal,
               Plan=Box, route_preview=preview, MAX_ENTRY=0.82, MAX_SLIPPAGE_PCT=1,
               mint_address=lambda _: True, TOKEN_PROGRAM="token", TOKEN_2022="other",
               USDC="unit", WSOL="bridge", _DEXES={"pumpswap": ("Pump.fun Amm",)},
               replace=lambda obj, **edits: Box(**(vars(obj) | edits)))
    exec(code, env)
    original = env["_route"]

    def route(candidate, data, *args):
        try:
            return original(candidate, data, *args)
        except Refusal as exc:
            if str(exc) == "unsupported route split":
                seen.splits.append((seen.calls, detail(data["routePlan"][0])))
            raise

    env["_route"] = route
    sample = Box(mint="asset", pair="fictional", source="live", token_program="token",
                 dex_id="pumpswap", quote_mint="unit")
    task = env["enrich_quotes"](client, sample, Box(amount=.5), preview=True, usdc=1)
    try:
        task.send(None)
    except StopIteration as done:
        outcome = done.value
    else:
        raise AssertionError("unexpected suspension")
    if scenario != "control":
        need(not outcome.quote_full and all(getattr(outcome, name) is None for name in
            ("quote_at", "exit_quote_at", "entry_quote_raw", "tokens_quote_raw", "return_quote_raw")),
            "partial quote survived")
    return outcome.quote_status, seen.calls, seen.accepted, seen.splits


def check():
    source = ENTRY.read_bytes()
    need(sha256(source).hexdigest() == "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
         "trial source pin")
    need(sha256(DETAIL.read_bytes()).hexdigest() == "d1c380a1ffc7434573cc3232632973e1076b2a9244eeda525badf262757863ca",
         "predicate helper pin")
    detail = runpy.run_path(str(DETAIL))["split_detail"]
    names = {"_raw", "_route", "_leg", "clear_quote", "enrich_quotes"}
    defs = [n for n in ast.parse(source).body if getattr(n, "name", "") in names]
    need(len(defs) == len(names), "source definitions")
    code = compile(ast.Module(defs, type_ignores=[]), "<isolated trial>", "exec")
    cases = ("control", "before_exit", "after_exit", "bad_basis", "alternatives", "exit_basis")
    result = {name: run(code, name, detail) for name in cases}
    need(result["control"] == ("verified", 2, 2, []), "inert control")
    x, y = result["before_exit"], result["after_exit"]
    need(x[0] == y[0] == "exit expired market evidence" and x[1:] == (1, 1, [])
         and y[1:] == (2, 2, []), "pre- and post-exit collision")
    for name, leg, reason in (("bad_basis", 1, "bps_null"), ("alternatives", 1, "candidates_present"),
                              ("exit_basis", 2, "bps_null")):
        label = ("entry" if leg == 1 else "exit") + " unsupported route split"
        need(result[name] == (label, leg, leg - 1, [(leg, reason)]), "split misattribution")
    return {"synthetic_cases": len(cases), "same_expiry_label_supplier_starts": [1, 2],
            "split_predicates_same_label": 2, "split_legs_checked": 2,
            "failed_pairs_cleared": 5, "external_requests": 0, "fresh_sales": 0}


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))

