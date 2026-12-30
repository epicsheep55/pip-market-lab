"""Integer witnesses for trial03's Order threshold and cost comparisons only."""
import ast
import hashlib
import json
from decimal import Decimal, localcontext
from pathlib import Path
from types import SimpleNamespace as Box

TRIAL = Path(__file__).resolve().parents[3] / "operator" / "trial03"
D, K, CAP = 10_000, 9_926, 9_925


def _isolated():
    # Pinned public text. No app imports, clients, async calls or third-party modules.
    def read(name, sha):
        raw = (TRIAL / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise ValueError("trial03 source changed")
        return raw.decode("utf-8-sig").splitlines(keepends=True)

    q = read("data/entry_quotes.py", "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107")
    p = read("agents/proof.py", "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b")
    m = read("core/models.py", "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a")
    env = dict(Decimal=Decimal, localcontext=localcontext, Candidate=Box, Plan=Box,
               Unavailable=ValueError, USDC="U", WSOL="S")
    # Keep only pure arithmetic, the direct route check and literal constants.
    parts = [*q[26:29], *q[88:93], *q[201:290], "def check(data):\n",
             *q[401:409], *p[88:100], "def cost_issue(c, p):\n", *p[111:116], m[18]]
    exec(compile(ast.parse("".join(parts)), "<trial03 pure excerpts>", "exec"), env)
    assert env["_SLIP"] == D - K == 74 and env["GAS_USD"] == .02
    return Box(**env)


def _ceil(n, d):
    return (n + d - 1) // d


def bounds(n):
    return max(K*n // D, _ceil(CAP*n, D)), _ceil(K*n, D)


def run():
    f = _isolated()
    checks = 0

    def verify(n, m, expected, bps=74):
        nonlocal checks
        try:
            f.check(dict(outAmount=str(n), otherAmountThreshold=str(m), slippageBps=bps))
            passed = True
        except ValueError:
            passed = False
        assert passed == expected, (n, m, bps)
        checks += 1

    # All fractional residues, both boundaries, adjacent rejections, uint64 ends.
    for n in (*range(1, D + 1), 2**64 - 1):
        lo, hi = bounds(n)
        for m in range(lo - 1, hi + 2):
            verify(n, m, lo <= m <= hi)
    for n in (0, 2**64):
        verify(n, n, False)
    for bps in (-1, 0, 74, 75, 76, True, "74"):
        verify(1, 1, type(bps) is int and 0 <= bps <= 75, bps)

    c = Box(quote_mint="U", mint="T", dex_id="raydium", pair="P", quote_usdc_price=None)

    def route(src, dst, amount, out):
        info = dict(inputMint=src, outputMint=dst, ammKey=c.pair, label="Raydium",
                    inAmount=str(amount), outAmount=str(out))
        f._route(c, {"routePlan": [dict(swapInfo=info, bps=D)]}, src, dst, amount, out)

    cases = {}
    for x in (400_000, 500_000, 600_000):
        def witness(n, m, rounded=False):
            # Exact first nominal n, or n+1-1/x rounded down to n.
            v = x*m // n if not rounded else x*x*m // ((n+1)*x - 1)
            route("U", "T", x, n)
            verify(n, m, True)
            route("T", "U", m, v)
            low, high = bounds(v)
            verify(v, low, True)
            verify(v, high, True)
            return low, high

        a = witness(400, 397)[0]
        b = witness(5000, 4963)[0]
        h = witness(100, 100)[1]
        assert a == bounds(CAP*x // D)[0] and h == bounds(x)[1]
        assert b == K*(K*x // D) // D and a < b < h
        assert a == K*(CAP*x // D) // D
        coarse = witness(1, 1, True)[0]
        first_floor = witness(134, 133, True)[0]
        assert coarse == bounds(x//2)[0] and first_floor == K*(133*x//135)//D
        verify(x, x, True, 0)
        verify(x, x, False, 74)

        c.entry_quote_raw = x
        p = Box(gas_usd=f.GAS_USD)
        required = _ceil(95*x, 100) + 40_000
        for terminal in (x, required-1, required):
            c.return_quote_raw = terminal
            assert f.quoted_costs(c, p) == (x, terminal-40_000, 40_000)
            assert bool(f.cost_issue(c, p)) == (terminal < required)
        # Smallest nominal exit supporting the required minimum under one or
        # both legal rounding directions in this large-quantity range.
        possible = (required-1)*D//K + 1
        certain = _ceil(required*D, K)
        for i, nominal in enumerate((certain, possible)):
            assert bounds(nominal-1)[i] < required <= bounds(nominal)[i]
            for v in (nominal-1, nominal):
                verify(v, bounds(v)[i], True)
        cases[str(x)] = dict(
            continuous=str(Decimal(x*K*K) / (D*D)),
            reciprocal_min=a, fixture_max=b, reciprocal_max=h,
            rounded_entry_min=coarse, rounded_entry_fixture_min=first_floor,
            par_required=required, shortfall_at_74=required-h,
            nominal_possible=possible, nominal_guaranteed=certain,
            max_equal_fee_per_leg_at_74=(h-95*x//100)//2)
    return dict(threshold_checks=checks, direct_legs=30, cost_checks=9, cases=cases)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
