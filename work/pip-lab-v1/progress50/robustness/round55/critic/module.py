"""Independent, read-only PIP-411 replay from the two sealed releases."""
import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from fractions import Fraction as F
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "ideas"
PINS = {
    1: ("round47", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"),
    2: ("round51", "9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119"),
}
H = timedelta(hours=1)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
START = {w: datetime(y, 8, 1, tzinfo=timezone.utc)
         for w, y in (("full", 2025), ("restart", 2026))}
KEYS = tuple(product(START, ("kucoin", "binance"), ("0", "200")))
FIELDS = ("decision", "entry", "exit", "symbol", "debit", "credit")
MAXIMUM = F(62, 100)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def stamp(t):
    return t.isoformat(timespec="minutes").replace("+00:00", "Z")


def dollars(value):
    units = value * 10**12
    require(units.denominator == 1, "sub-pico cash")
    whole, part = divmod(abs(int(units)), 10**12)
    return ("-" if units < 0 else "") + f"{whole}.{part:012d}"


def verified(path, pin):
    b = path.read_bytes()
    require(hashlib.sha256(b).hexdigest() == pin, path.name)
    return b


def load(lag):
    folder, digest = PINS[lag]
    root = ROOT / folder
    release = json.loads(verified(root / "Release.json", digest))
    grouped = {key: {} for key in KEYS}
    for table in ("Accounts", "Reviews", "Sales"):
        name = table + ".csv"
        data = verified(root / name, release["files"][name])
        rows = csv.DictReader(io.StringIO(data.decode("ascii")), strict=True)
        count = 0
        for r in rows:
            key = tuple(r[f] for f in ("window", "feed", "micro"))
            grouped[key].setdefault(table, []).append(r)
            count += 1
        require(count == release["verified"][table], (lag, table))
    return grouped


def record(book, key, outcome):
    for lag in ((1, 2) if outcome == "close" else (key[-1],)):
        slot = key[:-1] + (lag,)
        require(book.setdefault(slot, outcome) == outcome, ("conflict", slot))


def check_trade(r, decision, lag, ticker, cap, cash, micro):
    entry = decision + lag * H
    exit_time = datetime.fromisoformat(r["exit"])
    require(r["entry"] == stamp(entry) and r["decision"] == stamp(decision)
            and r["symbol"] == ticker and F(r["cap"]) == cap, ("terms", decision))
    require(exit_time == exit_time.replace(minute=0, second=0, microsecond=0)
            and r["exit"] == stamp(exit_time.astimezone(timezone.utc))
            and ((r["reason"] == "time" and exit_time == entry + 24*H)
                 or (r["reason"] == "stop" and entry <= exit_time < entry + 24*H)),
            ("exit", decision))
    q, buy, sell, debit, credit = (F(r[f]) for f in ("units", "buy", "sell", "debit", "credit"))
    fee = F(int(micro), 1_000_000)
    require(q > 0 and buy > 0 and sell > 0 and 0 < debit <= cap <= cash
            and q*buy*F(1001, 1000) + fee == debit
            and q*sell*F(999, 1000) - fee == credit
            and credit-debit == F(r["net"])
            and cash+credit-debit == F(r["settled"]), ("settlement", decision))
    return tuple(r[f] for f in FIELDS) + (r["units"], r["buy"], r["sell"], r["reason"])


def archive(key, leg, lag, book, nominations):
    window, feed, micro = key
    account, = leg["Accounts"]
    reviews, sales = leg["Reviews"], leg["Sales"]
    require(len(reviews) * 6*H == END-START[window], ("calendar", key))
    bought = 0
    cash = F(8)
    calendar = []
    for i, r in enumerate(reviews):
        d = START[window] + 6*i*H
        ticker, status = r["symbol"], r["status"]
        require(stamp(d) == r["decision"] and nominations.setdefault((feed, d), ticker) == ticker,
                ("nomination", key, d))
        calendar.append((d, ticker))
        if status in ("blank", "busy", "late"):
            continue
        cap = min(MAXIMUM, cash / 10)
        require(status in ("bought", "open", "close") and ticker, (d, status))
        outcome = status
        if status == "bought":
            outcome = check_trade(sales[bought], d, lag, ticker, cap, cash, micro)
            cash = F(sales[bought]["settled"])
            bought += 1
        record(book, (feed, micro, d, ticker, cap, lag), outcome)
    require(bought == len(sales) == int(account["sales"])
            and cash == F(account["cash"]) == F(account["remaining_cash"])
            and not account["problem"] and not any(F(account[k]) for k in
                                                  ("outstanding_debit", "missing", "unresolved")),
            ("account", key))
    expected = dict(halt="", cash=dollars(cash),
                    reviews=[(r["decision"], r["status"]) for r in reviews],
                    sales=[tuple(r[f] for f in FIELDS) for r in sales])
    return calendar, expected


def wait(policy, d):
    return {"one": 1, "two": 2, "odd": 1+d.day%2, "even": 2-d.day%2}[policy]


def replay(calendar, feed, micro, policy, book):
    cash = F(8)
    pending = None
    result = dict(reviews=[], sales=[], cash=None, halt="")
    for d, ticker in calendar:
        if pending and pending[0] < d:
            cash += pending[1]
            pending = None
        lag = wait(policy, d)
        if not ticker:
            status = "blank"
        elif pending:
            status = "busy"
        elif d + (lag+24)*H >= END:
            status = "late"
        else:
            cap = min(MAXIMUM, cash / 10)
            outcome = book.get((feed, micro, d, ticker, cap, lag))
            if outcome is None:
                result["halt"] = stamp(d)
                return result
            if outcome in ("close", "open"):
                status = outcome
            else:
                status = "bought"
                sale = outcome[:len(FIELDS)]
                require(sale[:2] == (stamp(d), stamp(d + lag*H)) and sale[3] == ticker
                        and F(sale[4]) <= cap, ("unsupported terms", d))
                cash -= F(sale[4])
                pending = datetime.fromisoformat(sale[2]), F(sale[5])
                result["sales"].append(sale)
        result["reviews"].append((stamp(d), status))
    if pending:
        require(pending[0] < END, "unsettled")
        cash += pending[1]
    result["cash"] = dollars(cash)
    return result


def analyze():
    book, nominations, calendars, controls = {}, {}, {}, {}
    for lag, policy in ((1, "one"), (2, "two")):
        for key, leg in load(lag).items():
            calendar, expected = archive(key, leg, lag, book, nominations)
            calendars[key] = calendar
            controls[key + (policy,)] = expected
    out = {}
    for policy in ("one", "two", "odd", "even"):
        for key in KEYS:
            k = key + (policy,)
            out[k] = replay(calendars[key], key[1], key[2], policy, book)
            if k in controls:
                require(controls[k] == out[k], ("control failed", k))
    return out
