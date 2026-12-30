"""Cash continuity for synthetic, single-position paper records in signal order."""
from collections.abc import Mapping
from datetime import datetime
import re


_START = 8_000_000
_FIELDS = frozenset(("id", "signal", "entry", "exit", "before", "after_entry", "after", "status"))
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _instant(value):
    if not isinstance(value, str) or not _UTC.fullmatch(value):
        raise ValueError("expected a UTC timestamp in whole seconds")
    return datetime.fromisoformat(value)


def _money(value):
    if type(value) is not int or value < 0:
        raise ValueError("cash must be a nonnegative integer in millionths of a dollar")
    return value


def summarize(rows):
    """Carry stated cash, without inferring a quote, charging fees or valuing a position.

    A missed signal during a purchase uses cash available at that instant.
    A funded observation must begin after the preceding trade settles. An
    unresolved purchase blocks every further purchase, including replacements.
    Evidence, rule timing and cost checks are separate.
    """
    if isinstance(rows, (str, bytes, Mapping)):
        raise ValueError("expected a series of normalized receipts")
    try:
        observations = iter(rows)
    except TypeError:
        raise ValueError("expected a series of normalized receipts") from None

    cash = _START
    completed = outstanding = 0
    missed_ids, open_ids = [], []
    ids = set()
    previous_signal = pending = None
    for row in observations:
        if not isinstance(row, Mapping) or not _FIELDS.issubset(row):
            raise ValueError("missing ledger fields")
        key = row["id"]
        if not isinstance(key, str) or not key.strip() or key in ids:
            raise ValueError("missing or repeated receipt ID")
        ids.add(key)
        signal = _instant(row["signal"])
        if previous_signal is not None and signal <= previous_signal:
            raise ValueError("signals must be strictly increasing")
        previous_signal = signal

        # Never let an intervening miss spend a future sale's proceeds.
        available = cash
        if pending is not None:
            bought, sold, unspent, final_cash = pending
            if sold is not None and sold <= signal:
                cash = available = final_cash
                pending = None
            elif bought <= signal:
                available = unspent
        before, after = _money(row["before"]), _money(row["after"])
        if before != available:
            raise ValueError("cash does not carry forward")

        status = row["status"]
        if status == "missed":
            if any(row[name] is not None for name in ("entry", "exit", "after_entry")) or after != before:
                raise ValueError("a missed signal cannot move cash or record a trade")
            missed_ids.append(key)
            continue
        if status not in ("open", "closed"):
            raise ValueError("unknown receipt status")
        if pending is not None:
            raise ValueError("new funded observation before settlement")
        entry = _instant(row["entry"])
        unspent = _money(row["after_entry"])
        if entry <= signal or unspent >= before:
            raise ValueError("a purchase requires a later entry and a positive debit")
        if status == "open":
            if row["exit"] is not None or after != unspent:
                raise ValueError("an unresolved sale cannot release any cash")
            outstanding = before - unspent
            open_ids.append(key)
            sale = None
        else:
            sale = _instant(row["exit"])
            if sale < entry:
                raise ValueError("sale precedes purchase")
            completed += 1
        pending = (entry, sale, unspent, after)

    if pending is not None:
        cash = pending[3]
    return dict(completed=completed, missed=len(missed_ids), open=len(open_ids),
                cash=cash, outstanding=outstanding, missed_ids=missed_ids, open_ids=open_ids)
