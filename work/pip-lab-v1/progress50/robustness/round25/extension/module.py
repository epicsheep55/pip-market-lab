"""Validate the source comparison's recorded calendar and settlements only."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
from itertools import product


FIELDS = ("window", "signal", "execution", "mode", "micro")
START = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
SOURCES = ("kucoin", "binance")
CASES = tuple(product(START, SOURCES, SOURCES, ("daily", "continuation"), ("0", "200")))
COINS = {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}
SIZING = {"first_archive", "first_computed", "first_shared_day"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def split(rows):
    groups = {key: [] for key in CASES}
    for row in rows:
        key = tuple(row.get(f) for f in FIELDS)
        require(key in groups and None not in row, "invalid account or extra columns")
        groups[key].append(row)
    return groups


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def amount(row, field):
    value = D(row[field])
    require(value.is_finite(), "nonfinite " + field)
    return value


def settle(row, decision, cash, mode, fee):
    entry = decision + HOUR
    exit_time = datetime.fromisoformat(row["exit"]).replace(tzinfo=None)
    extended = int(row["extended"])
    require(0 <= extended < 500 and (mode == "continuation" or extended == 0), "bad extension")
    scheduled = entry + (extended + 1) * 24 * HOUR
    require(row["entry"] == stamp(entry) and row["exit"] == stamp(exit_time)
            and exit_time.minute == 0 and scheduled < END, "bad sale timestamp")
    require((row["reason"] == "time" and exit_time == scheduled)
            or (row["reason"] == "stop" and scheduled - 24 * HOUR <= exit_time < scheduled),
            "invalid exit order")
    units, buy, sell, debit, credit, net, balance, cap, gross = (
        amount(row, f) for f in "units buy sell debit credit net settled cap gross".split()
    )
    require(min(units, buy, sell, credit) > 0 and
            D("0.42") <= units * buy < debit <= cap == min(D("0.62"), cash / 10),
            "invalid purchase size")
    require(debit == units * buy * D("1.001") + fee and
            credit == units * sell * D("0.999") - fee, "unreconciled sale amounts")
    require(credit - debit == net <= gross and cash + net == balance >= 0, "bad settlement")
    return exit_time, balance, gross


def _check(accounts, sales, reviews):
    records, transfers, decisions = map(split, (accounts, sales, reviews))
    choices = {}
    totals = Counter()
    for key in CASES:
        window, signal, _, mode, micro = key
        require(len(records[key]) == 1, "missing or duplicate account")
        account = records[key][0]
        require(account["missing"] == account["unresolved"] == "0", "missing price or unsettled sale")
        fee = D(micro) / 1_000_000
        cash, gross = D(8), D(0)
        start = START[window]
        states = Counter()
        busy = start - HOUR
        rows = decisions[key]
        require(len(rows) == (END - start) // (6 * HOUR), "incomplete review calendar")
        trades = iter(transfers[key])
        for n, review in enumerate(rows):
            decision = start + n * 6 * HOUR
            when, coin, status, used = (review[f] for f in ("decision", "symbol", "status", "used"))
            require(when == stamp(decision), "review skipped, duplicated or reordered")
            require(coin == "" or coin in COINS, "unknown symbol")
            require(choices.setdefault((signal, when), coin) == coin, "inconsistent decision symbol")
            states[status] += 1
            inactive = ("blank" if not coin else "busy" if decision <= busy else
                        "late" if decision + 25 * HOUR >= END else None)
            if inactive:
                require(status == inactive and used == "", "invalid skipped decision")
                continue
            if status in ("close", "open"):
                require(used in SIZING, "unverified size refusal")
                continue
            require(status == "bought" and (used in SIZING or
                    (mode == "continuation" and used in ("exit_archive", "exit_shared"))),
                    "unknown review status or missing evidence")
            row = next(trades, None)
            require(row is not None and row["decision"] == when and row["symbol"] == coin,
                    "missing, duplicate or unmatched sale")
            busy, cash, gain = settle(row, decision, cash, mode, fee)
            gross += gain
        require(next(trades, None) is None, "unmatched sale")
        for field, status in (("sales", "bought"), ("refused_close", "close"), ("refused_open", "open")):
            require(account[field] == str(states[status]), "incorrect " + field)
        require(amount(account, "cash") == cash and amount(account, "gross") == gross
                and amount(account, "cost") == gross + 8 - cash, "unreconciled account")
        totals.update(states)
    return dict(passed=True, checked=len(accounts), reviews=len(reviews), sales=len(sales),
                refused_close=totals["close"], refused_open=totals["open"], missing=0, unresolved=0)


def check(accounts, sales, reviews):
    try:
        return _check(accounts, sales, reviews)
    except (KeyError, TypeError, ArithmeticError, AttributeError) as error:
        raise ValueError("malformed ledger field") from error
