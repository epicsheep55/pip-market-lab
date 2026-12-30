"""Compare booked settlements on the same dates without repricing any trade."""
from decimal import Decimal as D, InvalidOperation
from itertools import product

START = "2026-08-01T00:00Z"
END = "2026-12-01T00:00Z"
PAIRS = tuple(product(("kucoin", "binance"), ("0", "200"),
                      ("daily", "continuation")))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def compare(full, restart):
    """Use fixed-width UTC timestamps as supplied in the source tables."""
    def split(rows, restarted):
        book, carried = {}, {}
        for row in rows:
            entry, exit_time = row["entry"], row["exit"]
            require(row["decision"] < entry <= exit_time < END, "invalid chronology")
            require(not restarted or row["decision"] >= START, "pre-restart decision")
            if exit_time < START:
                continue
            key = row["decision"], row["symbol"]
            target = carried if entry < START else book
            require(key not in book and key not in carried, "duplicate decision")
            target[key] = D(row["net"])
        require(len(carried) <= 1, "multiple open positions at boundary")
        return book, carried

    a, carried = split(full, False)
    b, _ = split(restart, True)
    overlap = a.keys() & b.keys()
    crossing = sum(carried.values(), D(0))
    tail = crossing + sum(a.values(), D(0))
    fresh_start = sum(b.values(), D(0))
    delta = tail - fresh_start
    shared_delta = sum((a[k] - b[k] for k in overlap), D(0))
    unique_delta = sum(a[k] for k in a.keys() - overlap) - sum(b[k] for k in b.keys() - overlap)
    require(delta == crossing + shared_delta + unique_delta, "unexplained difference")
    return dict(carried=len(carried), carried_net=str(crossing), same=len(overlap),
                full_only=len(a) - len(overlap), restart_only=len(b) - len(overlap),
                tail_net=str(tail), restart_net=str(fresh_start),
                tail_minus_restart=str(delta))


def check(accounts, sales, reviews):
    results = []
    try:
        def group(rows):
            data = {(*p, w): [] for p in PAIRS for w in ("full", "restart")}
            for r in rows:
                if r["signal"] == r["execution"]:
                    data[r["signal"], r["micro"], r["mode"], r["window"]].append(r)
            return data

        ledger, trades, slots = map(group, (accounts, sales, reviews))
        for feed, fee, mode in PAIRS:
            pair = feed, fee, mode
            calendars, totals = [], []
            for window, expected in (("full", 1948), ("restart", 488)):
                key = (*pair, window)
                account, = ledger[key]
                records = trades[key]
                require(int(account["missing"]) == int(account["unresolved"]) == 0,
                        "incomplete ledger")
                require(len(records) == int(account["sales"]), "sale count")
                require(len(slots[key]) == len({r["decision"] for r in slots[key]}) == expected,
                        "review count")
                bought = {(r["decision"], r["symbol"]) for r in slots[key] if r["status"] == "bought"}
                require(len(bought) == len(records) and
                        bought == {(r["decision"], r["symbol"]) for r in records}, "purchase mismatch")
                calendars.append({r["decision"]: r["symbol"] for r in slots[key]
                                  if START <= r["decision"] < END})
                prior = sum((D(r["net"]) for r in records if r["exit"] < START), D(0))
                totals.append(D(account["cash"]) - D(8) - prior)
            require(calendars[0] == calendars[1] and len(calendars[1]) == 488, "calendar mismatch")
            row = compare(trades[(*pair, "full")], trades[(*pair, "restart")])
            require([D(row["tail_net"]), D(row["restart_net"])] == totals, "settled totals")
            results.append(dict(feed=feed, micro=int(fee), mode=mode, **row))
    except (KeyError, ValueError, InvalidOperation, TypeError) as error:
        return dict(passed=False, checked=len(results), error=str(error))
    return dict(passed=True, checked=len(results), fresh_evidence=False,
                window="Overlapping Aug-Nov 2026 settlements UTC", results=results)
