"""Load and reconcile the three sealed duration ledgers. No market archives."""
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
REVIEW = "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a"
PINS = {
    "24": ("round47", "PIP-388", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"),
    "48": ("round61", "PIP-433", "779a2af2ceed7eef37c44be7d9f17c4bb33300df67cf98b111b47eb2bc15c074"),
    "72": ("round59", "PIP-426", "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3"),
}
START = {"full": datetime(2025, 8, 1), "restart": datetime(2026, 8, 1)}
END = datetime(2026, 12, 1)
HOUR = timedelta(hours=1)
CASES = tuple(product(START, ("kucoin", "binance"), ("0", "200")))


def require(condition, what):
    if not condition:
        raise ValueError(what)


def pinned(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, f"changed input {path.name}")
    return data


def table(path, digest):
    data = csv.DictReader(pinned(path, digest).decode("utf-8-sig").splitlines(), strict=True)
    require(len(set(data.fieldnames)) == len(data.fieldnames), "duplicate columns")
    for row in data:
        require(None not in row and None not in row.values(), "malformed CSV")
        yield row


def stamp(t):
    return t.isoformat(timespec="minutes") + "Z"


def identity(row):
    return row["window"], row["feed"], row["micro"]


def reconcile(key, sales, reviews, account, summary, comparison, choices):
    hold, window, feed, micro = key
    start = START[window]
    n_days = (END - start).days
    require(len(reviews) == 4 * n_days and comparison["days"] == n_days, "incomplete review calendar")
    require(account["missing"] == account["unresolved"] == "0" and not account["problem"]
            and D(account["outstanding_debit"]) == 0, "missing or unsettled account")
    cash = peak = D(8)
    gross = debit_total = best = drawdown = D(0)
    positive = stops = hours = zec_count = cursor = 0
    by_coin, by_month = defaultdict(D), defaultdict(D)
    occupied = start - HOUR
    statuses = Counter()
    seen = set()
    for i, review in enumerate(reviews):
        t = start + i * 6 * HOUR
        decision, symbol, state = review["decision"], review["symbol"], review["status"]
        require(decision == stamp(t) and choices.setdefault((feed, decision), symbol) == symbol,
                "review or nomination mismatch")
        statuses[state] += 1
        entry = t + HOUR
        expiry = entry + int(hold) * HOUR
        skipped = "blank" if not symbol else "busy" if t <= occupied else "late" if expiry >= END else ""
        if skipped:
            require(state == skipped, "inconsistent skipped review")
            continue
        if state in ("open", "close"):
            continue
        require(state == "bought" and cursor < len(sales), "missing purchase or settlement")
        row = sales[cursor]
        cursor += 1
        require(row["decision"] == decision and row["symbol"] == symbol and row["entry"] == stamp(entry)
                and row["entry"] not in seen, "duplicate or unmatched sale")
        seen.add(row["entry"])
        occupied = datetime.fromisoformat(row["exit"]).replace(tzinfo=None)
        stop = row["reason"] == "stop"
        require(stamp(occupied) == row["exit"] and occupied.minute == 0 and
                ((stop and entry <= occupied < expiry) or
                 (row["reason"] == "time" and occupied == expiry)), "invalid sale clock")
        debit, credit, net = (D(row[f]) for f in ("debit", "credit", "net"))
        require(0 < debit <= D(row["cap"]) == min(D(".62"), cash / 10)
                and credit > 0 and credit - debit == net, "invalid payments")
        cash += net
        require(cash == D(row["settled"]), "settlement mismatch")
        peak = max(peak, cash)
        drawdown = max(drawdown, peak - cash)
        gross += D(row["gross"])
        debit_total += debit
        best = max(best, net)
        positive += net > 0
        stops += stop
        hours += (occupied - entry) // HOUR
        zec_count += symbol == "ZEC"
        by_coin[symbol] += net
        by_month[row["exit"][:7]] += net
    require(cursor == len(sales) and dict(statuses) == comparison["counts"]
            and comparison["selected"] == len(reviews) - statuses["blank"], "review totals differ")
    top = min((s for s in by_coin if by_coin[s] > 0), key=lambda s: (-by_coin[s], s), default="")
    month = min((s for s in by_month if by_month[s] > 0), key=lambda s: (-by_month[s], s), default="")
    top_net, month_net = by_coin.get(top, D(0)), by_month.get(month, D(0))
    net = cash - 8
    cost = gross - net
    fixed = D(micro) * 2 * cursor / 1_000_000
    zec_net = by_coin.get("ZEC", D(0))
    shared = dict(sales=cursor, stops=stops, gross=gross, cost=cost, cash=cash, no_best=cash-best,
                  no_asset=cash-top_net, no_zec=cash-zec_net)
    amounts = dict(**shared, positive=positive, refused_close=statuses["close"], refused_open=statuses["open"],
                   remaining_cash=cash, drawdown=drawdown)
    require(account["top"] == top and all(D(account[k]) == v for k, v in amounts.items()),
            "account balances or activity differ")
    passed = cash > max(D(8), D(account["control"]), D(account["passive"]))
    if window == "full":
        passed = passed and cursor >= 100 and cash - best > 8 and cash - top_net > 8
    fields = dict(**shared, debit=debit_total, debit_over_start=debit_total / 8, net=net,
                  fixed=fixed, other_cost=cost-fixed, best=best, top_net=top_net, zec_count=zec_count,
                  zec_net=zec_net, month_net=month_net, no_month=cash-month_net,
                  empty_months=(16 if window == "full" else 4)-len(by_month),
                  hours_low=hours, hours_high=hours+stops, daily=D(account["control"]),
                  passive=D(account["passive"]), passed=int(passed))
    require(all(D(summary[k]) == v for k, v in fields.items()) and summary["top"] == top
            and summary["best_month"] == month and summary["strategy"] == PINS[hold][1],
            f"duration summary mismatch {key}")
    return dict(cash=account["cash"], sales=sales, account=account)


def load():
    operator = json.loads(pinned(ROOT / "ops/Seventeenth.json", REVIEW))["inputs"]
    require(operator["ideas/round61/Release.json"] == PINS["48"][2], "unverified midpoint release")
    result, summaries, choices = {}, {}, {}
    for hold in ("48", "24", "72"):
        folder, strategy, release_digest = PINS[hold]
        path = ROOT / "ideas" / folder
        release = json.loads(pinned(path / "Release.json", release_digest))
        files = release["files"]
        require(release["agreement"] == files["Agreement.json"], "invalid agreement pointer")
        agreement = json.loads(pinned(path / "Agreement.json", files["Agreement.json"]))
        if hold != "24":
            require(agreement["prior"] == PINS["24"][2] and agreement["hold_hours"] == int(hold)
                    and agreement["entry_delay_hours"] == 1 and agreement["study"] == strategy,
                    "incorrect earlier release or timing")
        if hold == "48":
            require(agreement["comparator_72"] == release["longer_comparator"] == PINS["72"][2]
                    and files["Durations.csv"] == operator["ideas/round61/Durations.csv"]
                    and files["Agreement.json"] == operator["ideas/round61/Agreement.json"],
                    "mismatched comparator or duration pins")
            for row in table(path / "Durations.csv", files["Durations.csv"]):
                key = row["hours"], *identity(row)
                require(key not in summaries, "duplicate duration row")
                summaries[key] = row
            require(set(summaries) == {(h, *k) for h in PINS for k in CASES}, "incomplete durations")
        groups = {k: {} for k in CASES}
        for name in ("Accounts", "Reviews", "Sales"):
            filename = name + ".csv"
            require(agreement["files"][filename] == files[filename], "release and agreement disagree")
            n = 0
            for row in table(path / filename, files[filename]):
                groups[identity(row)].setdefault(name, []).append(row)
                n += 1
            require(n == agreement["verified"][name] == release["verified"][name], "wrong archive size")
        for k, group in groups.items():
            account, = group["Accounts"]
            key = (hold, *k)
            comp = agreement["comparisons"]["|".join(k)]
            result[key] = reconcile(key, group.get("Sales", []), group["Reviews"], account,
                                    summaries[key], comp, choices)
    return result
