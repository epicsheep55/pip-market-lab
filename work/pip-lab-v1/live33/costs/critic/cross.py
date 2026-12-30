"""Check the closed parser-to-watch illustration. No inference of real quotes."""

from copy import deepcopy


_SHA = "761607a7db0b0d06b1eec72a24ced0b36bff0958a802e07950c72d7c0b6cf1c9"
_LIMITS = dict(synthetic=True, live_authority=False, verified_trades=0)
_PARSER = dict(entry_quote_raw=500_000, tokens_quote_raw=992_600,
               reverse_input_raw=992_600, return_quote_raw=486_374, impact_pct="0.25")
_INVENTED = dict(entry_quote_raw=500_000, tokens_quote_raw=42,
                 reverse_input_raw=42, return_quote_raw=515_000, impact_pct="0.5")
_SOURCE = dict(_PARSER, requested_bps=74, reported_bps=74, **_LIMITS)


def _case(name, origin, assumed, gas, pair, verdict, amounts):
    # Independently stated figures, in microdollars at par.
    principal, debit, fees, net, needed, shortfall, full = amounts
    result = dict(_LIMITS, before_rent=True, assumed_par=True, coverage=assumed,
                  exact_half=assumed, verdict=verdict, principal=principal,
                  entry_with_fee_micro=debit, fees_micro=fees, net_micro=net,
                  need_back=needed, shortfall_micro=shortfall, restore_before_rent=full)
    return dict(scenario=name, origin=origin, assume_verified=assumed,
                age_ms=1000 if assumed else None, span_ms=1000 if assumed else None,
                gas=gas, pair=pair.copy(), result=result)


def _reference():
    # The parser supplied no time or verification. Only the last case changes prices.
    return dict(_LIMITS, source_sha256=_SHA, cases=[
        _case("parser_only", "execution", False, 20_000, _PARSER,
              "unavailable", (None,) * 7),
        _case("illustrative_calm", "execution", True, 20_000, _PARSER, "fails_95",
              (500_000, 520_000, 40_000, 446_374, 515_000, 28_626, 540_000)),
        _case("illustrative_other", "execution", True, 30_000, _PARSER, "fails_95",
              (500_000, 530_000, 60_000, 426_374, 535_000, 48_626, 560_000)),
        _case("invented_boundary", "invented", True, 20_000, _INVENTED, "meets_95",
              (500_000, 520_000, 40_000, 475_000, 515_000, 0, 540_000)),
    ])


def _same(actual, expected, path):
    if type(actual) is not type(expected):
        raise ValueError(path + " type")
    if type(expected) is dict:
        if any(type(k) is not str for k in actual) or actual.keys() != expected.keys():
            raise ValueError(path + " fields")
        for key, value in expected.items():
            _same(actual[key], value, path + "." + key)
    elif type(expected) is list:
        if len(actual) != len(expected):
            raise ValueError(path + " count")
        for i, item in enumerate(expected):
            _same(actual[i], item, f"{path}[{i}]")
    elif actual != expected:
        raise ValueError(path + " value")


def check(src: dict, cross: dict) -> int:
    """Compare exact decoded terms and the issued digest label. Caller checks file bytes."""
    _same(src, _SOURCE, "source")
    _same(cross, _reference(), "cross")
    return len(cross["cases"])


def tests() -> int:
    """Reject altered provenance or economics, even when a local recomputation might agree."""
    if check(_SOURCE.copy(), _reference()) != 4:
        raise AssertionError("incomplete control")
    attempts = 0

    def reject(src, report):
        nonlocal attempts
        try:
            check(src, report)
        except ValueError:
            attempts += 1
            return
        raise AssertionError(("accepted mutation", attempts + 1))

    for key, value in (("source_sha256", "0" * 64), ("synthetic", False),
                       ("live_authority", 0), ("verified_trades", 1)):
        reject(_SOURCE, dict(_reference(), **{key: value}))
    for key, value in (("requested_bps", 75), ("reported_bps", 73),
                       ("synthetic", 1), ("live_authority", True), ("verified_trades", False)):
        reject(dict(_SOURCE, **{key: value}), _reference())
    for key, value in (("entry_quote_raw", 500_001), ("tokens_quote_raw", 992_601),
                       ("reverse_input_raw", 992_599), ("return_quote_raw", 486_375),
                       ("impact_pct", "0.250")):
        # Changing the source and every derived parser row together cannot change the pin.
        report = _reference()
        for row in report["cases"][:3]:
            row["pair"][key] = value
        reject(dict(_SOURCE, **{key: value}), report)
        for i in range(4):
            report = _reference()
            report["cases"][i]["pair"][key] = value
            reject(_SOURCE, report)

    for i, field, value in (
        (0, "assume_verified", True), (0, "age_ms", 1000), (0, "span_ms", 1000),
        (0, "result", _reference()["cases"][1]["result"]),
        (1, "origin", "invented"), (1, "assume_verified", False),
        (1, "age_ms", 1001), (1, "span_ms", 999), (2, "gas", 20_000),
        (2, "scenario", "illustrative_calm"), (3, "origin", "execution"),
        (3, "scenario", "parser_only"), (3, "pair", _PARSER.copy()),
    ):
        report = _reference()
        report["cases"][i][field] = value
        reject(_SOURCE, report)

    for i, row in enumerate(_reference()["cases"]):
        for key, value in row["result"].items():
            report = _reference()
            changed = {bool: lambda: not value, int: lambda: value + 1,
                       str: lambda: "approved", type(None): lambda: 0}
            report["cases"][i]["result"][key] = changed[type(value)]()
            reject(_SOURCE, report)
    report = _reference()
    report["cases"].reverse()
    reject(_SOURCE, report)
    report = _reference()
    report["cases"].pop()
    reject(_SOURCE, report)
    report = _reference()
    report["cases"].append(deepcopy(report["cases"][1]))
    reject(_SOURCE, report)
    report = _reference()
    report["cases"][0]["receipt"] = True
    reject(_SOURCE, report)
    return attempts
