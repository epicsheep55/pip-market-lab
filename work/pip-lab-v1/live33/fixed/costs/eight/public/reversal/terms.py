"""Conditional $8 sizing terms, no permissions, account, request or fill.

Trial02 agents/trade.py:25-48 and agents/risk.py:70-73. Only the numerical
macro thresholds are checked here. Freshness and all other prerequisites
remain external. Gas is the reference estimate. The alternative marked fee
ceiling is never added to it. The public inputs supply no large-holder count.
"""
from decimal import Decimal as D, ROUND_CEILING, localcontext
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import re
import sys


def _decimal(value, lo, hi):
    if value is None:
        return None
    if type(value) is not str or not re.fullmatch(r"-?(?:0|[1-9][0-9]{0,20})(?:\.[0-9]{1,14})?", value):
        raise ValueError("Expected plain decimal text with up to fourteen decimal places")
    n = D(value)
    if not lo <= n <= hi:
        raise ValueError("Value outside supported range")
    return n


def _profile(btc, sol_change, vol, depth, sol_usd):
    calm = -2 <= btc <= 100 and -3 <= sol_change <= 100 and 0 <= vol <= 12
    macro = btc > -6 and sol_change > -10 and vol < 20
    target = 600_000 if calm and depth >= 50_000 else 400_000
    # Each $2/SOL adds exactly one 0.0001 USD fee tick at 50000 lamports.
    with localcontext(prec=60):
        ceiling = 100 * int((D(str(sol_usd)) / 2).to_integral_value(rounding=ROUND_CEILING))
    return calm, macro, target, ceiling


def terms(p, btc, sol_change, vol, depth, sol_usd) -> dict:
    if p is not None and (type(p) is not int or p not in (400_000, 600_000, 800_000)):
        raise ValueError("Unsupported nominal amount")
    values = (_decimal(btc, -100, 1000), _decimal(sol_change, -100, 1000),
              _decimal(vol, 0, 1000), _decimal(depth, 0, 10**20),
              _decimal(sol_usd, D(".01"), 100_000))
    unknown = dict(status="hold", gas_micro=None, ceiling_micro=None, calm=None, target=None)
    if p is None or None in values:
        return unknown
    exact = _profile(*values)
    if exact != _profile(*map(float, values)):
        return unknown
    calm, macro, target, ceiling = exact
    return dict(status="conditional" if macro and p == target else "hold",
                gas_micro=20_000 if calm else 30_000, ceiling_micro=ceiling,
                calm=calm, target=target)


def _staged():
    """Use only the seven pure dependencies from the sealed study copy."""
    root = Path(__file__).resolve().parents[4] / "operator" / "trial02"
    raw = root.with_suffix(".json").read_bytes()
    if sha256(raw).hexdigest() != "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04":
        raise ValueError("Unknown study manifest")
    manifest = json.loads(raw)
    names = ("core/__init__.py", "agents/__init__.py", "core/limits.py",
             "core/models.py", "agents/common.py", "agents/proof.py", "agents/trade.py")
    for name in (*names, "agents/risk.py"):
        if sha256((root / name).read_bytes()).hexdigest() != manifest[name]:
            raise ValueError("Changed study dependency")
    sys.path.insert(0, str(root))
    try:
        for name in names:
            module = import_module(name.removesuffix(".py").removesuffix("/__init__").replace("/", "."))
            if Path(module.__file__).resolve() != root / name:
                raise ImportError("Unexpected dependency location")
        return sys.modules["agents.trade"], sys.modules["core.limits"].BALANCE
    finally:
        sys.path.pop(0)


def tests() -> int:
    trade, balance = _staged()
    # The funded flag validates only the artificial BALANCE metadata.
    # The source tag selects the marked arithmetic branch on a dummy object.
    base = dict(risk_mode=balance, budget=10., capital=8., capital_exact="8.00",
                equity=8., cash=7.40, funded=True, halt_policy="no_pause", halt_until=0,
                armed=False, connected=False, authorized=False, pending=False, positions=[])
    count = 0
    for p, btc, sol, vol, depth, mark, expected, conditional in (
        (600000, "-2", "-3", "12", "50000", "60", 3000, True),
        (400000, "0", "0", "12.00000000000001", "100000", "60.00000000000001", 3100, True),
        (600000, "0", "0", "11.99999999999999", "100000", "59.99999999999999", 3000, True),
        (800000, "0", "0", "5", "1000000", "60", 3000, False),
        (400000, "0", "0", "5", "49999", "0.01", 100, True),
        (400000, "-6", "0", "5", "50000", "60", 3000, False),
        (400000, "0", "-10", "5", "50000", "60", 3000, False),
        (400000, "0", "0", "20", "50000", "60", 3000, False),
        (400000, "-5.99", "-9.99", "19.99", "50000", "100000", 5000000, True),
        (600000, "100", "100", "0", "100000", "62", 3100, True),
        (400000, "100.01", "0", "0", "100000", "62", 3100, True),
    ):
        result = terms(p, btc, sol, vol, depth, mark)
        token = trade.Candidate(mint="synthetic", symbol="TEST", price=1.,
                                observed_at=1000, source="live", liquidity_usd=float(depth),
                                whale_wallets=None, btc_change_pct=float(btc),
                                sol_change_pct=float(sol), volatility_pct=float(vol))
        reference = trade.make_plan(token, dict(base, reference_only=True))
        marked = trade.make_plan(token, dict(base, reference_only=False, sol_price=float(mark)))
        assert result["status"] == ("conditional" if conditional else "hold")
        assert reference.amount == marked.amount
        assert result["target"] == D(str(reference.amount)) * 1_000_000
        assert result["gas_micro"] == D(str(reference.gas_usd)) * 1_000_000
        assert result["calm"] is (reference.gas_usd == .02)
        assert result["ceiling_micro"] == expected == D(str(marked.gas_usd)) * 1_000_000
        count += 1

    row = [600000, "0", "0", "12", "50000", "60"]
    held = dict(status="hold", gas_micro=None, ceiling_micro=None, calm=None, target=None)
    for i in range(len(row)):
        alternate = row.copy()
        alternate[i] = None
        assert terms(*alternate) == held
        count += 1
    # Conversion to binary float can hide an allocation or fee tick change.
    assert terms(*row[:4], "49999.99999999999999", "60") == held
    assert terms(*row[:5], "1000.00000000000001") == held
    count += 2
    for i, invalid in ((0, True), (0, 500000), (1, "-101"), (2, "1001"), (3, "-1"),
                       (3, "12.000000000000001"), (4, "1e5"), (4, " 50000"),
                       (4, "100000000000000000001"), (5, "0.009"), (5, 60.0),
                       (5, "NaN"), (5, "060"), (5, "100001")):
        alternate = row.copy()
        alternate[i] = invalid
        try:
            terms(*alternate)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Malformed projection input accepted")
    return count
