"""Walk one unchanged round51 sequence until the first different assessed cap."""
from datetime import datetime, timedelta
from decimal import Decimal as D, Inexact, InvalidOperation, localcontext


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _amount(row, name):
    field = row.get(name)
    _require(type(field) is str and field.strip(), "Missing " + name)
    try:
        value = D(field)
    except InvalidOperation as exc:
        raise ValueError("Malformed " + name) from exc
    _require(value.is_finite(), "Nonfinite " + name)
    return value


def _utc(text):
    _require(type(text) is str and text.endswith("Z"), "Expected UTC")
    stamp = datetime.fromisoformat(text)
    _require(not (stamp.minute or stamp.second or stamp.microsecond), "Expected whole hours")
    return stamp


def walk(reviews, sales, fee_micro: int, count: int):
    """An assessed rejection can change before the first affected purchase."""
    _require(all(type(v) is int and v >= 0 for v in (fee_micro, count)), "Invalid failure charge/count")
    paid_micro = fee_micro * count
    if paid_micro > 8_000_000:
        return dict(status="short", first="", cash=None)
    with localcontext(prec=96) as ctx:
        ctx.traps[Inexact] = True
        paid = D(paid_micro) / 1_000_000
        cash = D(8) - paid
        pending = previous = None
        trades = iter(sales)

        def settle(row, balance):
            credit = _amount(row, "credit")
            _require(credit > 0 and credit - _amount(row, "debit") == _amount(row, "net"),
                     "Sale amounts disagree")
            balance += credit
            _require(balance + paid == _amount(row, "settled"), "Recorded settlement differs")
            return balance

        for review in reviews:
            label = review["decision"]
            clock = _utc(label)
            _require(previous is None or previous < clock, "Repeated or unordered review")
            previous = clock
            if pending is not None and pending[0] < clock:
                cash = settle(pending[1], cash)
                pending = None
            # The recorded balance already excludes any paid, unsettled debit.
            original = _amount(review, "available")
            _require(original == cash + paid and cash >= 0, "Recorded balance differs")
            status = review["status"]
            if status in ("blank", "busy", "late"):
                _require(review["cap"] == "", "Unexpected cap on unassessed review")
                _require(status != "busy" or pending is not None, "Unexplained occupied review")
                continue
            _require(status in ("close", "open", "bought") and pending is None,
                     "Unexpected or overlapping assessment")
            cap = _amount(review, "cap")
            _require(cap == min(D(".62"), original / 10), "Recorded cap differs")
            if min(D(".62"), cash / 10) != cap:
                return dict(status="changed", first=label, cash=None)
            if status != "bought":
                continue
            row = next(trades, None)
            _require(row is not None and row["decision"] == label and row["symbol"] == review["symbol"],
                     "Missing or unmatched purchase")
            entry, exit_time = _utc(row["entry"]), _utc(row["exit"])
            _require(entry == clock + timedelta(hours=1) and entry <= exit_time, "Invalid sale timing")
            debit = _amount(row, "debit")
            _require(0 < debit <= cap == _amount(row, "cap") and debit <= cash, "Unfunded purchase")
            cash -= debit
            pending = exit_time, row

        _require(next(trades, None) is None, "Unmatched sale")
        if pending is not None:
            cash = settle(pending[1], cash)
        return dict(status="gain" if cash > 8 else "no_gain", first="", cash=cash)


def tests():
    def at(h):
        return f"2026-05-01T{h:02d}:00Z"

    def review(h, status, available="8", cap=".62"):
        return dict(decision=at(h), symbol="X", status=status, available=available, cap=cap)

    def sale(h, exit_hour, debit=".50", credit=".53", balance="8.03"):
        return dict(decision=at(h), symbol="X", entry=at(h + 1), exit=at(exit_hour), cap=".62",
                    debit=debit, credit=credit, net=str(D(credit) - D(debit)), settled=balance)

    def complete(status, cash):
        return dict(status=status, first="", cash=D(cash))

    def changed(hour):
        return dict(status="changed", first=at(hour), cash=None)

    ledger = [review(0, "bought"), review(6, "busy", "7.50", ""), review(12, "open", "8.03")]
    fills = [sale(0, 6)]
    checks = {
        "zero attempts": walk(ledger, fills, 30_000, 0) == complete("gain", "8.03"),
        "free cancellations": walk(ledger, fills, 0, 10**8) == complete("gain", "8.03"),
        "one small fee": walk(ledger, fills, 600, 1) == complete("gain", "8.0294"),
        "last positive": walk(ledger, fills, 600, 49) == complete("gain", "8.0006"),
        "strict equality": walk(ledger, fills, 600, 50) == complete("no_gain", "8"),
        "one large fee": walk(ledger, fills, 30_000, 1) == complete("no_gain", "8"),
        "funded loss": walk(ledger, fills, 30_000, 2) == complete("no_gain", "7.97"),
        "62 cent equality": walk(ledger, fills, 30_000, 60) == complete("no_gain", "6.23"),
        "still affordable": walk(ledger, fills, 30_000, 61) == changed(0),
        "upfront shortage": walk(ledger, fills, 30_000, 267) ==
                            dict(status="short", first="", cash=None),
        "pending settled at end": walk(ledger[:1], fills, 600, 1) == complete("gain", "8.0294"),
        "same-hour sale": walk(ledger[:1], [sale(0, 1)], 600, 1) == complete("gain", "8.0294"),
        "exact funding empty": walk([review(0, "blank", cap="")], [], 1, 8_000_000)
                               == complete("no_gain", 0),
        "unassessed ignored": walk([review(0, "blank", cap=""), review(6, "late", cap="")],
                                    [], 30_000, 61) == complete("no_gain", "6.17"),
    }
    for status in ("close", "open"):
        # Avoid charging a refusal. The first changed cap occurs at the
        # refusal itself, so no later purchase can establish this guarantee.
        before = [review(0, "blank", cap=""), review(6, status), review(12, "bought")]
        checks[status] = walk(before, [sale(12, 13)], 30_000, 61) == changed(6)
    loss = sale(0, 6, ".6", ".4", "7.8")
    late = [review(0, "bought"), review(6, "blank", "7.4", ""), review(12, "close", "7.8")]
    checks["first change after sale"] = walk(late, [loss], 30_000, 54) == changed(12)
    checks["free does not rescue loss"] = walk(late, [loss], 0, 5000) == complete("no_gain", "7.8")
    for name, valid in checks.items():
        assert valid, name
    count = len(checks)
    for rev, sales, fee, n in (
        (ledger, fills, None, 1), (ledger, fills, -1, 0), (ledger, fills, 600, True),
        (ledger, fills, 600, -1), (ledger, [], 600, 0),
        (ledger, [dict(fills[0], settled="8.030001")], 600, 0),
        (ledger, [dict(fills[0], net=".029999")], 600, 1),
        (ledger, [dict(fills[0], debit="")], 600, 0),
        ([ledger[0], dict(ledger[1], available="8.03")], fills, 600, 0),
        ([dict(ledger[0], cap=".61")], fills, 600, 0),
        (ledger, fills * 2, 600, 0), (ledger[:2] + ledger[1:], fills, 600, 0),
    ):
        try:
            walk(rev, sales, fee, n)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Inconsistent synthetic record accepted")
    return count
