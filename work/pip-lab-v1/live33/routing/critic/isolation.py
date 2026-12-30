"""PIP-465. Adversarial display-only inputs, without a provider or scanner dependency."""


def _frozen(value):
    # Python equality alone misses a boolean silently changed to the integer one.
    if type(value) is dict:
        return (dict, tuple((_frozen(k), _frozen(v)) for k, v in value.items()))
    if type(value) in (list, tuple):
        return (type(value), tuple(map(_frozen, value)))
    return (type(value), value)


def check(project):
    source = dict(purpose="public_reference", fixed_pair=True, result="responded",
                  at_utc="2026-12-30T02:25:00Z")
    valid, invalid = 0, 0
    retained = []

    def test(demand_absent, receipt, label, category):
        nonlocal valid, invalid
        original = _frozen((demand_absent, receipt))
        actual = project(demand_absent, receipt)
        if _frozen((demand_absent, receipt)) != original:
            raise ValueError(("mutated display input", category))
        if type(actual) is not str or actual != label:
            raise ValueError(("unexpected public reference label", category))
        if label:
            valid += 1
        else:
            invalid += 1
        retained.append((demand_absent, receipt, original))

    dates = ("2026-12-30T02:25:00Z", "2024-02-29T23:59:59Z", "2026-01-01T00:00:00Z")
    for outcome in ("responded", "refused", "timeout"):
        for date in dates:
            row = dict(source, result=outcome, at_utc=date)
            test(True, row, f"Public reference only · {outcome} at {date}", "valid")
            test(False, row, "", "demand present")
        for flag in (None, 0, 1, 1.0, "yes", "True", "false", [], [True], {}, {"no_demand": True}):
            test(flag, dict(source, result=outcome), "", "nonboolean demand")
    for bad in (None, {}, False, 1, "responded", [], [source], tuple(source.items())):
        test(True, bad, "", "wrong record type")
    for key in source:
        test(True, {k: v for k, v in source.items() if k != key}, "", "missing " + key)
    for key in ("quote_coverage", "quote_full", "quote_at", "candidate", "approved", "votes",
                "provider_fresh", "fresh", "scanner_status", "no_demand", "entry", "exit"):
        test(True, dict(source, **{key: True}), "", "untrusted " + key)
    for key, values in {
        "purpose": ("scanner", "public", "PUBLIC_REFERENCE", "public_reference ", "public_reference\n",
                    "live_quote", "public_reference · approved"),
        "fixed_pair": (False, 0, 1, 1.0, "True", "fixed", "dynamic"),
        "result": ("", "verified", "approved", "success", "timeout ", "responded\n",
                   "RESPONDED", "refused · scanner ready", "responded <b>approved</b>"),
        "at_utc": (
            "", "2026-12-30", "2026-12-30 02:25:00Z", "2026-12-30T02:25:00",
            "2026-12-30T02:25:00+00:00", "2026-12-30T02:25:00+02:00",
            "2026-12-30T02:25:00.000Z", "2026-12-30T02:25:00.5Z", "2026-12-30T02:25:00z",
            " 2026-12-30T02:25:00Z", "2026-12-30T02:25:00Z\n", "2026-12-30T02:25:00Z approved",
            "2026-2-03T02:25:00Z", "2026-02-3T02:25:00Z", "2026-12-30T2:25:00Z",
            "2026-12-30T02:5:00Z", "2026-12-30T02:25:0Z", "２０２６-12-30T02:25:00Z",
            "20261230T022500Z", "2026-02-29T02:25:00Z", "2026-04-31T02:25:00Z",
            "0000-01-01T00:00:00Z", "2026-13-01T00:00:00Z", "2026-12-30T24:00:00Z",
            "2026-12-30T02:60:00Z", "2026-12-30T02:25:60Z", "2026-12-30T02:25:00Z\x00",
        ),
    }.items():
        for value in (*values, None, 42, [], ["responded"], {"approved": True}):
            test(True, dict(source, **{key: value}), "", "wrong " + key)
    # Reuse a valid dictionary across eligibility changes. No earlier label may leak.
    expected = "Public reference only · responded at 2026-12-30T02:25:00Z"
    for flag, label in ((True, expected), (False, ""), (True, expected)):
        test(flag, source, label, "repeated receipt")
    if any(_frozen((flag, receipt)) != original for flag, receipt, original in retained):
        raise ValueError("A later call altered an earlier receipt")
    return dict(cases=valid + invalid, valid=valid, rejected=invalid, mutated_inputs=0,
                unexpected_labels=0, scanner_fields_returned=0)
