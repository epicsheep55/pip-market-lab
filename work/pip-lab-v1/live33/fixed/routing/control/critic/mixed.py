"""Crossed impact estimates with and without the public Build field whitelist."""
from hashlib import sha256
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
ORIGINAL = HERE.parent / "first/dispatcher.py"
H = runpy.run_path(str(HERE / "harness.py"))
require = H["require"]
CASES = {
    "high_ratio": (.1, "0.02"),
    "high_points": (2., "0.001"),
    "inconsistent_below_cap": (.1, "0.002"),
    "consistent": (.1, "0.001"),
    "sub_float_overage": (1., "0.01000000000000000001"),
    "sub_float_disagreement": (.1, "0.001000000000000000001"),
    "missing_magnitude": (.1, None),
    "boolean_magnitude": (.1, True),
    "wrong_type": (.1, .001),
    "nonfinite": (.1, "NaN"),
    "bad_exponent": (.1, "1e-"),
    "bad_primary": (False, "0.001"),
    "signed_match": (-.1, "0.001"),
}


def results(path, whitelist=True):
    env = H["environment"](path=path, whitelist=whitelist)
    accepted = {"Order": [], "Build": []}
    for name, (points, ratio) in CASES.items():
        for method in accepted:
            result = H["exercise"](env, method, reverse_fields=dict(priceImpact=points,
                                                                   priceImpactPct=ratio))
            require(result.starts == [0, 2_100_000_000], "unexpected number of synthetic starts")
            if result.row.quote_full:
                accepted[method].append(name)
            else:
                require(result.row.quote_usdc_price is None and result.row.entry_quote_raw is None
                        and result.row.return_quote_raw is None, "partial after impact veto")
    return accepted


def baseline():
    require(sha256(ORIGINAL.read_bytes()).hexdigest() ==
            "ed8d038ed20dbf010ecf8a9efd04257b5e507724f5c3fcc97b909fdefab9f6c3", "first changed")
    stub, projection = results(ORIGINAL, False), results(ORIGINAL)
    order = ["high_ratio", "inconsistent_below_cap", "consistent", "sub_float_overage",
             "sub_float_disagreement", "missing_magnitude", "boolean_magnitude", "wrong_type",
             "nonfinite", "bad_exponent", "signed_match"]
    simple_build = ["high_points", "inconsistent_below_cap", "consistent",
                    "sub_float_disagreement", "bad_primary", "signed_match"]
    require(stub == {"Order": order, "Build": simple_build},
            ("original decoder stub", stub))
    require(projection == {"Order": order, "Build": []}, ("projected public keys", projection))
    return dict(original_order_accepts=order, build_stub_accepts=stub["Build"],
                build_allowed_key_accepts=projection["Build"])


def check():
    before = baseline()
    actual = results(HERE.parent / "dispatcher.py")
    require(actual == {"Order": ["consistent", "signed_match"], "Build": []}, ("revised impact checks", actual))
    return dict(cases_per_method=len(CASES), original_conflicts_accepted=len(before["original_order_accepts"])-2,
                revised_conflicts_accepted=0, mixed_fields_never_valid_build=True, network_requests=0)


if __name__ == "__main__":
    print(check())
