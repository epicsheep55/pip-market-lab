"""Bound exposure for each matched decision by the latest eligible constituent."""
from datetime import datetime, timedelta
from itertools import product
from typing import NamedTuple


START = datetime(2025, 8, 1)
RESTART = datetime(2026, 8, 1)
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
PHASES = ("00", "06", "12", "18")
COINS = {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def hour(label):
    t = datetime.fromisoformat(label).replace(tzinfo=None)
    require(not t.minute and stamp(t) == label, "not an exact UTC hour")
    return t


class Event(NamedTuple):
    entry: datetime
    bound: datetime
    parity: str
    nominee: str
    eligible: set
    timed: set
    last_stops: set


def event(row):
    d = hour(row["decision"])
    entry, scheduled = d + HOUR, d + 25 * HOUR
    require(START <= d and scheduled < END and row["phase"] in PHASES
            and row["phase"] == f"{d.hour:02d}", "wrong phase or horizon")
    require(row["parity"] == str((d - START).days % 2)
            and row["restart"] == str(int(d >= RESTART)), "wrong restart or day parity")
    require(row["missing"] == row["unresolved"] == "0" and set(row["terms"]) == COINS,
            "missing constituent or unresolved sale")
    eligible, timed, last_stops = set(), set(), set()
    bound = entry
    for coin, term in row["terms"].items():
        require(term["symbol"] == coin and all(term[k] == row[k] for k in ("decision", "feed", "micro")),
                "foreign term")
        if term["status"] != "ok":
            require(term["status"] in ("open", "close") and
                    not any(term[k] for k in ("entry", "exit", "reason")), "bad refusal")
            continue
        eligible.add(coin)
        require(term["entry"] == stamp(entry), "entry is not decision plus one hour")
        sale = hour(term["exit"])
        if term["reason"] == "time":
            require(sale == scheduled, "wrong timed exit")
            timed.add(coin)
            end = sale
        else:
            require(term["reason"] == "stop" and entry <= sale < scheduled, "stop outside holding")
            end = sale + HOUR
            if end == scheduled:
                last_stops.add(coin)
        bound = max(bound, end)
    pick = row["symbol"]
    require(pick in eligible and len(eligible) > 1 and row["status"] == "ok",
            "matched row lacks nominee or peers")
    peers = eligible - {pick}
    require(int(row["peers"]) == len(peers) and sorted(row["peer_symbols"].split()) == sorted(peers),
            "missing or extra peer")
    return Event(entry, bound, row["parity"], pick, eligible, timed, last_stops)


def intervals(events, spacing):
    result = dict(n=len(events), touches=0, same_coin_touches=0, constituent_touches=0,
                  bound_touches=0, last_stop_bounds=0, overlaps=0, stops=0, picked_stops=0,
                  holdings=0, min_spacing_hours=None)
    previous = None
    for current in events:
        result["stops"] += len(current.eligible) - len(current.timed)
        result["picked_stops"] += int(current.nominee not in current.timed)
        result["holdings"] += len(current.eligible)
        if previous is not None:
            gap = (current.entry - previous.entry) // HOUR
            require(gap >= spacing, "entry spacing below required minimum")
            closest = result["min_spacing_hours"]
            result["min_spacing_hours"] = gap if closest is None else min(gap, closest)
            result["overlaps"] += int(previous.bound > current.entry)
            if previous.bound == current.entry:
                result["bound_touches"] += 1
                result["last_stop_bounds"] += len(previous.last_stops)
                shared = previous.timed & current.eligible
                result["touches"] += int(bool(previous.timed))
                result["same_coin_touches"] += int(bool(shared))
                result["constituent_touches"] += len(shared)
        previous = current
    require(result["overlaps"] == 0, "elapsed exposure overlaps")
    return result


def summarize(group):
    ordered = sorted(group, key=lambda item: item.entry)
    result = intervals(ordered, 24)
    strict = {p: intervals([e for e in ordered if e.parity == p], 48) for p in ("0", "1")}
    result["strict"] = strict
    result["strict_overlaps"] = sum(s["overlaps"] for s in strict.values())
    result["strict_touches"] = sum(s["bound_touches"] for s in strict.values())
    require(sum(s["n"] for s in strict.values()) == len(ordered)
            and result["strict_touches"] == 0, "parity separation failed")
    return result


def analyze(rows):
    groups = {key: [] for key in product(("full", "restart"), ("kucoin", "binance"),
                                        ("0", "200"), PHASES, ("all", "other"))}
    seen = set()
    for row in rows:
        identity = row["feed"], row["micro"], row["decision"]
        require(identity not in seen, "duplicate decision")
        seen.add(identity)
        if row["category"] != "matched":
            continue
        item = event(row)
        for window in (("full", "restart") if row["restart"] == "1" else ("full",)):
            for cohort in (("all", "other") if item.nominee != "ZEC" else ("all",)):
                groups[window, row["feed"], row["micro"], row["phase"], cohort].append(item)
    return {"|".join(k): summarize(v) for k, v in groups.items()}
