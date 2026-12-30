"""Independent paired-purchase check. No external access or simulation."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from itertools import product

SCALE = 10**12
FEEDS = ("kucoin", "binance")
STARTS = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(text):
    try:
        x = Decimal(text)
    except (TypeError, InvalidOperation) as error:
        raise ValueError("missing number") from error
    require(x.is_finite(), "invalid number")
    numerator, denominator = x.as_integer_ratio()
    result, rest = divmod(numerator * SCALE, denominator)
    require(not rest, "excess precision")
    return result


def dollars(n):
    whole, fraction = divmod(abs(n), SCALE)
    return ("-" if n < 0 else "") + f"{whole}.{fraction:012d}"


def timestamp(text):
    moment = datetime.fromisoformat(text)
    require(text == moment.strftime("%Y-%m-%dT%H:00Z") and moment.minute == 0, "UTC hour")
    return moment


def verified(summary, records):
    require(summary["missing"] == summary["unresolved"] == "0", "unpriced ledger")
    require(len(records) == int(summary["sales"]), "wrong sale count")
    paid = int(summary["micro"]) * 10**6
    holdings, by_coin = {}, Counter()
    latest = ""
    balance = 8 * SCALE
    gross = wins = best = stops = extensions = 0
    for sale in records:
        symbol = sale["symbol"]
        require(symbol in ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), "symbol")
        key = sale["decision"], symbol, sale["entry"]
        require(key not in holdings and latest < key[0], "repeated or stale purchase")
        require(STARTS[summary["window"]] <= key[0] and sale["exit"] < "2026-12-01T00:00Z", "window")
        decision, entry, exit_at = (timestamp(sale[k]) for k in ("decision", "entry", "exit"))
        require(decision.hour % 6 == 0 and decision + timedelta(hours=1) == entry <= exit_at, "entry")
        latest = sale["exit"]
        extra = int(sale["extended"])
        require(extra >= 0 and (summary["mode"] != "daily" or not extra), "extension")
        age = (exit_at-entry) // timedelta(hours=1)
        require((sale["reason"] == "time" and age == 24 * (1 + extra)) or
                (sale["reason"] == "stop" and 24 * extra <= age < 24 * (1 + extra)), "exit")
        units, buy, sell, debit, credit = [integer(sale[k]) for k in ("units","buy","sell","debit","credit")]
        require(min(units, buy, sell, debit, credit) > 0, "unpriced sale")
        require(units * buy * 1001 == (debit - paid) * SCALE * 1000, "debit")
        require(units * sell * 999 == (credit + paid) * SCALE * 1000, "credit")
        gain = credit - debit
        balance += gain
        require(integer(sale["net"]) == gain and integer(sale["settled"]) == balance, "settlement")
        holdings[key] = (units, sale["exit"], sale["reason"], gain)
        by_coin[symbol] += gain
        best = max(best, gain)
        wins += gain > 0
        gross += integer(sale["gross"])
        stops += sale["reason"] == "stop"
        extensions += extra
    strongest = max([0] + list(by_coin.values()))
    amounts = dict(cash=balance, no_best=balance-best, no_asset=balance-strongest,
                   no_zec=balance-by_coin["ZEC"], gross=gross, cost=gross+8*SCALE-balance)
    require(all(integer(summary[k]) == v for k,v in amounts.items()), "account amount")
    require((wins, stops, extensions) == tuple(int(summary[k]) for k in
                                             ("positive", "stops", "extensions")), "account counts")
    return holdings


def compare(kucoin, binance):
    shared = kucoin.keys() & binance.keys()
    by_coin = Counter()
    strict = floor = best = delta = 0
    for key in shared:
        k, b = kucoin[key], binance[key]
        strict += k[:3] == b[:3]
        retained = min(b[-1], k[-1])
        floor += retained
        best = max(best, retained)
        by_coin[key[1]] += retained
        delta += b[-1] - k[-1]
    asset = max([0] + list(by_coin.values()))
    return dict(paired=len(shared), strict=strict, floor=dollars(floor),
                no_asset=dollars(floor-asset), no_best=dollars(floor-best), delta=dollars(delta))


def independent(accounts, sales):
    cells = tuple(product(STARTS, FEEDS, ("daily", "continuation"), ("0", "200")))
    groups = {(cell, feed): [] for cell in cells for feed in FEEDS}
    summaries = {}
    for data, summary in ((accounts, True), (sales, False)):
        for row in data:
            key = (row["window"], row["signal"], row["mode"], row["micro"]), row["execution"]
            require(key in groups, "unexpected comparison")
            if summary:
                require(key not in summaries, "duplicate account")
                summaries[key] = row
            else:
                groups[key].append(row)
    require(groups.keys() == summaries.keys(), "missing account")
    result = {}
    for cell in cells:
        books = [verified(summaries[cell, feed], groups[cell, feed]) for feed in FEEDS]
        result["|".join(cell)] = compare(*books)
    return result
