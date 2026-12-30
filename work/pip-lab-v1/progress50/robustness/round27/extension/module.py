"""Check paired reviews with the same nomination source and different execution sources."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import product


SOURCES = ("kucoin", "binance")
STARTS = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
COINS = {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}
KEY = ("window", "signal", "mode", "micro", "execution")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def identity(row):
    return tuple(row[f] for f in KEY)


def review_side(key, account, sales, reviews, calendar):
    require(account["missing"] == account["unresolved"] == "0", "missing price or unresolved sale")
    require(len(reviews) == len(calendar), "incomplete calendar")
    require(int(account["sales"]) == len(sales), "incorrect sale count")
    states = Counter()
    prior = None
    cash = Decimal(8)
    blockers = {}
    for time, decision in calendar:
        require(decision in reviews, "missing scheduled review")
        review = reviews[decision]
        symbol, state = review["symbol"], review["status"]
        require(symbol == "" or symbol in COINS, "unknown nomination")
        states[state] += 1
        require((decision in sales) == (state == "bought"), "unmatched purchase or sale")
        if not symbol:
            require(state == "blank", "missing nomination")
        elif prior is not None and prior["exit"] >= decision:
            require(state == "busy", "position still occupied at review")
            blockers[decision] = prior
        elif time + 25 * HOUR >= END:
            require(state == "late", "ineligible late purchase")
        elif state == "bought":
            sale = sales[decision]
            require(identity(sale) == key and sale["decision"] == decision
                    and sale["symbol"] == symbol, "sale conflicts with review")
            exit_time = datetime.fromisoformat(sale["exit"]).replace(tzinfo=None)
            require(sale["entry"] == stamp(time + HOUR) and sale["exit"] == stamp(exit_time)
                    and not exit_time.minute and time + HOUR <= exit_time < END,
                    "invalid entry or exit")
            debit, credit, net, settled = (Decimal(sale[f]) for f in ("debit", "credit", "net", "settled"))
            require(all(x.is_finite() for x in (debit, credit, net, settled))
                    and debit > 0 and credit > 0 and credit - debit == net
                    and cash + net == settled, "unreconciled sale")
            cash = settled
            prior = sale
        else:
            require(state in ("close", "open"), "unexpected skipped review")
    require(states["bought"] == len(sales) and cash == Decimal(account["cash"]),
            "unmatched sale or settlement")
    for reason in ("close", "open"):
        require(int(account["refused_" + reason]) == states[reason], "unmatched refusal count")
    return blockers


def compare(pair, blocked, calendar):
    paired = 0
    reasons = {s: dict(busy=0, close=0, open=0) for s in SOURCES}
    examples = {}
    for _, decision in calendar:
        left, right = (side[decision] for side in pair)
        require(left["symbol"] == right["symbol"], "different fixed nominations")
        bought = left["status"] == "bought", right["status"] == "bought"
        if all(bought):
            paired += 1
        elif any(bought):
            buyer = bought.index(True)
            other = 1 - buyer
            reason = pair[other][decision]["status"]
            require(reason in reasons[SOURCES[buyer]], "one-sided purchase unexplained")
            reasons[SOURCES[buyer]][reason] += 1
            tag = SOURCES[buyer] + "_only_" + reason
            if tag not in examples:
                example = dict(decision=decision, symbol=left["symbol"])
                if reason == "busy":
                    prior = blocked[other][decision]
                    example.update(occupied_by=prior["symbol"], occupied_until=prior["exit"])
                examples[tag] = example
    return dict(paired=paired, matched_reviews=len(calendar), kucoin_only=reasons["kucoin"],
                binance_only=reasons["binance"], missing=0, unresolved=0, examples=examples)


def analyze(cases, accounts, reviews):
    expected = set(product(STARTS, SOURCES, ("daily", "continuation"), ("0", "200")))
    require(set(cases) == expected, "incomplete or unexpected cases")
    by_account = {}
    for row in accounts:
        key = identity(row)
        require(key not in by_account, "duplicate account")
        by_account[key] = row
    require(set(by_account) == {c + (s,) for c in expected for s in SOURCES}, "unexpected accounts")
    indexed = {k: {} for k in by_account}
    symbols = {}
    for review in reviews:
        key, decision = identity(review), review["decision"]
        require(key in indexed and decision not in indexed[key], "unknown or duplicate review")
        indexed[key][decision] = review
        require(symbols.setdefault((key[1], decision), review["symbol"]) == review["symbol"],
                "fixed signal changed")
    calendars = {}
    for window, start in STARTS.items():
        times = (start + n * 6 * HOUR for n in range((END - start) // (6 * HOUR)))
        calendars[window] = [(t, stamp(t)) for t in times]
    result = {}
    for case, sales in cases.items():
        calendar = calendars[case[0]]
        keys = [case + (s,) for s in SOURCES]
        pair = [indexed[k] for k in keys]
        blocked = [review_side(k, by_account[k], trades, rows, calendar)
                   for k, trades, rows in zip(keys, sales, pair, strict=True)]
        result["|".join(case)] = compare(pair, blocked, calendar)
    return result
