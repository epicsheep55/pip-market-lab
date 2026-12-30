"""Adversarial checks of the pure size projection. Synthetic inputs only."""
from hashlib import sha256
import json
from math import inf, nan, nextafter
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "lead/sizing.py"
PIN = "3b539b693e546dafa268e65afb8b5cff4146f1bea934eda96fa316f5f40e0838"
ORACLE = "e73dab1293c056220d89481a3ed1efb21749090d520fcda877b9152d87d6b893"


def require(value, label):
    if not value:
        raise AssertionError(label)


def rejected(fn, features, **claim):
    try:
        fn(features, **claim)
    except ValueError:
        return 1
    raise AssertionError(("expected ValueError", features, claim))


def invalid_rows(base):
    yield None
    yield list(base)
    yield {}
    for key in base:
        yield {name: val for name, val in base.items() if name != key}
        for bad in (True, False, nan, inf, -inf, "3", [], {}):
            yield dict(base, **{key: bad})
    for key, bounds in (
        ("liquidity_usd", (-0.01, 10**20 + 1)),
        ("whale_wallets", (-1, 3.0, 10**9 + 1)),
        ("btc_change_pct", (nextafter(-100., -inf), nextafter(1000., inf))),
        ("sol_change_pct", (nextafter(-100., -inf), nextafter(1000., inf))),
        ("volatility_pct", (-0.01, nextafter(1000., inf))),
    ):
        for bad in bounds:
            yield dict(base, **{key: bad})
    for extra in ({"book": {"equity": 10}}, {"risk_mode": "fixed"},
                  {"cash": 10}, {"reference_only": False}, {"approved": True}):
        yield dict(base, **extra)


def attack(project, verify):
    path = HERE / "check.py"
    require(sha256(path.read_bytes()).hexdigest() == ORACLE, "oracle changed")
    oracle = run_path(str(path))
    books, predict, edge = oracle["BOOKS"], oracle["prediction"], oracle["EDGE"]
    passed = bad_amount = bad_fields = 0
    claims = {}
    valid = dict(oracle["cases"]())
    valid.update(lower=dict(liquidity_usd=0., whale_wallets=0, btc_change_pct=-100,
                            sol_change_pct=-100., volatility_pct=0),
                 upper=dict(liquidity_usd=10**20, whale_wallets=10**9, btc_change_pct=1000,
                            sol_change_pct=1000., volatility_pct=1000))
    for name, values in valid.items():
        original = dict(values)
        out = project(values)
        require(type(out) is dict and set(out) == set(books), name)
        for key, (capital, equity, cash) in books.items():
            p = predict(original, key)
            wanted = {k:p[k] for k in ("amount_raw","gas_micro","minimum_raw","maximum_raw")}
            wanted.update(profile="balance_no_pause" if capital is not None else "fixed",
                          floor_met=p["floor_ok"], equity_micro=equity*10000, cash_micro=cash*10000)
            require(out[key] == wanted and all(type(out[key][k]) is type(v) for k,v in wanted.items()),
                    (name, key, out[key], wanted))
        n, ref = predict(original, "native_8"), predict(original, "fixed_10")
        claim = dict(amount_raw=n["amount_raw"], reference_raw=ref["amount_raw"], gas_micro=n["gas_micro"])
        missing = sorted(k for k,v in original.items() if v is None)
        result = verify(values, **claim)
        allocation, remainder = divmod(claim["amount_raw"]*10000, 8000000)
        require(not remainder and type(result["allocation_bps"]) is int, "allocation precision")
        require(result == dict(claim, scope="arithmetic_only", missing=missing, allocation_bps=allocation,
                               missing_macro=bool(set(missing) - {"liquidity_usd","whale_wallets"})),
                (name, result))
        require(values == original, "mutated features")
        claims[name] = claim
        for field, raw in claim.items():
            for bad in (raw-1, raw+1, float(raw), True, str(raw), None):
                bad_amount += rejected(verify, values, **dict(claim, **{field:bad}))
        passed += 1
    for bad in invalid_rows(edge):
        bad_fields += rejected(project, bad)
        bad_fields += rejected(verify, bad, **claims["high"])
    # Same size despite a different overhead, and identical entire claims
    # despite different inputs. No amount check can authenticate evidence.
    near = claims["missing_liquidity_usd"]
    require(near == claims["base"], "expected hidden change in observations")
    require(claims["missing_whale_wallets"] == claims["middle"], "expected hidden missing whale")
    wrong = rejected(verify, valid["missing_btc_change_pct"], **near)
    wrong += rejected(verify, valid["middle"], **dict(claims["middle"], amount_raw=620000))
    wrong += rejected(verify, valid["base"], **dict(near, amount_raw=500000))
    return dict(synthetic=True, valid=passed, frame_checks=passed*len(books),
                malformed_rejections=bad_fields, wrong_number_rejections=bad_amount,
                profile_or_fee_rejections=wrong, arithmetic_only=True,
                different_evidence_same_numbers=[near, claims["middle"]])


def check():
    require(sha256(SOURCE.read_bytes()).hexdigest() == PIN, "sizing changed")
    mod = run_path(str(SOURCE))
    return dict(sizing=PIN, oracle=ORACLE, results=attack(mod["project"], mod["verify"]))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
