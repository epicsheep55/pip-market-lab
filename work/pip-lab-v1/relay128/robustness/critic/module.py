"""Independent PIP-439 interval sweep. Inputs are fixed, signed PIP-433 settlements."""
import csv
import io
import json
from collections import Counter
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path

IDEAS = Path(__file__).resolve().parents[3] / "progress50/ideas"
SOURCES = {
    "24": ("round47", "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"),
    "48": ("round61", "5196d7631b49e0998d108d497fa9cc6f977883530d6b433fc1d794a3f31b8d2f"),
    "72": ("round59", "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"),
}
DURATIONS = "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc"
START = {"full": datetime.fromisoformat("2025-08-01T00:00Z"),
         "restart": datetime.fromisoformat("2026-08-01T00:00Z")}
END = datetime.fromisoformat("2026-12-01T00:00Z")
HOUR = timedelta(hours=1)
WIDTH = 168
SCALE = 10**12
KEYS = tuple(product(START, ("kucoin", "binance"), ("0", "200")))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verified(path, pin):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == pin, ("input hash", path.name))
    return data


def table(path, pin):
    return csv.DictReader(io.StringIO(verified(path, pin).decode("ascii")), strict=True)


def scaled(s):
    n = Fraction(s)*SCALE
    require(n.denominator == 1, ("amount precision", s))
    return n.numerator


def dollars(n):
    units, frac = divmod(abs(n), SCALE)
    return ("-" if n < 0 else "") + f"{units}.{frac:012d}"


def iso(t):
    return t.isoformat(timespec="minutes").replace("+00:00", "Z")


def utc(s):
    t = datetime.fromisoformat(s)
    require(s.endswith(":00Z") and iso(t) == s, ("UTC hour", s))
    return t


def strongest(hours, exits):
    """A sale at x participates in windows starting at x-167 through x inclusive."""
    last = hours - WIDTH
    require(last >= 0, "no complete interval")
    events, counts = Counter(), Counter()
    events[0] = events[last+1] = 0
    for x, net in exits:
        require(isinstance(x, int) and 0 <= x < hours, ("invalid exit", x))
        lo, stop = max(0, x - WIDTH + 1), min(last, x) + 1
        events[lo] += net
        events[stop] -= net
        counts[lo] += 1
        counts[stop] -= 1
    starts = sorted(events)
    best, total, n = None, 0, 0
    for left, right in zip(starts, starts[1:]):
        total += events[left]
        n += counts[left]
        if best is None or total > best:
            first, best, sales, ties = left, total, n, right-left
        elif total == best:
            ties += right-left
    require(1 <= ties <= last+1 and total + events[last+1] == n + counts[last+1] == 0,
            "window accounting")
    return first, best, sales, ties


def settlement(s, micro):
    # Audit the already booked fee on both legs, without producing any new execution price.
    quantity, buy, sell = (scaled(s[k]) for k in ("units", "buy", "sell"))
    debit, credit = scaled(s["debit"]), scaled(s["credit"])
    fee = int(micro) * 10**6
    require(min(quantity, buy, sell, credit, debit) > 0 and
            (debit-fee)*SCALE*1000 == quantity*buy*1001 and
            (credit+fee)*SCALE*1000 == quantity*sell*999, ("fee", s["decision"]))
    require(credit-debit == scaled(s["net"]), ("signed net", s["decision"]))
    return debit, credit


def check_history(key, sales, account, duration):
    hold, window, feed, micro = key
    start = START[window]
    length = (END-start)//HOUR
    require(length == {"full":11688, "restart":2928}[window] and
            not account["problem"] and all(scaled(account[k]) == 0 for k in
            ("missing", "unresolved", "outstanding_debit")), ("incomplete", key))
    cash = 8*SCALE
    prior = None
    flow, gross, stops = [], 0, 0
    debits = 0
    for s in sales:
        d, e, x = (utc(s[k]) for k in ("decision", "entry", "exit"))
        expiry = e + int(hold)*HOUR
        require(start <= d and d.hour%6 == 0 and d+HOUR == e and expiry < END
                and (prior is None or prior < d) and s["symbol"] and
                ((s["reason"] == "time" and x == expiry) or
                 (s["reason"] == "stop" and e <= x < expiry)), ("chronology", key, s["decision"]))
        paid, received = settlement(s, micro)
        require(paid <= scaled(s["cap"]) and 10*scaled(s["cap"]) == min(cash, 62*SCALE//10),
                ("cap", key, s["decision"]))
        cash += received-paid
        require(cash == scaled(s["settled"]), ("settled cash", key, s["decision"]))
        flow.append(((x-start)//HOUR, received-paid))
        prior = x
        debits += paid
        gross += scaled(s["gross"])
        stops += int(s["reason"] == "stop")
    for r in (account, duration):
        require(len(flow) == int(r["sales"]) and stops == int(r["stops"]) and
                cash == scaled(r["cash"]) and gross == scaled(r["gross"]) and
                gross - scaled(r["cost"]) == cash - 8*SCALE, ("account totals", key))
    require(cash == scaled(account["remaining_cash"]) == 8*SCALE + scaled(duration["net"])
            and debits == scaled(duration["debit"]) and
            2*len(flow)*int(micro)*10**6 == scaled(duration["fixed"]), ("duration totals", key))
    first, net, count, ties = strongest(length, flow)
    require(sum(i in range(first, first+WIDTH) for i, _ in flow) == count and
            sum(n for i,n in flow if first <= i < first+WIDTH) == net, ("selected interval", key))
    return dict(start=iso(start + first*HOUR), end=iso(start + (first+WIDTH)*HOUR),
                net=dollars(net), count=count, ties=ties, cash=dollars(cash),
                remaining=dollars(cash - max(0,net)))


def analyze():
    durations = {}
    for r in table(IDEAS / "round61/Durations.csv", DURATIONS):
        k = r["hours"], r["window"], r["feed"], r["micro"]
        require(k not in durations, ("duplicate case", k))
        durations[k] = r
    out = {}
    for hold, (folder, pin) in SOURCES.items():
        base = IDEAS / folder
        files = json.loads(verified(base / "Agreement.json", pin))["files"]
        by_case = {k: {"Sales":[], "Accounts":[]} for k in KEYS}
        for label in ("Accounts", "Sales"):
            file = label + ".csv"
            for r in table(base / file, files[file]):
                by_case[r["window"], r["feed"], r["micro"]][label].append(r)
        for k, rows in by_case.items():
            account, = rows["Accounts"]
            key = hold, *k
            out[key] = check_history(key, rows["Sales"], account, durations[key])
    require(len(out) == 24 and out.keys() == durations.keys(), "all 24 histories")
    return out
