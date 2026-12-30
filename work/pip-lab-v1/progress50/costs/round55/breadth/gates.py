"""PIP-410. Preserve each assessed review's exact original spending ceiling."""

from datetime import datetime
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction


CAP = Fraction(62, 100)


def _money(raw):
    if type(raw) is not str or not raw or raw != raw.strip():
        raise ValueError("missing dollar value")
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise ValueError("invalid dollar value") from None
    if not value.is_finite() or value < 0:
        raise ValueError("negative or nonfinite dollar value")
    return value


def _assessed(reviews):
    records = []
    seen = set()
    cases = set()
    for row in reviews:
        status = row.get("status")
        if status in ("blank", "busy", "late"):
            continue
        if type(status) is not str or not status:
            raise ValueError("unknown review status")
        cases.add(tuple(row.get(field) for field in ("window", "feed", "micro")))
        stamp = row.get("decision")
        if type(stamp) is not str or not stamp.endswith("Z"):
            raise ValueError("missing UTC decision")
        when = datetime.fromisoformat(stamp)
        if when in seen or when.hour % 6 or when.minute or when.second or when.microsecond:
            raise ValueError("duplicate or off-grid review")
        seen.add(when)
        available, cap = _money(row.get("available")), _money(row.get("cap"))
        balance, original = Fraction(available), Fraction(cap)
        if original != min(CAP, balance / 10):
            raise ValueError("recorded cap disagrees with available cash")
        # Multiplication by ten and cancellation must preserve every decimal
        # place, even when the caller has selected a low precision context.
        with localcontext() as ctx:
            ctx.prec = max(1, available.adjusted() + 1) + max(
                0, -available.as_tuple().exponent, -cap.as_tuple().exponent
            ) + 2
            slack = available - 10 * cap
        if Fraction(slack) != balance - 10 * original or slack < 0:
            raise ValueError("inexact review slack")
        records.append((when, stamp, balance, original, slack))
    if not records or len(cases) != 1:
        raise ValueError("expected one case with assessed reviews")
    return sorted(records)


def bound(reviews, fee_micro: int):
    """Return the guaranteed count, tightest review and first change at N+1."""
    if type(fee_micro) is not int or fee_micro <= 0:
        raise ValueError("a positive integer fee in millionths is required")
    records = _assessed(reviews)
    fee = Fraction(fee_micro, 1_000_000)
    tight = min(records, key=lambda item: item[4])
    maximum = Fraction(tight[4]) // fee

    def first_change(count):
        upfront = count * fee
        for _, stamp, balance, original, _ in records:
            if min(CAP, (balance - upfront) / 10) != original:
                return stamp
        return None

    if first_change(maximum) is not None:
        raise ArithmeticError("last guaranteed count changed a review")
    first = first_change(maximum + 1)
    if first is None:
        raise ArithmeticError("next count did not change any review")
    return dict(gate_max=maximum, gate_first=first, gate_slack=tight[4], gate_tight=tight[1])


def tests():
    def row(hour, available, cap="0.62", status="bought"):
        return dict(window="full", feed="kucoin", micro="200",
                    decision=f"2025-08-01T{hour:02d}:00Z",
                    available=available, cap=cap, status=status)

    a, b = row(0, "6.20179", status="close"), row(6, "6.20120")
    early, late = a["decision"], b["decision"]
    cases = [
        ([a, b], 600, 2, "0.00120", late, early),  # first change precedes tightest
        ([b, a], 600, 2, "0.00120", late, early),
        ([row(0, "8")], 30_000, 60, "1.80", early, early),
        ([row(0, "6.2000000")], 600, 0, "0", early, early),
        ([row(0, "5.9999", "0.59999")], 600, 0, "0", early, early),
        ([row(0, "6.201199999999999999999999999999999999")],
         600, 1, "0.001199999999999999999999999999999999", early, early),
        ([row(0, "6.230001"), row(6, "6.230000", status="open")],
         30_000, 1, "0.030000", late, early),
        ([row(6, "6.23"), row(0, "6.23")], 30_000, 1, "0.03", early, early),
        ([row(0, "6.23"), row(6, "6.20")], 30_000, 0, "0", late, late),
        ([row(0, "", "", "blank"), b, row(12, "0", "", "busy"),
          row(18, "", "", "late")], 600, 2, "0.0012", late, late),
    ]
    for reviews, fee, maximum, slack, tight, first in cases:
        got = bound(reviews, fee)
        expected = dict(gate_max=maximum, gate_slack=Decimal(slack), gate_tight=tight,
                        gate_first=first)
        if got != expected or type(got["gate_slack"]) is not Decimal or type(got["gate_max"]) is not int:
            raise AssertionError((got, expected))
    bad = [
        ([], 600), ([row(0, "", "", "busy")], 600),
        ([a], 0), ([a], -1), ([a], True), ([a], "600"),
        ([a, a], 600), ([a, b | {"feed": "binance"}], 600),
        ([row(1, "8")], 600), ([a | {"decision": "unknown"}], 600),
        ([row(0, "7", "0.6199")], 600), ([row(0, "6.19", "0.62")], 600),
        ([row(0, "", "0")], 600), ([row(0, "NaN")], 600), ([row(0, "8", "")], 600),
        ([row(0, "-1", "-0.1")], 600), ([row(0, "8", "Infinity")], 600),
    ]
    for rows, fee in bad:
        try:
            bound(rows, fee)
        except ValueError:
            continue
        raise AssertionError(("invalid review accepted", rows, fee))
    return len(cases) + len(bad)
