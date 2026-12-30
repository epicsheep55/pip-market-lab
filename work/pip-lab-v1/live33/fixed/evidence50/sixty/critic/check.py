"""Arithmetic predictions on invented inputs. Reads no output or market records."""
from hashlib import sha256
from math import isfinite, nextafter, inf
from pathlib import Path


ROOT = "live33/fixed/operator/"
SOURCES = {
    ROOT+"sixty/Plan.md": "700a0261ac6c516826917e4ec9912fde5ebf4cf38f2dc62c1b8ac7344c960860",
    ROOT+"trial02/agents/trade.py": "c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e",
    ROOT+"trial02/agents/common.py": "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1",
    ROOT+"trial02/core/limits.py": "17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb",
    ROOT+"trial02/core/models.py": "b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
}
FIELDS = ("btc_change_pct", "sol_change_pct", "volatility_pct", "liquidity_usd", "whale_wallets")


def targets(features):
    """Return nominal micro-USDC for BALANCE and the disconnected counterfactual.

    A missing trend yields the planner's provisional low amount. A numeric
    amount never converts missing evidence into an eligible market.
    """
    if type(features) is not dict or set(features) != set(FIELDS):
        raise ValueError("unrecognized plan inputs")
    if any(x is not None and (type(x) not in (int, float) or
           type(x) is float and not isfinite(x)) for x in features.values()):
        raise ValueError("expected numeric features or null")
    btc, sol, vol, depth, whales = (features[k] for k in FIELDS)
    calm = (btc is not None and -2 <= btc <= 100 and sol is not None and -3 <= sol <= 100
            and vol is not None and 0 <= vol <= 12)
    shares = 2  # fortieths of opening equity. Cash exceeds the 10% cap in both books.
    if calm and depth is not None and 50000 <= depth <= 10**20:
        shares = 3
        if depth >= 100000 and whales is not None and 3 <= whales <= 10**20:
            shares = 4
    return 8_000_000 * shares // 40, 10_000_000 * shares // 40


def proof():
    lab = Path(__file__).resolve().parents[5]
    for name, expected in SOURCES.items():
        if sha256((lab/name).read_bytes()).hexdigest() != expected:
            raise ValueError(name)
    base = dict(zip(FIELDS, (-2, -3, 12, 50000, None)))
    low, mid, high = (400000, 500000), (600000, 750000), (800000, 1000000)
    sizes = [
        ({}, mid), (dict(liquidity_usd=nextafter(50000, -inf)), low),
        (dict(btc_change_pct=nextafter(-2, -inf)), low),
        (dict(sol_change_pct=nextafter(-3, -inf)), low),
        (dict(volatility_pct=nextafter(12, inf)), low),
        (dict(btc_change_pct=100, sol_change_pct=100, volatility_pct=0), mid),
        (dict(btc_change_pct=101), low), (dict(sol_change_pct=101), low),
        (dict(volatility_pct=-1), low), (dict(liquidity_usd=100000), mid),
        (dict(liquidity_usd=100000, whale_wallets=2), mid),
        (dict(liquidity_usd=100000, whale_wallets=3), high),
        (dict(liquidity_usd=nextafter(100000, -inf), whale_wallets=3), mid),
    ] + [({name: None}, low) for name in FIELDS[:4]]
    for edit, expected in sizes:
        if targets(base | edit) != expected:
            raise AssertionError(edit)
    malformed = [dict(liquidity_usd=True), dict(whale_wallets="3"),
                 dict(sol_change_pct=float("nan")), dict(target_10=600000)]
    for bad in malformed:
        try:
            targets(base | bad)
        except ValueError:
            continue
        raise AssertionError(bad)

    # Check necessary fields only. Passing these is never sufficient for a quote.
    claim = dict(profile="native", method="order", amount=600000, minimum=93,
                 reverse=93, requested=(74, 74), reported=(74, 74))
    def consistent(features, x):
        raw = (x["amount"], x["minimum"], x["reverse"], *x["requested"], *x["reported"])
        return (all(type(value) is int for value in raw)
                and targets(features)[0] == x["amount"] == 600000 and x["profile"] == "native"
                and x["method"] == "order" and x["requested"] == x["reported"] == (74, 74)
                and x["minimum"] == x["reverse"] > 0)
    mismatches = [dict(profile="reference"), dict(amount=750000), dict(amount=599999),
                  dict(method="build"), dict(requested=(75, 75), reported=(75, 75)),
                  dict(reported=(74, 75)), dict(reported=(75, 74)), dict(reported=(74, None)),
                  dict(reverse=92), dict(reverse=94), dict(reported=(74, 74.0)),
                  dict(minimum=True, reverse=1)]
    if not consistent(base, claim) or any(consistent(base, claim | d) for d in mismatches):
        raise AssertionError("claimed pair replaced its original inputs")
    for edit in (dict(sol_change_pct=None), dict(liquidity_usd=100000, whale_wallets=3)):
        if consistent(base | edit, claim):
            raise AssertionError("resized a held case")
    return dict(checks=len(sizes)+len(malformed)+len(mismatches)+3, synthetic=True,
                target_pairs=[list(v) for v in (low, mid, high)],
                decision="Only a native 600000 nomination is in scope. Record incomplete inputs as holds even if the planner returns a provisional amount.",
                disproof="Depth of 100000 alone leaves the target at 600000. An invented count of three changes it to 800000, unsupported in this reduced study. The same middle features produce 750000 on the reference book.",
                next_test="Hold either leg when requested or reported tolerance differs from 74, or when the reverse input differs from the exact positive entry minimum.",
                credit_added=0, verified_trades=0, live_authority=False)
