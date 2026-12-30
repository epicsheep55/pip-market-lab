"""Reconcile the supplied matched-source rows without opening any files."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from itertools import product

SCALE = 10**12
CASH = 8 * SCALE
LIMITS = {"full": "2025-08-01T00:00Z", "restart": "2026-08-01T00:00Z"}
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
MODES = ("daily", "continuation")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def scaled(value):
    try:
        from_decimal = Decimal(value)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("unpriced amount") from exc
    require(from_decimal.is_finite(), "unpriced amount")
    a, b = from_decimal.as_integer_ratio()
    amount, remainder = divmod(a * SCALE, b)
    require(not remainder, "amount below ledger precision")
    return amount


def timestamp(text):
    moment = datetime.fromisoformat(text)
    require(moment.strftime("%Y-%m-%dT%H:00Z") == text and moment.minute == 0,
            "expected UTC hour")
    return moment


def verify(key, account, sales):
    window, feed, micro, mode = key
    require(account["missing"] == account["unresolved"] == "0", "incomplete account")
    require(len(sales) == int(account["sales"]), "settlement count")
    cash = CASH
    best = wins = gross = stops = extensions = 0
    coin = Counter()
    previous = ""
    fixed = int(micro) * 10**6
    for r in sales:
        require(LIMITS[window] <= r["decision"] < r["entry"] <= r["exit"] < "2026-12-01T00:00Z"
                and previous < r["decision"], "wrong or repeated review")
        review, entry, exit_time = (timestamp(r[k]) for k in ("decision", "entry", "exit"))
        require(review.hour % 6 == 0 and review + timedelta(hours=1) == entry, "stale decision")
        previous = r["exit"]
        extra = int(r["extended"])
        require(0 <= extra and (mode != "daily" or extra == 0), "extension mismatch")
        held = (exit_time - entry) // timedelta(hours=1)
        require((r["reason"] == "time" and held == (extra + 1) * 24) or
                (r["reason"] == "stop" and extra * 24 <= held < (extra + 1) * 24), "exit time")
        require(r["symbol"] in ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), "asset")
        units, buy, sell, debit, credit, g = (scaled(r[k]) for k in
                                           ("units", "buy", "sell", "debit", "credit", "gross"))
        require(min(units, buy, sell, debit, credit) > 0, "missing sale value")
        require((debit-fixed) * SCALE * 1000 == units * buy * 1001, "debit mismatch")
        require((credit+fixed) * SCALE * 1000 == units * sell * 999, "credit mismatch")
        # The recorded gross uses reference prices. An initial check equating
        # gross with units * (adjusted sell - adjusted buy) failed. Reconcile
        # gross to the account separately from both adjusted cash flows.
        net = credit - debit
        cash += net
        require(scaled(r["net"]) == net and scaled(r["settled"]) == cash, "net mismatch")
        best = max(best, net)
        coin[r["symbol"]] += net
        wins += net > 0
        gross += g
        stops += r["reason"] == "stop"
        extensions += extra
    strongest = max([0] + list(coin.values()))
    require(account["top"] in ([name for name in coin if coin[name] == strongest]
                               if strongest > 0 else [""]), "wrong best coin")
    money = dict(cash=cash, no_best=cash-best, no_asset=cash-strongest, no_zec=cash-coin["ZEC"],
                 gross=gross, cost=gross-(cash-CASH))
    for field, computed in money.items():
        require(scaled(account[field]) == computed, field)
    require((wins, stops, extensions) == tuple(int(account[k]) for k in
                                            ("positive", "stops", "extensions")), "counts")
    passive = scaled(account["passive"])
    require(passive > 0, "missing passive amount")
    return (cash, passive, cash-best, cash-strongest, len(sales))


def conditions(window, continuation, daily):
    cash, passive, no_best, no_asset, count = continuation
    require(passive == daily[1], "inconsistent passive benchmark")
    flags = dict(daily=cash > daily[0], cash=cash > CASH, passive=cash > passive)
    if window == "full":
        flags.update(sales=count >= 100, best=no_best > CASH, coin=no_asset > CASH)
    return flags


def independent(accounts, sales):
    keys = tuple(product(LIMITS, FEEDS, FEES, MODES))
    groups = {k: [] for k in keys}
    controls = {}
    for records, is_account in ((accounts, True), (sales, False)):
        for row in records:
            if row["signal"] != row["execution"]:
                continue
            key = row["window"], row["signal"], row["micro"], row["mode"]
            require(key in groups, "unknown matched scenario")
            if is_account:
                require(key not in controls, "duplicate account")
                controls[key] = row
            else:
                groups[key].append(row)
    require(controls.keys() == groups.keys(), "incomplete comparisons")
    data = {k: verify(k, controls[k], groups[k]) for k in keys}
    return {"|".join(k): conditions(k[0], data[k+("continuation",)], data[k+("daily",)])
            for k in product(LIMITS, FEEDS, FEES)}
