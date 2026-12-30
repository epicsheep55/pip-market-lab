"""PIP-336. Attribute recorded daily settlements after the release check."""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path


OUT = Path(__file__).resolve().parent
SOURCE = OUT.parents[2] / "source"
TRIAL = OUT.parent
SOURCE_HASH = "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9"
CHOICES_HASH = "b5246c877e0a2dac549d5828252ebc3b4168c93197122397fc66b1ea2ce92165"
CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
HOUR = timedelta(hours=1)
PASS = {"busy", "late", "close", "open", "bought"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(folder, receipt, digest):
    raw = (folder / receipt).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, receipt)
    files = json.loads(raw)["files"]
    for name in ("Accounts.csv", "Reviews.csv", "Sales.csv"):
        with (folder / name).open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == files[name], name)


def groups(folder, name):
    data = {case: [] for case in CASES}
    with (folder / name).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if folder == SOURCE:
                if row["mode"] != "daily" or row["signal"] != row["execution"]:
                    continue
                feed = row["execution"]
            else:
                feed = row["feed"]
            data[row["window"], feed, row["micro"]].append(row)
    return data


def utc(text):
    stamp = datetime.fromisoformat(text)
    require(stamp.utcoffset() == timedelta(0), "UTC timestamp required")
    return stamp


def label(stamp):
    return stamp.strftime("%Y-%m")


def bounds(window):
    left = datetime({"full": 2025, "restart": 2026}[window], 8, 1, tzinfo=timezone.utc)
    right = datetime(2026, 12, 1, tzinfo=timezone.utc)
    require((right - left).days == {"full": 487, "restart": 122}[window], "calendar")
    return left, right


def attribute(window, account, reviews, sales):
    require(int(account["unresolved"]) == int(account["missing"]) == 0, "incomplete")
    require(not account.get("problem") and D(account.get("outstanding_debit", "0")) == 0,
            "open terminal debit")
    require(len(sales) == int(account["sales"]), "sales count")
    start, end = bounds(window)
    periods = {}
    left = start
    while left < end:
        right = (left + timedelta(days=32)).replace(day=1)
        periods[label(left)] = dict(days=(right-left).days, reviews=0, signals=0,
                                    refused_close=0, refused_open=0, busy=0, late=0,
                                    buys=0, sales=0, debits=D(0), credits=D(0), net=D(0),
                                    debit_in=D(0), debit_out=D(0), carried_in="", carried_out="")
        left = right
    require(left == end and len(periods) == (16 if window == "full" else 4), "partial month")
    bought = []
    cursor = start
    for r in reviews:
        require(utc(r["decision"]) == cursor < end, "review chronology")
        period = periods[label(cursor)]
        period["reviews"] += 1
        status = r["status"]
        require(status in PASS or status == "blank", ("review status", status))
        require(bool(r["symbol"]) == (status in PASS), "post-gate symbol")
        if status in PASS:
            period["signals"] += 1
        if status in {"close", "open"}:
            period["refused_" + status] += 1
        if status in {"busy", "late"}:
            period[status] += 1
        if status == "bought":
            bought.append((cursor, r["symbol"]))
        cursor += 6 * HOUR
    require(cursor == end and len(bought) == len(sales), "review completeness")

    cash = D(8)
    previous = start - HOUR
    carries = 0
    for row, funded in zip(sales, bought, strict=True):
        decision, entry, exit_time = (utc(row[k]) for k in ("decision", "entry", "exit"))
        require(funded == (decision, row["symbol"]), "review mismatch")
        require(previous < decision and entry == decision + HOUR and
                entry <= exit_time <= entry + 24 * HOUR and exit_time < end, "lot timing")
        previous = exit_time
        debit, credit, net = (D(row[k]) for k in ("debit", "credit", "net"))
        require(debit > 0 and net == credit - debit, "net")
        cash += net
        require(cash == D(row["settled"]), "settlement")
        first, last = periods[label(entry)], periods[label(exit_time)]
        first["buys"] += 1
        first["debits"] += debit
        last["sales"] += 1
        last["credits"] += credit
        last["net"] += net
        if first is not last:
            require(not first["debit_out"] and not last["debit_in"], "multiple open trades")
            first["debit_out"] = last["debit_in"] = debit
            first["carried_out"] = last["carried_in"] = row["symbol"]
            carries += 1

    free = D(8)
    opening = D(0)
    for p in periods.values():
        require(p["reviews"] == p["days"] * 4 and p["debit_in"] == opening, "opening check")
        require(p["signals"] == sum(p[key] for key in
                ("busy", "late", "refused_close", "refused_open", "buys")), "signal outcomes")
        p["cash_start"] = free
        free += p["credits"] - p["debits"]
        p["cash_end"] = free
        require(free - p["cash_start"] == p["net"] + opening - p["debit_out"], "cash flow")
        opening = p["debit_out"]
        idle = p["debit_in"] == 0 and p["buys"] == 0
        require(idle == (p["sales"] == 0 and p["debit_out"] == 0), "exposure")
        p.update(no_signals=int(not p["signals"]), no_sales=int(not p["sales"]),
                 no_buys=int(not p["buys"]), fully_idle=int(idle),
                 active_no_sales=int(not idle and not p["sales"]),
                 active_loss=int(not idle and p["net"] < 0))
    require(free == cash == D(account["cash"]) and not opening, "final cash")
    totals = dict(months=len(periods), partial_months=0, cash=free, boundary_lots=carries)
    for field in ("days", "reviews", "signals", "buys", "sales", "net", "debits", "credits",
                  "refused_close", "refused_open"):
        totals[field] = sum(p[field] for p in periods.values())
    for field in ("refused_close", "refused_open"):
        require(totals[field] == int(account[field]), field)
    require(totals["net"] == free - 8 == totals["credits"] - totals["debits"], "calendar net")
    for field in ("no_signals", "no_sales", "no_buys", "fully_idle", "active_no_sales", "active_loss"):
        names = [m for m, p in periods.items() if p[field]]
        totals[field] = len(names)
        totals[field + "_months"] = " ".join(names)
    totals["active_gain"] = sum(p["net"] > 0 for p in periods.values())
    totals["active_loss_usd"] = sum(min(D(0), p["net"]) for p in periods.values())
    return periods, totals


def read(folder):
    accounts = groups(folder, "Accounts.csv")
    reviews = groups(folder, "Reviews.csv")
    sales = groups(folder, "Sales.csv")
    if folder == TRIAL:
        path = TRIAL / "breadth/Choices.csv"
        receipt = json.loads((TRIAL / "Agreement.json").read_bytes())
        require(hashlib.sha256(path.read_bytes()).hexdigest() == receipt["schedule"] == CHOICES_HASH, "choices")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            choices = list(csv.DictReader(stream))
        require(len(choices) == 1948, "choice clock")
        for (window, feed, micro), schedule in reviews.items():
            targets = choices if window == "full" else choices[-488:]
            require(all((r["decision"], r["symbol"]) == (c["decision"], c[feed])
                        for r, c in zip(schedule, targets, strict=True)), "choice mismatch")
    result = {}
    for case in CASES:
        account, = accounts[case]
        result[case] = attribute(case[0], account, reviews.pop(case), sales.pop(case))
    return result


def paired(key, old, new):
    result = dict(key)
    for field in old:
        result["old_" + field] = old[field]
        result["new_" + field] = new[field]
    result["delta_net"] = new["net"] - old["net"]
    return result


def report(digest):
    verify(SOURCE, "Receipt.json", SOURCE_HASH)
    verify(TRIAL, "Agreement.json", digest)
    old, new = read(SOURCE), read(TRIAL)
    accounts = groups(TRIAL, "Accounts.csv")
    monthly, totals = [], []
    for case in CASES:
        key = dict(zip(("window", "feed", "micro"), case))
        a, x = old[case]
        b, y = new[case]
        require(D(accounts[case][0]["control"]) == x["cash"], "original control")
        require(list(a) == list(b), "month alignment")
        rows = [paired(dict(key, month=m), a[m], b[m]) for m in a]
        monthly.extend(rows)
        comparison = paired(key, x, y)
        require(sum(r["delta_net"] for r in rows) == comparison["delta_net"], "net change")
        for side, paths in (("old", old), ("new", new)):
            full = paths["full", *case[1:]][0]
            restart = paths["restart", *case[1:]][0]
            comparison[side + "_overlap_matches"] = sum(
                all(r[field] == full[m][field] for field in ("signals", "buys", "sales", "debits",
                    "credits", "net", "debit_in", "debit_out")) for m, r in restart.items())
        totals.append(comparison)
    require(len(monthly) == 80 and len(totals) == 8, "matched pairs")
    outputs = (("Monthly.csv", monthly), ("Totals.csv", totals))
    require(all(not (OUT / name).exists() for name, _ in outputs), "keep existing outputs")
    for name, table in outputs:
        with (OUT / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(table[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(table)
        print(name, len(table), hashlib.sha256((OUT / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--release-sha256", required=True)
    options = cli.parse_args()
    with localcontext() as ctx:
        ctx.prec = 80
        report(options.release_sha256)
