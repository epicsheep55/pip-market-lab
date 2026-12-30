"""Inert API checks. The proof flag is stipulated, never established here."""


def tests(audit) -> int:
    seed = (600_000, 595_560, 595_560, 610_000, "1", True)
    calls = 0

    def check(args, mark=None):
        nonlocal calls
        result = audit(*args)
        calls += 1
        if type(result) is not dict or any(
                k not in result or result[k] is not None
                for k in ("actual_fee", "setup", "eligibility", "profit")):
            raise AssertionError(("unsupported economic assignment", calls))
        if mark is None:
            if result["status"] != "hold" or result["mark"] is not None or result["par"] is not None:
                raise AssertionError(("incomplete evidence published", calls))
            return
        if result["status"] != "reference":
            raise AssertionError(("valid arithmetic lost", calls))
        for name, pair in (("par", (610_000, 640_000)), ("mark", mark)):
            values = result[name]
            if (type(values) is not dict or type(values["need95"]) is not int
                    or type(values["restore"]) is not int
                    or (values["need95"], values["restore"]) != pair
                    or values["risk_ok"] is not (args[3] >= pair[0])):
                raise AssertionError(("wrong rate comparison", calls, name))

    check(seed, (610_000, 640_000))
    for rate in ("0.9999999999999999", "1.0000000000000002"):
        check((*seed[:4], rate, True), (610_001, 640_001))
        check((*seed[:3], 610_001, rate, True), (610_001, 640_001))
    for field, invalid in enumerate((
        (None, 400_000, 500_000, 599_999, 600_001, 750_000, 600_000.0, True),
        (None, 0, False, 595_560.0, "595560", 595_559, 2**64),
        (None, 0, True, 595_560.0, "595560", 595_561, 600_000, 2**64),
        (None, 0, -1, True, 610_000.0, "610000", 2**64),
        (None, 1.0, True, "0.99499999999999", "1.00500000000001", "1.0000000000000001"),
        (None, 1, "true", False),
    )):
        for bad in invalid:
            row = list(seed)
            row[field] = bad
            check(row)
    # Equality alone cannot validate two malformed raw quantities.
    for invalid in (0, True, 2**64, 595_560.0):
        check((600_000, invalid, invalid, *seed[3:]))
    return calls
