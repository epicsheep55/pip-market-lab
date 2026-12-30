"""Independent profile, units and exact-rational arithmetic checks for synthetic $8 sizing."""
import ast
from dataclasses import fields, FrozenInstanceError
from decimal import Decimal, localcontext, ROUND_FLOOR
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
import runpy
from types import MappingProxyType


HERE = Path(__file__).resolve().parent
PATH = HERE.parent / "sizing.py"
PROFILE = dict(study="balance8-fixed-40-synthetic", mode="synthetic", roster="original",
               risk_mode="balance_no_pause", capital_exact="8.00",
               equity_micro_usd=8000000, cash_micro_usd=8000000, positions=0,
               pending=False, connected=False, armed=False, authorized=False)
FIELDS = {"study", "input_micro_usdc", "nominal_usdc", "assumed_usd_per_usdc",
          "marked_usd", "minimum_shortfall_usd", "conservative_debit_usd",
          "allocation_room_before_costs_usd", "required_net_return_usd"}


class Text(str):
    pass


class Count(int):
    pass


class Rate(Decimal):
    pass


class Profile(dict):
    pass


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def arithmetic(row, rate, cls):
    require(type(row) is cls and row.study == PROFILE["study"]
            and type(row.input_micro_usdc) is int and row.input_micro_usdc == 400000,
            "wrong size identity")
    r, nominal = Fraction(rate), Fraction(2, 5)
    marked = nominal * r
    debit = max(nominal, marked)
    expected = {"nominal_usdc": nominal, "assumed_usd_per_usdc": r, "marked_usd": marked,
                "minimum_shortfall_usd": max(0, nominal - marked),
                "conservative_debit_usd": debit, "allocation_room_before_costs_usd": Fraction(4, 5)-debit,
                "required_net_return_usd": Fraction(19, 20) * debit}
    for key, value in expected.items():
        observed = getattr(row, key)
        require(type(observed) is Decimal and Fraction(observed) == value, (key, rate, observed, value))


def closed_surface(path):
    tree = ast.parse(path.read_bytes())
    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    require(all(isinstance(n, ast.ImportFrom) and n.level == 0 and n.module in {"decimal", "dataclasses"}
                for n in imports), "unexpected dependency")
    names = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    require({n for n in names if not n.startswith("_")} == {"SyntheticSize", "synthetic_profile", "size_case"},
            "unexpected public interface")
    calls = {ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    allowed = {"Decimal", "Context", "localcontext", "synthetic_profile", "SyntheticSize", "dataclass",
               "float", "str", "type", "dict", "any", "max", "profile.keys", "expected.keys",
               "expected.items", "rate.is_finite", "rate.as_tuple"}
    require(calls <= allowed, ("unknown call", sorted(calls-allowed)))


def check():
    closed_surface(PATH)
    module = runpy.run_path(str(PATH))
    size, synthetic, cls = module["size_case"], module["synthetic_profile"], module["SyntheticSize"]
    profile, untouched = synthetic(), synthetic()
    require(type(profile) is dict and profile == PROFILE and untouched is not profile,
            "profile mismatch or shared state")
    require({f.name for f in fields(cls)} == FIELDS, "unexpected output field")
    valid = dict(raw=400000, native_raw=400000, rate=Decimal("1"))
    result = size(profile, **valid)
    arithmetic(result, Decimal(1), cls)
    require(not hasattr(result, "__dict__") and cls.__dataclass_params__.frozen, "open output")
    try:
        result.input_micro_usdc = 500000
    except FrozenInstanceError:
        pass
    else:
        raise AssertionError("mutable output")

    counts = dict(profile=0, units=0, rate=0, valid=0)
    def refuse(bucket, p, **kw):
        prior = tuple(p.items()) if type(p) is dict else None
        response = size(p, **(valid | kw))
        require(response is None, (bucket, p, kw, "unexpected result"))
        require(prior is None or prior == tuple(p.items()), "input changed")
        counts[bucket] += 1

    for other in (None, False, [], {}, Profile(profile), MappingProxyType(profile)):
        refuse("profile", other)
    for field in profile:
        partial = {k: v for k, v in profile.items() if k != field}
        refuse("profile", partial)
        refuse("profile", dict(partial, **{field: None}))
        refuse("profile", partial | {Text(field): profile[field]})
    for field in ("armed", "connected", "pending", "authorized"):
        for bad in (True, 0, "false", "", []):
            refuse("profile", profile | {field: bad})
    for field in ("cash_micro_usd", "equity_micro_usd"):
        for bad in (0, 7999999, 8000001, 8, 8000000., Count(8000000), Decimal(8000000), True):
            refuse("profile", profile | {field: bad})
    variants = {
        "mode": ("live", "paper", "inactive", "default", "", Text("synthetic")),
        "study": ("", "balance8", "control", "fixed", "balance8-fixed-40-synthetic ", Text(profile["study"])),
        "roster": ("market", "substitute", "Original", Text("original")),
        "risk_mode": ("fixed", "balance", "BALANCE", Text("balance_no_pause")),
        "positions": (False, 0., [], 1, -1, Count(0)),
        "capital_exact": ("7.9999999999999999999", "8.000000000000000001", "8", "8.0",
                          "8.000", "8e0", " 8.00", "8.00 ", 8, 8., Decimal("8.00"), Text("8.00")),
    }
    for field, bad_values in variants.items():
        for bad in bad_values:
            refuse("profile", profile | {field: bad})
    for key in ("active", "reference_only", "execution", "eligible", "approved",
                "quote_full", "quote_coverage", "price", "native_raw", "funded"):
        refuse("profile", profile | {key: True})
    for raw in (None, True, False, 400000., Decimal("400000"), "400000", Count(400000), .4, 0,
                -1, 1, 399999, 400001, 500000, 600000, 800000, 2**64):
        for kw in (dict(raw=raw), dict(native_raw=raw), dict(raw=raw, native_raw=raw)):
            refuse("units", profile, **kw)
    for bad in (None, True, 1, 1., ".9998", Rate("1"), Decimal("NaN"), Decimal("sNaN"),
                Decimal("Infinity"), Decimal("-Infinity"), Decimal("0"), Decimal("-0"),
                Decimal("-1"), Decimal(".994999999999999999999"), Decimal("1.00500000000000000001"),
                Decimal("1.00000000000000000001"), Decimal(".99999999999999999999")):
        refuse("rate", profile, rate=bad)
    # Preserve the original refusal. The 81st place can be a redundant zero
    # or a real change too small to survive a conversion to binary float.
    first = HERE.parent / "first/sizing.py"
    require(sha256(first.read_bytes()).hexdigest() ==
            "a7d8b29d59f9aa9f1f18f8cbe9048c6a16321f04147e2c5b01e0f26acb64f45b", "first proposal changed")
    prior = runpy.run_path(str(first))["size_case"]
    corrected = dust = 0
    with localcontext() as context:
        context.prec = 120
        for rate in (Decimal("1." + "0"*81), Decimal(".995" + "0"*78)):
            require(rate == Decimal(str(float(rate))) and rate.as_tuple().exponent == -81,
                    "bad precision fixture")
            kwargs = valid | dict(rate=rate)
            require(prior(profile, **kwargs) is None, "original refusal not reproduced")
            arithmetic(size(profile, **kwargs), rate, cls)
            corrected += 1
            for change in (Decimal("-1e-81"), Decimal("1e-81")):
                neighbor = rate + change
                require(neighbor != rate and float(neighbor) == float(rate), "dust was rounded")
                refuse("rate", profile, rate=neighbor)
                dust += 1
    # Validate every millionth from 0.995 through 1.005 without reusing the producer's formulas.
    for units in range(995000, 1005001):
        rate = Decimal(units).scaleb(-6)
        arithmetic(size(profile, **(valid | dict(rate=rate))), rate, cls)
        counts["valid"] += 1
    with localcontext() as context:
        context.prec = 3
        context.rounding = ROUND_FLOOR
        for text in ("0.9950000000000001", "0.9999999999999999", "1.0000000000000002", "1.0049999999999997"):
            rate = Decimal(text)
            require(rate == Decimal(str(float(rate))), ("invalid control", text))
            arithmetic(size(profile, **(valid | dict(rate=rate))), rate, cls)
            counts["valid"] += 1
    require(profile == untouched == PROFILE and valid["raw"] == valid["native_raw"] == 400000,
            "fixture mutated")
    return dict(profile_refusals=counts["profile"], quantity_refusals=counts["units"],
                invalid_rate_refusals=counts["rate"], exact_arithmetic_checks=counts["valid"]+corrected,
                recovered_padded_decimals=corrected, adjacent_dust_refusals=dust,
                approval_or_quote_api=False, synthetic_only=True, network_requests=0)


if __name__ == "__main__":
    print(check())
