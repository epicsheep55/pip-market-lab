"""PIP-432. UTC hour coverage of recorded intervals, without any price calculation."""
from datetime import datetime
from itertools import product

FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
KEYS = tuple(product(("full", "restart"), FEEDS, FEES))


def _hour(stamp):
    if not isinstance(stamp, str) or len(stamp) != 17 or not stamp.endswith(":00Z"):
        raise ValueError("Expected UTC hour label")
    parsed = datetime.fromisoformat(stamp)
    if parsed.isoformat(timespec="minutes") != stamp[:-1] + "+00:00":
        raise ValueError("Noncanonical UTC hour")
    return int(parsed.timestamp()) // 3600


START = {"full": _hour("2025-08-01T00:00Z"), "restart": _hour("2026-08-01T00:00Z")}
END = _hour("2026-12-01T00:00Z")


def _group(rows):
    groups = {key: [] for key in KEYS}
    for row in rows:
        key = row["window"], row["feed"], row["micro"]
        if key not in groups:
            raise ValueError("Unknown calendar")
        groups[key].append(row)
    return groups


def _span(entry, exit_at, reason):
    hours = exit_at - entry
    if not ((reason == "time" and hours == 72) or (reason == "stop" and 0 <= hours < 72)):
        raise ValueError("Invalid labeled holding interval")
    return dict(low=range(entry, exit_at), high=range(entry, exit_at + (reason == "stop")),
                busy=range(entry, exit_at + 1))


def _account(key, sales, reviews, row):
    if row["missing"] != "0" or row["unresolved"] != "0" or row["problem"]:
        raise ValueError("Incomplete account")
    start = START[key[0]]
    labels = set()
    cover = dict(low=set(), high=set(), busy=set())
    funded = {}
    stops, last = 0, start-1
    for sale in sales:
        decision, entry, exit_at = (_hour(sale[k]) for k in ("decision", "entry", "exit"))
        if not (last < decision and start <= decision and decision % 6 == 0
                and entry == decision + 1 and entry + 72 < END):
            raise ValueError("Inconsistent clock, occupancy or deadline")
        spans = _span(entry, exit_at, sale["reason"])
        for level in cover:
            cover[level].update(spans[level])
        labels.add((entry, exit_at))
        stops += sale["reason"] == "stop"
        funded[decision] = sale["symbol"]
        last = exit_at
    if int(row["sales"]) != len(sales) or int(row["stops"]) != stops:
        raise ValueError("Settlements disagree")
    busy_reviews = 0
    for hour, review in zip(range(start, END, 6), reviews, strict=True):
        if _hour(review["decision"]) != hour:
            raise ValueError("Missing or reordered review")
        status, symbol = review["status"], review["symbol"]
        if ((status == "bought") != (hour in funded)
                or (hour in funded and symbol != funded[hour])
                or (status == "busy") != (bool(symbol) and hour in cover["busy"])):
            raise ValueError("Review and occupied hours disagree")
        busy_reviews += status == "busy"
    counts = {name: len(hours) for name, hours in cover.items()}
    if counts["high"] - counts["low"] != stops or counts["busy"] - counts["low"] != len(sales):
        raise ValueError("Overlap inside a single account")
    summary = dict(intervals=len(labels), stops=stops, busy_reviews=busy_reviews, **counts)
    return dict(labels=labels, **cover), summary


def _combine(series):
    """Intersection counts hours even when an account entered at a different time."""
    labels = [s["labels"] for s in series]
    common = set.intersection(*labels)
    exact = dict(low=set(), high=set(), busy=set())
    for entry, end in common:
        for kind, hours in _span(entry, end, "time" if end-entry == 72 else "stop").items():
            exact[kind].update(hours)
    result = dict(accounts=len(series), interval_rows=sum(map(len, labels)),
                  distinct_intervals=len(set.union(*labels)), common_intervals=len(common))
    for level in exact:
        sets = [s[level] for s in series]
        shared = set.intersection(*sets)
        if not exact[level] <= shared:
            raise ValueError("Common interval disagrees with hour coverage")
        result[level] = dict(account_sum=sum(map(len, sets)), union=len(set.union(*sets)),
                             shared=len(shared), from_common_intervals=len(exact[level]),
                             shared_other_labels=len(shared - exact[level]))
    return result


def proof(sales, reviews, accounts, agreement):
    if (agreement["hold_hours"] != 72 or agreement["entry_delay_hours"] != 1 or
            agreement["missing"] or agreement["unresolved"] or
            agreement["verified"] != dict(Accounts=len(accounts), Reviews=len(reviews), Sales=len(sales))):
        raise ValueError("Agreement mismatch")
    by_sale, by_review, by_account = map(_group, (sales, reviews, accounts))
    views, counts = {}, {}
    for key in KEYS:
        account, = by_account[key]
        views[key], counts["|".join(key)] = _account(key, by_sale[key], by_review[key], account)
    groups = {window: _combine([views[key] for key in KEYS if key[0] == window]) for window in START}
    groups["all"] = _combine(list(views.values()))
    return dict(accounts=counts, groups=groups,
                note="UTC hours from entry through the hour before exit. High includes the stop bucket "
                     "because the intrahour stop instant is unknown. Busy includes every exit bucket. "
                     "Shared means every account in the group. Exact labels use only entry and exit. "
                     "Busy reviews count occupied nominations and exclude blanks. Hour totals overlap.")
