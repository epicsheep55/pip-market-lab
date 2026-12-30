"""Point-in-time arithmetic check of a single normalized synthetic purchase.

Only source balances, the deposit receipt and ordered releases enter the
calculation. Evidence authenticity and rule validation are separate checks.
"""
from bisect import bisect_right
from calendar import monthrange
from datetime import datetime, UTC


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _fields(actual, **expected):
    for key, value in expected.items():
        _require(type(actual[key]) is type(value) and actual[key] == value,
                 f"incorrect {key}")


def _utc(value):
    _require(type(value) is str and len(value) == 20 and value.endswith("Z"), "UTC second")
    stamp = datetime.fromisoformat(value)
    _require(stamp.isoformat() == value[:-1] + "+00:00", "noncanonical UTC second")
    return stamp


def _money(amount):
    _require(type(amount) is int and amount >= 0, "invalid micro-dollar amount")
    return amount


def verify(envelope, report):
    """Return None for agreement, or raise ValueError. No data is modified."""
    try:
        _verify(envelope, report)
    except (KeyError, TypeError, IndexError, OverflowError, AttributeError) as exc:
        raise ValueError("malformed synthetic record or report") from exc


def _verify(envelope, report):
    case, refunds = envelope["case"], envelope["refunds"]
    row, = case["rows"]
    start, cutoff = _utc(case["rule"]["start"]), _utc(case["as_of"])
    entry = _utc(row["entry"])
    before, at_buy, at_sale = map(_money, (row["before"], row["after_entry"], row["after"]))
    deposit = _money(case["receipts"][row["costs_ref"]]["items"]["refundable_setup"]["amount"])
    buy = before - at_buy
    _require(before == 8_000_000 and 0 <= deposit <= buy and buy > 0, "entry funding")
    _require(start <= entry <= cutoff and row["status"] in ("open", "closed"), "trade bounds")
    closed = row["status"] == "closed"
    sale = _utc(row["exit"]) if closed else None
    proceeds = _money(at_sale - at_buy)
    if closed:
        _require(entry < sale <= cutoff, "sale bounds")
    else:
        _require(row["exit"] is None and not refunds and not proceeds, "open funds released")
    claims = envelope["claims"]
    _require(len(claims) == int(deposit > 0), "unexpected deposit claim count")
    if deposit:
        _fields(claims[0], trade_id=row["id"], refundable_setup=deposit)

    # Index the actual releases only. Never count a claim or its due date as cash.
    keys, credits, ids = [], [0], set()
    expected = [(row["entry"], "buy", buy)]
    if closed:
        expected.append((row["exit"], "sell", proceeds))
    for seq, refund in enumerate(refunds, 2):
        _fields(refund, sequence=seq, trade_id=row["id"], rule=row["rule"])
        instant, amount = _utc(refund["at"]), _money(refund["amount"])
        _require(refund["id"] not in ids and amount > 0, "duplicate or empty release")
        ids.add(refund["id"])
        _require((keys[-1][0] if keys else sale) <= instant <= cutoff, "refund bounds")
        keys.append((instant, seq))
        credits.append(credits[-1] + amount)
        _require(credits[-1] <= deposit, "over-refund")
        expected.append((refund["at"], "refund", amount))

    def snapshot(instant, seq):
        """Tuple ordering distinguishes a sale and later credits in its second."""
        if (instant, seq) < (entry, 0):
            return before, 0, 0
        if not closed or (instant, seq) < (sale, 1):
            return at_buy, deposit, 0
        returned = credits[bisect_right(keys, (instant, seq))]
        return at_sale + returned, deposit - returned, returned

    events = report["events"]
    _require(type(events) is list and len(events) == len(expected), "event count")
    for seq, (stamp, kind, amount) in enumerate(expected):
        cash, reserve, _ = snapshot(_utc(stamp), seq)
        _fields(events[seq], at=stamp, sequence=seq, kind=kind, amount=amount,
                cash=cash, reserved=reserve)
    cash, reserve, returned = snapshot(cutoff, len(expected))
    _fields(report, cash=cash, reserved=reserve, returned=returned, refunds=len(refunds),
            outstanding=0 if closed else buy, completed=int(closed), open=int(not closed),
            held=not closed or reserve > 0, synthetic=True, live_authority=False, verified_trades=0)

    months = report["months"]
    _require(type(months) is list, "expected monthly records")
    first, final = start.year*12 + start.month-1, cutoff.year*12 + cutoff.month-1
    _require(len(months) == final-first+1, "month count")
    for number, item in enumerate(months, first):
        year, index = divmod(number, 12)
        month = index+1
        left = datetime(year, month, 1, tzinfo=UTC)
        right = datetime(year, month, monthrange(year, month)[1], 23, 59, 59, tzinfo=UTC)
        end = min(right, cutoff)
        opening, _, prior = snapshot(left, -1)
        closing, held, released = snapshot(end, len(expected))
        _fields(item, month=left.date().isoformat()[:7], full=start <= left and right <= cutoff,
                opening_cash=opening, purchases=buy if left <= entry <= end else 0,
                sale_proceeds=proceeds if closed and left <= sale <= end else 0,
                refunds=released-prior, closing_cash=closing, closing_refundable=held)
