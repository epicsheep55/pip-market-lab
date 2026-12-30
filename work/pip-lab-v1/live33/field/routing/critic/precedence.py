"""Which single or conflicting defects can produce a split refusal in trial02?"""
from __future__ import annotations

import ast
from collections import Counter
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace


class Refused(Exception):
    pass


def check():
    path = Path(__file__).resolve().parents[3] / "operator/trial02/data/entry_quotes.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in {"_raw", "_route"}
             or isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
             and n.targets[0].id in {"_RAYDIUM", "_DEXES"}]
    if len(nodes) != 4 or any(isinstance(t, (ast.Import, ast.ImportFrom, ast.Await))
                              for n in nodes for t in ast.walk(n)):
        raise ValueError("unexpected source selection")
    ns = dict(Unavailable=Refused, USDC="U", WSOL="W", mint_address=lambda s: s in ("a", "b"))
    exec(compile(ast.Module(nodes, []), "<trial02 pure route check>", "exec"), ns)

    def step(src="U", dst="T", qty="500000", out="1000", pool="p", label="Pump.fun Amm", bps=10000):
        return dict(bps=bps, swapInfo=dict(inputMint=src, outputMint=dst, inAmount=qty, outAmount=out,
                                          ammKey=pool, label=label))

    split = "unsupported route split"
    malformed = "missing key"
    partial = "partial or inconsistent route"
    pool = "route misses audited pool"
    counts = Counter()

    def expect(steps, expected, asset="U", fee=0):
        c = SimpleNamespace(quote_mint=asset, mint="T", pair="p", dex_id="pumpswap")
        try:
            ns["_route"](c, dict(routePlan=steps, feeBps=fee), "U", "T", 500000, 1000)
        except Refused as error:
            actual = str(error)
        except KeyError:
            actual = malformed
        else:
            actual = "accepted shape"
        if actual != expected:
            raise ValueError((actual, expected))
        counts[actual] += 1

    for value in (None, True, "10000", 0, 10001, 10000.0):
        expect([step(bps=value)], split)
    for value in ({}, False, ["alternative"]):
        expect([dict(step(), candidateSwaps=value)], split)
    for good in (step(), dict(step(), candidateSwaps=None), dict(step(), candidateSwaps=[])):
        expect([good], "accepted shape")
    expect([step(bps=9999)], partial)
    expect([step(bps=0, pool="wrong")], split)
    expect([step(pool="wrong")], pool)
    expect([step(bps=0, qty="bad")], split)
    expect([step(qty="bad")], "invalid quote amount")
    expect([step(bps=0)], "invalid platform fee", fee=-1)
    expect([step(src="T", dst="U", bps=0)], partial)
    expect([step(bps=0, dst="extra")], "unsupported intermediate asset")
    expect([step(bps=0)] * 7, "missing or unsupported route")
    expect([dict(swapInfo=step()["swapInfo"], candidateSwaps=["extra"])], malformed)
    later = step()
    del later["swapInfo"]["outputMint"]
    expect([step(bps=0), later], malformed)
    # Two valid 50% candidate hops fail pool exclusivity. A correctly allocated
    # bridge split before one complete candidate hop is structurally permitted.
    half = step(qty="250000", out="500", bps=5000)
    expect([half, deepcopy(half)], pool)
    expect([step("U", "W", "250000", "600", "a", "Raydium", 5000),
            step("U", "W", "250000", "600", "b", "Raydium CP", 5000),
            step(src="W", qty="1200")], "accepted shape", asset="W")
    return dict(cases=sum(counts.values()), outcomes=dict(counts), provider_requests=0)


if __name__ == "__main__":
    print(check())
