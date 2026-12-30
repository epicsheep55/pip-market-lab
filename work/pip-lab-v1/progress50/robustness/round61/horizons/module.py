"""Audit review clocks, admission order, exposure and settlement on recorded lots."""
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product

STARTS = {"full": datetime.fromisoformat("2025-08-01T00:00Z"),
          "restart": datetime.fromisoformat("2026-08-01T00:00Z")}
END = datetime.fromisoformat("2026-12-01T00:00Z")
H = timedelta(hours=1)
FEEDS = ("kucoin", "binance")
KEYS = tuple(product(STARTS, FEEDS, FEEDS, ("0", "200")))


def stamp(t):
    return t.isoformat(timespec="minutes").replace("+00:00", "Z")


def review_status(symbol, decision, through):
    if not symbol:
        return "blank"
    if through is not None and decision <= through:
        return "busy"
    if decision + 73 * H >= END:
        return "late"
    return None


def duration(decision, sale):
    entry = decision + H
    exit_time = datetime.fromisoformat(sale["exit"])
    if (sale["entry"] != stamp(entry) or exit_time.utcoffset() != timedelta(0)
            or exit_time.minute or exit_time.second or exit_time.microsecond
            or not entry <= exit_time < END):
        raise ValueError("Invalid entry or sale hour")
    elapsed = (exit_time - entry) // H
    stopped = sale["reason"] == "stop"
    if not ((stopped and elapsed < 72) or (sale["reason"] == "time" and elapsed == 72)):
        raise ValueError("Stops end at D+72 and D+73 is reserved for timed sales")
    return exit_time, elapsed + int(stopped), stopped


def audit(window, case):
    start = STARTS[window]
    reviews, sales = case["reviews"], case["sales"]
    if len(reviews) != (END - start) // (6 * H):
        raise ValueError("Missing or additional review")
    busy = late = stops = timed = hours = first = last = overlap = 0
    occupied, through, free = set(), None, D(8)
    for i, row in enumerate(reviews):
        d = start + i * (6 * H)
        if row["decision"] != stamp(d):
            raise ValueError("Incorrect UTC decision grid")
        status = row["status"]
        required = review_status(row["symbol"], d, through)
        if required is not None:
            if status != required:
                raise ValueError("Blank, occupancy or truncation priority changed")
            busy += required == "busy"
            late += required == "late"
            continue
        if status in ("open", "close"):
            continue
        if status != "bought" or timed + stops >= len(sales):
            raise ValueError("Unresolved review or purchase")
        sale = sales[timed + stops]
        if (sale["decision"], sale["symbol"]) != (row["decision"], row["symbol"]):
            raise ValueError("Sale has no matching purchase")
        through, length, stopped = duration(d, sale)
        stops += stopped
        timed += not stopped
        first += stopped and length == 1
        last += stopped and length == 72
        hours += length
        span = set(range(i * 6 + 1, i * 6 + 1 + length))
        overlap += len(occupied & span)
        occupied.update(span)
        debit, credit, net = (D(sale[k]) for k in ("debit", "credit", "net"))
        if (not all(v.is_finite() for v in (debit, credit, net)) or not D(0) < debit <= free
                or credit < 0 or credit - debit != net):
            raise ValueError("Invalid purchase funding or incomplete settlement")
        free = free - debit + credit
        if free != D(sale["settled"]):
            raise ValueError("Cash after sale differs from ledger")
    if len(sales) != stops + timed or free != D(case["cash"]) or overlap or hours != len(occupied):
        raise ValueError("Unmatched sale, terminal cash discrepancy or overlapping exposure")
    return dict(busy=busy, late=late, stops=stops, time=timed, holding_hours=hours,
                overlap=overlap, entry_stops=first, last_bar_stops=last)


def analyze(cases):
    if set(cases) != set(KEYS):
        raise ValueError("Expected all 16 histories")
    picks, result = {}, {}
    for key in KEYS:
        window, signal, _, _ = key
        result["|".join(key)] = audit(window, cases[key])
        for row in cases[key]["reviews"]:
            if picks.setdefault((signal, row["decision"]), row["symbol"]) != row["symbol"]:
                raise ValueError("Signal changed with execution source, charge or restart")
    return result
