"""Read-only trial02 planner probes. Run with Python 3.12 -B -I -S.

Uses only the vetted pure planner dependencies. Never loads a previous
result, runs a ballot or asks a service for an input.
"""
from decimal import Decimal as D, localcontext
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
import sys


def _planner():
    root = Path(__file__).resolve().parents[4] / "operator" / "trial02"
    raw = root.with_suffix(".json").read_bytes()
    if sha256(raw).hexdigest() != "b730ee2beff8ba2f4b5ef48ea1a803f35bfad87aac26382e8862853cbb57bed0":
        raise ValueError("Unexpected source manifest")
    manifest = json.loads(raw)
    source = ("agents/__init__.py", "core/__init__.py", "core/limits.py",
              "core/models.py", "agents/common.py", "agents/proof.py", "agents/trade.py")
    for item in source:
        if sha256((root / item).read_bytes()).hexdigest() != manifest[item]:
            raise ValueError("Changed planner dependency")
    sys.path.insert(0, str(root))
    try:
        for item in source:
            name = item.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
            module = import_module(name)
            if Path(module.__file__).resolve() != root / item:
                raise ImportError("Unexpected planner import location")
        return sys.modules["agents.trade"], sys.modules["core.limits"].BALANCE
    finally:
        sys.path.pop(0)


def tests() -> dict:
    trade, balance = _planner()
    observed = {20_000: set(), 30_000: set()}
    checks = 0
    # Changes are relative to three large holders with deep liquidity.
    # Boundary probes exercise the link between allocation and per-leg gas.
    probes = (
        (49_999, 0, 0, 5, 20_000, 0),
        (50_000, 0, 0, 5, 20_000, 1),
        (100_000, -2, -3, 12, 20_000, 2),
        (100_000, 100, 100, 0, 20_000, 2),
        (100_000, -2.01, 0, 5, 30_000, 0),
        (100_000, 0, -3.01, 5, 30_000, 0),
        (100_000, 0, 0, 12.01, 30_000, 0),
        (100_000, 100.01, 0, 5, 30_000, 0),
        (100_000, 0, 100.01, 5, 30_000, 0),
        (100_000, None, 0, 5, 30_000, 0),
        (100_000, 0, None, 5, 30_000, 0),
        (100_000, 0, 0, None, 30_000, 0),
    )
    for equity, cash, sizes in ((8., 7.40, (400_000, 600_000, 800_000)),
                                (10., 10., (500_000, 750_000, 800_000))):
        # The minimum BALANCE metadata is an artificial schema fixture.
        view = dict(risk_mode=balance, budget=10., capital=8., capital_exact="8.00",
                    funded=True, halt_policy="no_pause", halt_until=0,
                    protective_stops_active=False, reference_only=True,
                    armed=False, authorized=False, connected=False, pending=False,
                    equity=equity, cash=cash, positions=[], stale=[])
        for depth, btc, sol, vol, expected_gas, tier in probes:
            token = trade.Candidate(mint="synthetic", symbol="TEST", price=1.,
                                    observed_at=1000, source="mock", liquidity_usd=depth,
                                    whale_wallets=3, btc_change_pct=btc,
                                    sol_change_pct=sol, volatility_pct=vol)
            with localcontext(prec=96):
                plan, limits = trade.plan_and_limits(token, view)
                terms = dict(min_entry=limits.min_entry, max_entry=limits.max_entry)
                gas = D(str(plan.gas_usd)) * 1_000_000
                size = D(str(plan.amount)) * 1_000_000
                assert gas == expected_gas and size == sizes[tier]
                assert D(str(plan.fee_pct)) == D(".30")
                assert D(".10") <= D(str(plan.slippage_pct)) <= 1
                gap = trade._round_trip_gap(plan, **terms)
                assert gap is not None and gap > 5
                assert trade.estimated_round_trip_ok(plan, **terms) is False
                observed[int(gas)].add(int(size))
                checks += 1
    assert observed == {20_000: {400_000, 500_000, 600_000, 750_000, 800_000},
                        30_000: {400_000, 500_000}}
    return dict(checks=checks, calm_raw=sorted(observed[20_000]),
                bumped_raw=sorted(observed[30_000]), base_gas=20_000,
                bumped_gas=30_000, fee_pct="0.30", all_estimates_fail=True)
