"""Check a local split diagnostic against exactly the same route without it."""
from __future__ import annotations
import ast
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[1] / "operator/trial02/data/entry_quotes.py"
PIN = "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"
OMIT = object()


class Refusal(Exception):
    pass


def need(ok, detail):
    if not ok:
        raise AssertionError(detail)


def projection(instrument=False):
    src = TRIAL.read_bytes()
    need(sha256(src).hexdigest() == PIN, "unrecognized source")
    body = [n for n in ast.parse(src).body if
            getattr(n, "name", "") in {"_BridgeMismatch", "_route", "_raw", "_reject_split_detour"}
            or (isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) in ("_RAYDIUM", "_DEXES"))]
    program = ast.Module(body, [])
    need(not any(isinstance(x, (ast.Import, ast.ImportFrom, ast.Await)) for x in ast.walk(program)),
         "non-local dependency")
    if instrument:
        target, = [node for node in ast.walk(program) if isinstance(node, ast.If)
                   and len(node.body) == 1 and isinstance(node.body[0], ast.Raise)
                   and "unsupported route split" in ast.unparse(node.body[0])]
        # Observe only the existing refusal. Keep the raise and guard untouched.
        target.body.insert(0, ast.parse("events.append((audited, split_detail(step)))").body[0])
    env = dict(USDC="C", WSOL="S", mint_address=lambda x: x in ("B", "B2"),
               events=[], Unavailable=Refusal,
               split_detail=run_path(str(HERE / "split_detail.py"))["split_detail"])
    exec(compile(program, "<isolated trial02 route>", "exec"), env)
    return env


def leg(a, b, debit, credit, pool):
    label = "Pump.fun Amm" if pool == "P" else "Raydium"
    return dict(bps=10000, swapInfo=dict(inputMint=a, outputMint=b, inAmount=str(debit),
                                        outAmount=str(credit), ammKey=pool, label=label))


def check():
    old, new = projection(), projection(True)
    mapping = run_path(str(HERE / "barriers/split.py"))["cause"]
    aliases = dict(bps_null="bps_type", bps_type="bps_type", bps_nonpositive="bps_range",
                   bps_over_max="bps_range", candidates_type="candidate_swaps",
                   candidates_present="candidate_swaps")
    cases = counts = 0
    causes = Counter()
    bps_values = (OMIT, None, True, False, 10000.0, Decimal("10000"), "10000", {},
                  -1, 0, 1, 5000, 9999, 10000, 10001)
    extras = (OMIT, None, [], [None], [{}], {}, False, "opaque", 0)
    for reverse, kind, bps, extra in product((False, True), ("direct", "token", "bridge"),
                                             bps_values, extras):
        a, b, debit, credit = (("T", "C", 992600, 490000) if reverse
                                else ("C", "T", 500000, 1000000))
        quote = "C" if kind == "direct" else "S"
        c = SimpleNamespace(mint="T", pair="P", quote_mint=quote, dex_id="pumpswap")
        if quote == "C":
            steps = [leg(a, b, debit, credit, "P")]
        else:
            steps = [leg(a, "S", debit, 4000, "P" if reverse else "B"),
                     leg("S", b, 4000, credit, "B" if reverse else "P")]
        step = next(s for s in steps if (s["swapInfo"]["ammKey"] == "B") == (kind == "bridge"))
        if bps is OMIT:
            del step["bps"]
        else:
            step["bps"] = bps
        if extra is not OMIT:
            step["candidateSwaps"] = extra
        before = deepcopy(steps)
        outcomes = []
        for env in (old, new):
            env["events"].clear()
            try:
                env["_route"](c, {"routePlan":steps}, a, b, debit, credit)
            except Refusal as exc:
                outcomes.append(str(exc))
            except KeyError:
                outcomes.append("missing field")
            else:
                outcomes.append("shape accepted")
            need(steps == before, "payload changed")

        cases += 1
        need(outcomes[0] == outcomes[1], "refusal changed")
        split = outcomes[0] == "unsupported route split"
        need(len(new["events"]) == int(split), "misattributed refusal")
        if split:
            audited, cause = new["events"][0]
            need(audited == (kind != "bridge") and aliases[cause] == mapping(step),
                 "wrong side or predicate")
            causes[cause] += 1
        elif outcomes[0] == "shape accepted":
            counts += 1
    need(set(causes) == set(aliases), "untested reason")
    return dict(cases=cases, preserved=cases, shape_accepted=counts,
                split_refusals=sum(causes.values()), synthetic_causes=dict(causes))


if __name__ == "__main__":
    print(check())
