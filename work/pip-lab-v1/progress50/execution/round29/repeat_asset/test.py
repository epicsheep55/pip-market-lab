"""Run three reviewed pure function bodies against invented, local-only examples."""
import ast
from collections import Counter
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace


U, W, T, O, P = "usd", "wrapped", "asset", "other", "target"
R, C, A = "Raydium", "Raydium CLMM", "Pump.fun Amm"


class Unavailable(Exception):
    pass


class BridgeMismatch(Unavailable):
    def __init__(self, message, *, clmm_detour):
        super().__init__(message)
        self.clmm_detour = clmm_detour


def extract():
    path = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus/data/entry_quotes.py"
    text = path.read_text(encoding="utf-8")
    reviewed = {
        "_raw": "3a0654e69c76510edfa84f023665899a3af926bb0dc5362c4aaeb9919c6a9295",
        "_reject_split_detour": "b7d9388d9e3770cdb436614da5d1ff633d285ea34b41c85dd1e4bc953064f97b",
        "_route": "0025836a182bf8fd14ef713a5d33889386c7c250261f6443aeda495a17098ad2",
    }
    bodies = []
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name in reviewed:
            body = ast.get_source_segment(text, node)
            if node.decorator_list or sha256(body.encode()).hexdigest() != reviewed.pop(node.name):
                raise ValueError("Unreviewed source change")
            bodies.append(body)
    if reviewed or len(bodies) != 3:
        raise ValueError("Expected exactly three pure functions")
    # Reparse only reviewed bodies. No application module, top-level work or imports.
    builtins = (abs, all, any, bool, dict, enumerate, int, isinstance, iter, len, list,
                next, set, str, sum, type, zip)
    raydium = (R, C, "Raydium CP")
    env = dict(__builtins__={b.__name__: b for b in builtins}, USDC=U, WSOL=W,
               _RAYDIUM=raydium, _DEXES={"raydium": raydium, "pumpswap": (A,)},
               Unavailable=Unavailable, _BridgeMismatch=BridgeMismatch, Candidate=SimpleNamespace,
               mint_address=lambda x: x in (O, "a", "b", "c", P, U, W, T))
    exec(compile("\n\n".join(bodies), "<reviewed route functions>", "exec"), env)
    return env["_route"]


route = extract()
results = Counter()
PASS = "accepted"
POOL = "route misses audited pool"
BALANCE = "partial or inconsistent route"
OUTPUT = "inconsistent route output"
BRIDGE = "unsupported SOL bridge"
DETOUR = "unsupported intermediate asset"
FEE = "invalid platform fee"
SPLIT = "unsupported route split"


def hop(src, dst, debit, credit, pool=P, label=A, bps=10000):
    return dict(bps=bps, swapInfo=dict(inputMint=src, outputMint=dst, ammKey=pool,
                                      inAmount=str(debit), outAmount=str(credit), label=label))


def verify(steps, expected=PASS, *, sale=False, direct=False, out=8000, **fees):
    candidate = SimpleNamespace(pair=P, mint=T, quote_mint=U if direct else W,
                                dex_id="pumpswap")
    src, dst = (T, U) if sale else (U, T)
    try:
        result = route(candidate, dict(routePlan=steps, **fees), src, dst, 10000, out)
    except BridgeMismatch as error:
        observed = (str(error), error.clmm_detour)
    except Unavailable as error:
        observed = str(error)
    else:
        assert result is None
        observed = PASS
    assert observed == expected, (expected, observed, steps)
    results[observed] += 1


def target(pool=P, label=A, debit=9000):
    return hop(W, T, debit, 8000, pool, label)


def bridge(pool="a", label=R):
    return hop(U, W, 10000, 9000, pool, label)


# The caller always asks for the named asset and correct direction.
verify([hop(U, T, 10000, 8000)], direct=True)
verify([hop(T, U, 10000, 8000)], direct=True, sale=True)
verify([bridge(), target()])
verify([hop(T, W, 10000, 9000), hop(W, U, 9000, 8000, "a", R)], sale=True)
verify([bridge(), target(pool="b")], POOL)
verify([bridge(), target(label=C)], POOL)
verify([hop(T, W, 10000, 9000, "b"), hop(W, U, 9000, 8000, "a", C)], POOL, sale=True)
verify([bridge(), hop(W, O, 9000, 8000)], DETOUR)
verify([bridge(), hop(T, W, 9000, 8000)], BALANCE)
verify([target(), bridge()], BALANCE)
verify([bridge(), target(debit=8999)], BALANCE)
verify([bridge(), target()], OUTPUT, out=7999)
verify([bridge(), target(debit="09000")], "invalid quote amount")
verify([], "missing or unsupported route")

# An audited pool mismatch and inconsistent quantities can take precedence over a
# bridge mismatch. A distinct exception still means rejection.
verify([bridge(label=A), target()], (BRIDGE, False))
verify([bridge(label=A), target(pool="b")], POOL)
verify([bridge(label=A), target(debit=8999)], BALANCE)
verify([bridge(label=A), target()], OUTPUT, out=7999)
verify([bridge(label="unsupported"), target()], BRIDGE)
verify([bridge(pool=P), target()], BRIDGE)
verify([bridge(pool="invalid"), target()], BRIDGE)

# A split is permitted on the bridge only. A one-unit discrepancy per branch
# is tolerated for a two-leg split, while the stage total remains exact.
for offset in (-2, -1, 0, 1, 2):
    verify([hop(U, W, 4000 + offset, 3600, "a", C, 4000),
            hop(U, W, 6000 - offset, 5400, "b", R, 6000), target()],
           PASS if abs(offset) <= 1 else BALANCE)
verify([hop(T, W, 10000, 9000), hop(W, U, 4500, 4000, "a", C, 5000),
        hop(W, U, 4500, 4000, "b", R, 5000)], sale=True)
verify([bridge(), hop(W, T, 4500, 4000, bps=5000), hop(W, T, 4500, 4000, bps=5000)], POOL)
verify([bridge(), dict(target(), bps=True)], SPLIT)
verify([bridge(), dict(target(), candidateSwaps=[{}])], SPLIT)
verify([bridge(), dict(target(), bps=9999)], BALANCE)

# A gross first hop must net the output. A first-hop fee reduces the input
# instead, only when the specified input is the fee asset.
for sale, src, dst in ((False, U, T), (True, T, U)):
    for debit, reported, asset, expected in (
        (10000, 7920, src, PASS), (10000, 7920, dst, PASS),
        (9900, 8000, src, PASS), (9900, 7920, src, OUTPUT),
        (9900, 8000, dst, BALANCE), (9901, 8000, src, BALANCE),
        (10000, 8000, src, OUTPUT), (10000, 7920, O, FEE),
    ):
        verify([hop(src, dst, debit, 8000)], expected, direct=True, sale=sale,
               feeBps=100, feeMint=asset, out=reported)
verify([bridge(), target()], FEE, feeBps=True, feeMint=U)
verify([bridge(), target()], FEE, feeBps=100, feeMint=U, platformFee={"feeBps": 90})
verify([bridge(), target()], feeBps=100, feeMint=U, out=7920,
       platformFee={"feeBps": 100, "feeMint": U})
verify([hop(U, T, 10000, 8001)], direct=True, feeBps=100, feeMint=U, out=7921)
verify([hop(U, T, 10000, 8001)], OUTPUT, direct=True, feeBps=100, feeMint=U, out=7920)
verify([hop(U, W, 3960, 3600, "a", C, 4000), hop(U, W, 5940, 5400, "b", R, 6000),
        target()], feeBps=100, feeMint=U)
verify([hop(U, W, 3960, 3600, "a", C, 4000), hop(U, W, 5940, 5400, "b", R, 6000),
        target()], OUTPUT, feeBps=100, feeMint=U, out=7920)

# Reconciled detours retain their own rejection class. Neither the three-leg
# nor the four-leg path is quote evidence.
detour = [hop(U, O, 10000, 8500, "a", C), hop(O, W, 8500, 9000, "b", C)]
verify(detour + [target()], (DETOUR, True))
verify(detour + [target(pool="b")], POOL)
verify(detour + [target(debit=8999)], BALANCE)
verify([hop(U, O, 10000, 8500, "a", R), detour[1], target()], (DETOUR, False))
verify([hop(T, W, 10000, 9000), hop(W, O, 9000, 8500, "a", C),
        hop(O, U, 8500, 8000, "b", C)], (DETOUR, False), sale=True)
fork = [hop(U, W, 4000, 3600, "a", C, 4000), hop(U, O, 6000, 5000, "b", C, 6000),
        hop(O, W, 5000, 5400, "c", C)]
verify(fork + [target()], (DETOUR, True))
verify(fork + [target(pool="b")], POOL)
verify(fork + [target(debit=8999)], BALANCE)
verify(fork + [target()], BALANCE, out=7999)
verify(fork[:2] + [hop(O, W, 5000, 5400, "a", C), target()], DETOUR)
verify(fork + [target()], (DETOUR, True), feeBps=100, feeMint=U, out=7920)
print(results)
print("Synthetic cases:", results.total(), "passed route:", results[PASS],
      "bridge mismatch:", sum(v for k, v in results.items() if isinstance(k, tuple)))
