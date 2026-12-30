"""Independent raw target table checked against only the seven pure trial02 modules."""
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from math import inf, nextafter
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3] / "operator/trial02"
MANIFEST = "e18780133a9f52f95c71b879e39bf05c5a2494815548880fe36ce305a093dd04"
# Initial principal (None = fixed limits), equity, liquid cash in cents.
BOOKS = {
    "native_8": (800, 800, 740),
    "fixed_10": (None, 1000, 1000),
    "control_828": (828, 828, 740),
    "retained_828_equity_8": (828, 800, 740),
    "retained_828_equity_10": (828, 1000, 1000),
    "retained_8_equity_10": (800, 1000, 1000),
    "fixed_8": (None, 800, 740),
}
EDGE = dict(liquidity_usd=100000, whale_wallets=3, btc_change_pct=-2,
            sol_change_pct=-3, volatility_pct=12)


def cases():
    for count in range(6):
        for removed in combinations(EDGE, count):
            yield "missing_" + "_".join(removed) if removed else "high", dict(EDGE, **dict.fromkeys(removed))
    for label, patch in (
        ("base", dict(liquidity_usd=30000)), ("middle", dict(liquidity_usd=50000)),
        ("below_mid", dict(liquidity_usd=49999.99)), ("below_high", dict(liquidity_usd=99999.99)),
        ("two", dict(whale_wallets=2)), ("zero", dict(whale_wallets=0)),
        ("btc_below", dict(btc_change_pct=nextafter(-2., -inf))),
        ("sol_below", dict(sol_change_pct=nextafter(-3., -inf))),
        ("high_vol", dict(volatility_pct=nextafter(12., inf))),
        ("low_vol", dict(volatility_pct=0)), ("high_calm", dict(btc_change_pct=100,sol_change_pct=100)),
        ("btc_above", dict(btc_change_pct=nextafter(100., inf))),
        ("sol_above", dict(sol_change_pct=nextafter(100., inf))),
        ("quiet", dict(liquidity_usd=0)), ("quiet_volatile", dict(liquidity_usd=0,volatility_pct=13)),
    ):
        yield label, dict(EDGE, **patch)


def prediction(info, profile):
    """For already validated inputs, use integer cents throughout."""
    btc, sol, vol = (info[k] for k in ("btc_change_pct", "sol_change_pct", "volatility_pct"))
    calm = None not in (btc, sol, vol) and -2 <= btc <= 100 and -3 <= sol <= 100 and 0 <= vol <= 12
    depth = info["liquidity_usd"] or 0
    whales = info["whale_wallets"] or 0
    tier = 2 if not calm or depth < 50000 else 3 if depth < 100000 or whales < 3 else 4
    capital, equity, liquid = BOOKS[profile]
    minimum, maximum, floor = (50, 100, 850) if capital is None else ((capital+19)//20, capital//10, 0)
    cents = min(max(minimum, equity * tier // 40), maximum, liquid, equity // 10)
    return dict(amount_raw=cents*10000, gas_micro=20000 if calm else 30000,
                minimum_raw=minimum*10000, maximum_raw=maximum*10000,
                floor_micro=floor*10000, floor_ok=equity >= floor)


def as_book(name):
    capital, equity, cash = BOOKS[name]
    book = dict(equity=equity/100, cash=cash/100, budget=10., reference_only=True,
                authorized=False, armed=False, connected=False, pending=False)
    if capital is not None:
        book.update(risk_mode="balance_no_pause", funded=True, halt_policy="no_pause",
                    capital=capital/100, capital_exact=f"{capital//100}.{capital%100:02d}")
    else:
        book.update(risk_mode="fixed", funded=False, halt_policy="freeze_all")
    return book


def micro(x):
    n = Fraction(str(x)) * 1000000
    if n.denominator != 1:
        raise AssertionError("Inexact micro-units")
    return n.numerator


def check():
    data = LAB.with_suffix(".json").read_bytes()
    if sha256(data).hexdigest() != MANIFEST:
        raise AssertionError("Changed source manifest")
    pins = json.loads(data)
    files = ("agents/__init__.py", "agents/common.py", "agents/proof.py", "agents/trade.py",
             "core/__init__.py", "core/limits.py", "core/models.py")
    for key in files:
        if sha256((LAB / key).read_bytes()).hexdigest() != pins[key]:
            raise AssertionError(key)
    sys.path.insert(0, str(LAB))
    try:
        from agents.trade import plan_and_limits
        from core.models import Candidate
    finally:
        sys.path.pop(0)
    for key in files:
        mod = key.removesuffix(".py").removesuffix("/__init__").replace("/", ".")
        if Path(sys.modules[mod].__file__).resolve() != LAB / key:
            raise AssertionError("Run trial02 independently in a fresh interpreter")
    report, checked = {}, 0
    for profile in BOOKS:
        book = as_book(profile)
        probes = {}
        for label, info in cases():
            token = Candidate(mint="synthetic", symbol="TEST", source="mock", price=1., observed_at=1000, **info)
            plan, limits = plan_and_limits(token, book)
            actual = dict(amount_raw=micro(plan.amount), gas_micro=micro(plan.gas_usd),
                          minimum_raw=micro(limits.min_entry), maximum_raw=micro(limits.max_entry),
                          floor_micro=micro(limits.floor), floor_ok=micro(book["equity"]) >= micro(limits.floor))
            if actual != prediction(info, profile):
                raise AssertionError((profile, label, actual))
            if label in {"base", "middle", "high", "missing_whale_wallets",
                         "missing_liquidity_usd", "missing_btc_change_pct"}:
                probes[label] = [actual["amount_raw"], actual["gas_micro"]]
            checked += 1
        report[profile] = dict(floor_micro=actual["floor_micro"], floor_ok=actual["floor_ok"],
                               minimum_raw=actual["minimum_raw"], maximum_raw=actual["maximum_raw"],
                               probes=probes)
    return dict(synthetic=True, manifest=MANIFEST, checks=checked, profiles=report,
                columns=["amount_raw","gas_micro"], missing_field_combinations=32)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
