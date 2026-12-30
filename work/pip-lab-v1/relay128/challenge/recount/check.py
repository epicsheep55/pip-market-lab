"""PIP-446 independent closed-sale audit. Run from the lab with -B -I -S.

Uses only saved ledgers, published controls and fixed order limits. A match
verifies the accounting conditional on the two raw prices in each row.
It cannot prove the first stop hit, omitted signals or actual execution.
"""
import csv
from datetime import datetime, timedelta, timezone
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
import json
from pathlib import Path


TEAM = Path(__file__).resolve().parents[1]
LAB = TEAM.parents[1]
SOURCE = LAB / "progress50/ideas"
CASES = set(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
HOUR = timedelta(hours=1)
END = datetime(2026, 12, 1, tzinfo=timezone.utc)
UP, DOWN, STOP = Q(1001, 1000), Q(999, 1000), Q(85, 100)
TOTALS = "sales stops debit gross fixed cost net cash".split()


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        require(fields and len(set(fields)) == len(fields), path.name)
        for row in reader:
            require(None not in row and None not in row.values(), (path.name, reader.line_num))
            yield row


def key(row):
    k = row["window"], row["feed"], row["micro"]
    require(k in CASES, ("unexpected account", k))
    return k


def index(records):
    accounts = {}
    for row in records:
        k = key(row)
        require(k not in accounts, ("duplicate account", k))
        accounts[k] = row
    require(accounts.keys() == CASES, ("missing accounts", CASES - accounts.keys()))
    return accounts


def compare(row, expected, label):
    for name, value in expected.items():
        require(Q(row[name]) == value, (label, name, row[name], value))


def baseline():
    limits = LAB / "teams/quantity_hold/Rules.json"
    durations = SOURCE / "round61/Durations.csv"
    old_sales = SOURCE / "round47/Sales.csv"
    for path, digest in (
        (limits, "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"),
        (durations, "4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc"),
        (old_sales, "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7"),
    ):
        require(sha256(path.read_bytes()).hexdigest() == digest, ("changed input", path))
    rules = {s: {f: Q(v) for f, v in rule.items()}
             for s, rule in json.loads(limits.read_bytes()).items()}
    controls = index(r for r in rows(durations) if r["hours"] == "24")
    totals = {k: dict.fromkeys(TOTALS, 0) | {"cash": 8} for k in CASES}
    for row in rows(old_sales):
        k = key(row)
        t = totals[k]
        change = Q(row["credit"]) - Q(row["debit"])
        t["cash"] += change
        compare(row, dict(net=change, settled=t["cash"]), k)
        t["sales"] += 1
        t["stops"] += row["reason"] == "stop"
        t["fixed"] += Q(int(k[2]), 500_000)
        t["debit"] += Q(row["debit"])
        t["gross"] += Q(row["gross"])
        t["cost"] += Q(row["gross"]) - change
        t["net"] += change
    for k, row in controls.items():
        require(row["strategy"] == "PIP-388", k)
        compare(row, totals[k], k)
    return rules, totals


def audit(k, trades, rules, prior):
    """Prove each fill lies on the correct side of its tick and cash cap."""
    start = datetime(2025 if k[0] == "full" else 2026, 8, 1, tzinfo=timezone.utc)
    fee = Q(int(k[2]), 1_000_000)
    cash, last = 8, start - HOUR
    t = dict.fromkeys(TOTALS, 0)
    for row in trades:
        tag = k, row["decision"]
        d, entry, exit_at = (datetime.fromisoformat(row[f]) for f in ("decision", "entry", "exit"))
        require(all(x.utcoffset() == timedelta(0) and not (x.minute or x.second or x.microsecond)
                    for x in (d, entry, exit_at)), (tag, "UTC hours"))
        require(d.hour % 6 == 0 and start + 168 * HOUR <= d and last < d, (tag, "availability"))
        require(d + HOUR == entry <= exit_at <= entry + 24 * HOUR < END, (tag, "horizon"))
        stopped = exit_at < entry + 24 * HOUR
        require(row["reason"] == ("stop" if stopped else "time"), (tag, "exit reason"))
        rule = rules[row["symbol"]]
        tick, step = rule["tick"], rule["step"]
        raw_in, raw_out, buy, sell, q = (Q(row[f]) for f in
                                       ("raw_buy", "raw_sell", "buy", "sell", "units"))
        require(buy % tick == sell % tick == 0, (tag, "price grid"))
        require(buy - tick < raw_in * UP <= buy, (tag, "adverse entry"))
        require(sell <= raw_out * DOWN < sell + tick, (tag, "adverse exit"))
        require(not stopped or raw_out <= buy * STOP, (tag, "stop reference"))
        require(rule["minimum"] <= q <= rule["maximum"] and q % step == 0, (tag, "lot"))
        stress = (buy * STOP * DOWN // tick) * tick
        for price in (buy, stress, sell):
            require(max(rule["min_funds"], rule["quote_min"]) <= q * price <= rule["quote_max"],
                    (tag, "order limits"))
        cap = min(Q("0.62"), cash / Q(10))
        debit, credit = q * buy * UP + fee, q * sell * DOWN - fee
        require(q * buy >= Q("0.42") and credit > 0, (tag, "principal or credit"))
        require(debit <= cap < debit + step * buy * UP, (tag, "maximal affordable lot"))
        gross = q * (raw_out - raw_in)
        slippage = q * ((buy - raw_in) + (raw_out - sell))
        cost = slippage + q * (buy + sell) / 1000 + 2 * fee
        net = gross - cost
        cash = cash - debit + credit
        require(net == credit - debit, (tag, "cash conservation"))
        compare(row, dict(cap=cap, debit=debit, credit=credit, gross=gross, net=net, settled=cash), tag)
        t["sales"] += 1
        t["stops"] += stopped
        t["debit"] += debit
        t["gross"] += gross
        t["fixed"] += 2 * fee
        t["cost"] += cost
        t["net"] += net
        last = exit_at
    require(cash == 8 + t["net"] == 8 + t["gross"] - t["cost"], (k, "account conservation"))
    return t | dict(cash=cash, prior=prior, delta=cash - prior)


def verify():
    rules, controls = baseline()
    summaries = index(rows(TEAM / "Summary.csv"))
    ledgers = {k: [] for k in CASES}
    for row in rows(TEAM / "Sales.csv"):
        ledgers[key(row)].append(row)
    changes = []
    for k in sorted(CASES):
        account = audit(k, ledgers[k], rules, controls[k]["cash"])
        compare(summaries[k], account, k)
        changes.append(account["delta"])
    return dict(accounts=len(CASES), lag_sales=sum(map(len, ledgers.values())),
                prior_sales=sum(t["sales"] for t in controls.values()),
                lag_ahead=sum(x > 0 for x in changes), ties=changes.count(0),
                current_ahead=sum(x < 0 for x in changes))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
