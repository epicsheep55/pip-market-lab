"""Released records only. Attribute settled net to UTC exit month with debit carry."""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path


OUT = Path(__file__).resolve().parent
NEW = OUT.parent
OLD = OUT.parents[2] / "source"
OLD_HASH = "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9"
KEYS = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
HOUR = timedelta(hours=1)
ZERO = D(0)


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(folder, name, expected):
    receipt = (folder / name).read_bytes()
    check(hashlib.sha256(receipt).hexdigest() == expected, ("receipt", name))
    digests = json.loads(receipt)["files"]
    for file in ("Accounts.csv", "Sales.csv"):
        with (folder / file).open("rb") as stream:
            check(hashlib.file_digest(stream, "sha256").hexdigest() == digests[file], file)


def utc(text):
    stamp = datetime.fromisoformat(text)
    check(stamp.utcoffset() == timedelta(0), ("not UTC", text))
    return stamp


def months(window):
    year = {"full": 2025, "restart": 2026}[window]
    start = datetime(year, 8, 1, tzinfo=timezone.utc)
    stop = datetime(2026, 12, 1, tzinfo=timezone.utc)
    check((stop - start).days == {"full": 487, "restart": 122}[window], "window")
    edges = [start]
    while edges[-1] < stop:
        edges.append((edges[-1] + timedelta(days=32)).replace(day=1))
    return edges


def rows(folder, file):
    with (folder / file).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if folder == OLD:
                if row["mode"] != "daily" or row["signal"] != row["execution"]:
                    continue
                feed = row["execution"]
            else:
                feed = row["feed"]
            key = row["window"], feed, row["micro"]
            check(key in KEYS, ("scope", key))
            yield key, row


def attribute(window, account, trades):
    check(int(account["missing"]) == int(account["unresolved"]) == 0, "missing or unresolved")
    check(D(account.get("outstanding_debit", "0")) == ZERO and not account.get("problem"),
          "unsettled account")
    check(int(account["sales"]) == len(trades), "sales count")
    edges = months(window)
    summary = {}
    for left in edges[:-1]:
        summary[left.strftime("%Y-%m")] = dict(
            buys=0, sales=0, debits=ZERO, credits=ZERO, net=ZERO,
            open_debit_start=ZERO, open_debit_end=ZERO,
        )
    carries = []
    previous = None
    balance = D(8)
    for row in trades:
        decision, entry, exit_time = (utc(row[k]) for k in ("decision", "entry", "exit"))
        check(edges[0] <= decision < entry <= exit_time < edges[-1], "calendar")
        check(entry == decision + HOUR and exit_time - entry <= 24 * HOUR, "daily schedule")
        check(previous is None or decision > previous, "overlap or chronology")
        previous = exit_time
        debit, credit, net = (D(row[k]) for k in ("debit", "credit", "net"))
        check(debit > 0 and credit - debit == net, "money")
        balance += net
        check(balance == D(row["settled"]), "settlement")
        bought = summary[entry.strftime("%Y-%m")]
        sold = summary[exit_time.strftime("%Y-%m")]
        bought["buys"] += 1
        bought["debits"] += debit
        sold["sales"] += 1
        sold["credits"] += credit
        sold["net"] += net
        if bought is not sold:
            check(not bought["open_debit_end"] and not sold["open_debit_start"], "multiple open lots")
            bought["open_debit_end"] = sold["open_debit_start"] = debit
            carries.append({k: row[k] for k in ("symbol", "entry", "exit", "debit", "credit", "net")})
    check(balance == D(account["cash"]), "ending balance")
    free = D(8)
    prev_open = ZERO
    for data in summary.values():
        check(data["open_debit_start"] == prev_open, "carry")
        data["cash_start"] = free
        free += data["credits"] - data["debits"]
        data["cash_end"] = free
        data["no_sales"] = int(data["sales"] == 0)
        prev_open = data["open_debit_end"]
        check(free - data["cash_start"] == data["net"] + data["open_debit_start"] - prev_open,
              "monthly cash bridge")
    check(free == balance and prev_open == ZERO, "last month")
    totals = {field: sum(data[field] for data in summary.values())
              for field in ("buys", "sales", "debits", "credits", "net", "no_sales")}
    totals.update(months=len(summary), positive=sum(r["net"] > 0 for r in summary.values()),
                  negative=sum(r["net"] < 0 for r in summary.values()),
                  boundary_lots=len(carries), cash=free)
    check(totals["net"] == totals["credits"] - totals["debits"] == free - 8, "sum of months")
    return summary, totals, carries


def read(folder):
    accounts = {}
    sales = {k: [] for k in KEYS}
    for key, row in rows(folder, "Accounts.csv"):
        check(key not in accounts, ("duplicate account", key))
        accounts[key] = row
    check(set(accounts) == set(KEYS), "eight accounts")
    for key, row in rows(folder, "Sales.csv"):
        sales[key].append(row)
    return {k: attribute(k[0], accounts[k], sales[k]) for k in KEYS}


def pair(key, old, dual):
    out = dict(key)
    for field in old:
        out["old_" + field] = old[field]
        out["dual_" + field] = dual[field]
    out["dual_minus_old_net"] = dual["net"] - old["net"]
    return out


def report(release):
    verify(OLD, "Receipt.json", OLD_HASH)
    verify(NEW, "Agreement.json", release)
    old, dual = read(OLD), read(NEW)
    monthly, totals, carries = [], [], []
    for key in KEYS:
        identity = dict(zip(("window", "feed", "micro"), key))
        before, baseline, original_carries = old[key]
        after, revised, new_carries = dual[key]
        check(list(before) == list(after), "month alignment")
        pairs = [pair(dict(identity, month=m), before[m], after[m]) for m in before]
        monthly.extend(pairs)
        total = pair(identity, baseline, revised)
        total["months_ahead"] = sum(r["dual_minus_old_net"] > 0 for r in pairs)
        total["months_behind"] = sum(r["dual_minus_old_net"] < 0 for r in pairs)
        total["months_equal"] = sum(r["dual_minus_old_net"] == 0 for r in pairs)
        check(sum(r["dual_minus_old_net"] for r in pairs) == total["dual_minus_old_net"], "delta")
        totals.append(total)
        for study, crossings in (("old", original_carries), ("dual", new_carries)):
            carries.extend(dict(identity, study=study, **lot) for lot in crossings)
    check(len(monthly) == 80 and len(totals) == 8, "complete matched monthly rows")
    exports = [("Monthly.csv", monthly, list(monthly[0])), ("Totals.csv", totals, list(totals[0])),
               ("Carries.csv", carries, "window feed micro study symbol entry exit debit credit net".split())]
    check(all(not (OUT / f).exists() for f, _, _ in exports), "preserve previous exports")
    for name, records, fields in exports:
        with (OUT / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(records)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--release-sha256", required=True)
    with localcontext() as ctx:
        ctx.prec = 80
        report(cli.parse_args().release_sha256)
