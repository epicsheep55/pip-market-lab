"""PIP-533. All values are invented. No files, clock or services required."""
from fractions import Fraction as F


def _terms(**changes):
    return dict(dict(base="gross", capital="100", entry_pct="1", pool_pct="10",
                     share_pct="20", cap="130", collection_pct="2", periods=3), **changes)


def _row(i, amount="1000", **changes):
    return dict(dict(period=i, gross=amount, refunds="0", exclusions="0",
                     due=i, paid_at=i, default_at=None), **changes)


def _invalid():
    for key in _terms():
        partial = _terms()
        del partial[key]
        yield "missing term " + key, partial, [_row(1)], 1
    for key in _row(1):
        partial = _row(1)
        del partial[key]
        yield "missing row " + key, _terms(), [partial], 1
    for key in ("pool_pct", "share_pct", "entry_pct", "collection_pct"):
        for x in ("-0.01", "100.01", "1%", "1e2", "NaN", "Infinity", True, 1, 1.0, None):
            yield f"{key} {x!r}", _terms(**{key: x}), [_row(1)], 1
    for key in ("entry_pct", "collection_pct"):
        yield "whole fee " + key, _terms(**{key: "100"}), [_row(1)], 1
    for key in ("cap", "capital"):
        for x in ("0", "-1", False, None):
            yield f"{key} {x!r}", _terms(**{key: x}), [_row(1)], 1
    for key in ("gross", "refunds", "exclusions"):
        for x in (None, "-1", True, 0, "NaN"):
            yield f"{key} {x!r}", _terms(), [_row(1, **{key: x})], 1
    for x in (0, -1, True, 1.0, "1"):
        yield f"term count {x!r}", _terms(periods=x), [_row(1)], 1
        yield f"row period {x!r}", _terms(), [_row(1, period=x)], 1
        yield f"due {x!r}", _terms(), [_row(1, due=x)], 1
    for x in (-1, True, 1.0, "1", None):
        yield f"as of {x!r}", _terms(), [_row(1)], x
    for kind, cases, when in (
        ("empty observed", [], 1),
        ("duplicate", [_row(1), _row(1)], 2),
        ("duplicate and gap", [_row(1), _row(3), _row(3)], 3),
        ("gap", [_row(1), _row(3)], 3),
        ("missing last", [_row(1), _row(2)], 3),
        ("future period", [_row(1), _row(2)], 1),
        ("beyond contract", [_row(i) for i in range(1, 5)], 4),
        ("reversed due", [_row(1), _row(2, due=1)], 2),
        ("paid early", [_row(1, due=2)], 1),
        ("early default", [_row(1, paid_at=None, due=2, default_at=1)], 1),
        ("future receipt", [_row(1, paid_at=2)], 1),
        ("future default", [_row(1, paid_at=None, default_at=2)], 1),
        ("contradiction", [_row(1, default_at=1)], 1),
        ("bool payment", [_row(1, paid_at=True)], 1),
        ("bool default", [_row(1, paid_at=None, default_at=True)], 1),
        ("perk as receipt", [_row(1, perk_usd="999999", paid_at=None)], 1),
        ("fabricated receipt", [_row(1, gross_paid="130", paid_at=None)], 1),
    ):
        yield kind, _terms(), cases, when
    yield "perk as capital", _terms(privilege_value="999999"), [_row(1)], 1
    yield "unsupported base", _terms(base="privilege"), [_row(1)], 1


def _valid():
    # Expected tuples are ordered by earning period. Money is pre-collection.
    yield "verified zero", _terms(), [_row(1, "0", paid_at=None)], 1, [("zero", 0)]
    yield "unproved", _terms(), [_row(1, paid_at=None)], 1, [("overdue", 0)]
    yield "due later", _terms(), [_row(1, paid_at=None, due=2)], 1, [("scheduled", 0)]
    yield "default", _terms(), [_row(1, paid_at=None, default_at=1)], 1, [("defaulted", 0)]
    for key in ("pool_pct", "share_pct"):
        yield "zero " + key, _terms(**{key: "0"}), [_row(1, paid_at=None)], 1, [("zero", 0)]
    full = _terms(pool_pct="100", share_pct="100", collection_pct="0", entry_pct="0")
    yield "all revenue", full, [_row(1, "1.25")], 1, [("paid", F(5, 4))]
    yield "fractional cent", _terms(collection_pct="99.99", entry_pct="99.99"), [
        _row(1, "0.01")], 1, [("paid", F(1, 5000))]
    yield "net zero", _terms(base="net"), [
        _row(1, "1", refunds="0.7", exclusions="0.3", paid_at=None)], 1, [("zero", 0)]
    yield "late receipt", _terms(periods=1), [_row(1, paid_at=4)], 4, [("paid", 20)]
    yield "ordered settlement", _terms(), [
        _row(1, "4000", paid_at=3), _row(2, "5000"), _row(3, "2000", paid_at=4)
    ], 4, [("paid", 30), ("paid", 100), ("capped", 0)]
    for state, default_at in (("defaulted", 1), ("overdue", None)):
        yield "unpaid does not consume cap " + state, _terms(), [
            _row(1, "10000", paid_at=None, default_at=default_at), _row(2, "3000")
        ], 2, [(state, 0), ("paid", 60)]
    for amount, expected in (("3499.99", F(349999, 5000)), ("3500", 70), ("3500.01", 70)):
        yield "cap boundary " + amount, _terms(), [_row(1, "3000"), _row(2, amount)], 2, [
            ("paid", 60), ("paid", expected)]


def _verify(result, terms, wanted):
    paid = sum(amount for _, amount in wanted)
    fraction = F(terms["collection_pct"]) / 100
    for name, amount in (("gross_paid", paid), ("cash_received", paid * (1 - fraction)),
                         ("cap_remaining", F(terms["cap"]) - paid)):
        assert type(result[name]) is F and result[name] == amount, name
    lines = result["details"]
    assert len(lines) == len(wanted)
    by_period = {line["period"]: line for line in lines}
    for i, (state, amount) in enumerate(wanted, 1):
        line = by_period[i]
        assert line["status"] == state, (i, line["status"], state)
        assert line["gross_paid"] == amount, (i, "gross")
        assert line["collection_fee"] == amount * fraction, (i, "deduction")
        assert line["cash_received"] == amount * (1 - fraction), (i, "cash")


def check(scenario):
    """Report every unexpected acceptance, rejection or inconsistent payment."""
    failures = []
    count = 0
    for name, terms, rows, as_of in _invalid():
        count += 1
        try:
            scenario(terms, rows, as_of)
        except ValueError:
            pass
        except Exception as exc:
            failures.append((name, type(exc).__name__))
        else:
            failures.append((name, "accepted"))
    for name, terms, rows, as_of, expected in _valid():
        count += 1
        try:
            result = scenario(terms.copy(), rows, as_of)
            _verify(result, terms, expected)
        except Exception as exc:
            failures.append((name, type(exc).__name__, str(exc)))
    if failures:
        raise AssertionError((count, failures))
    return count
