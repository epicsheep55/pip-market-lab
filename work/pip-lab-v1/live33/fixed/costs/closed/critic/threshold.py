"""Par-only hypothetical hurdles. The study supplied no measured fee or return."""


def tests(fn) -> int:
    calls = 0
    for p in (400_000, 500_000, 600_000, 750_000):
        for gas in (3_000, 20_000, 30_000):
            if gas == 30_000 and p not in (400_000, 500_000):
                continue
            result = fn(p, gas)
            calls += 1
            if type(result) is not dict or set(result) != {"need95", "restore"}:
                raise AssertionError("unexpected monetary output")
            for name, parts in (("need95", 19), ("restore", 20)):
                gross = result[name]
                if type(gross) is not int:
                    raise AssertionError("raw integer required")
                # Test the returned integer and its predecessor by cash flow.
                for back, clears in ((gross - 1, False), (gross, True)):
                    net = (back - gas) - gas
                    if (20 * net >= parts * p) != clears:
                        raise AssertionError((p, gas, name, back, clears))
    invalid = [(600_000, 30_000), (750_000, 30_000)]
    for p in (0, -1, 499_999, 800_000, 820_000, True, 500_000.0, "500000", None):
        invalid.append((p, 20_000))
    for gas in (0, -1, 2_999, 3_001, 19_999, 20_001, 30_001, False, 3000.0, "3000", None):
        invalid.append((500_000, gas))
    for args in invalid:
        try:
            fn(*args)
        except ValueError:
            calls += 1
        else:
            raise AssertionError(("invalid threshold accepted", args))
    return calls
