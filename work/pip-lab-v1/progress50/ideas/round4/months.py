"""Group existing weekly-filter sales by settlement month without repricing."""
import calendar
import csv
from datetime import date, datetime, timedelta
from decimal import Decimal as D, getcontext
import hashlib
import io
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RULE = "robustness/omit_jump"
SCOPE = {
    "early": ("2024-07-08", "2025-07-25", ROOT / "transfer",
              "b0b6ecceba31fa2cdeefca60629721338690fbbcb1b4e845b187c2ccb8040f8a",
              "43f5fc581d870d7dcf612b11880f4a632931c9015affab4886cd8ce6d0a4f408"),
    "all": ("2025-08-01", "2026-12-28", ROOT,
            "bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925",
            "3814b6fac5de9d28fcdeae803096a2b4c3493d486bf0cd7fc7a34af9d32bd15f"),
}
getcontext().prec = 50


def read(path, digest):
    with path.open("rb") as src:
        assert hashlib.file_digest(src, "sha256").hexdigest() == digest
    with path.open(encoding="ascii", newline="") as src:
        for row in csv.DictReader(src):
            if row["rule"] == RULE and row["micro"] in ("0", "200"):
                yield row


def empty_calendar(period, micro):
    start, end = map(date.fromisoformat, SCOPE[period][:2])
    out = {}
    while start < end:
        name = start.strftime("%Y-%m")
        last = calendar.monthrange(start.year, start.month)[1]
        stop = min(end, date(start.year, start.month, last) + timedelta(days=1))
        days = (stop-start).days
        out[name] = dict(period=period, micro=micro, month=name, days=days,
                         full=int(days == last), sales=0, gross=D(0), net=D(0), cost=D(0))
        start = stop
    return out


def summarize(period, micro, rows, account):
    assert not int(account["missing"]) and not int(account["unresolved"])
    for row in rows:
        if not row["sales"]:
            row["status"] = "inactive"
        elif row["net"] == 0:
            row["status"] = "flat"
        else:
            row["status"] = "gain" if row["net"] > 0 else "loss"
    full = [r for r in rows if r["full"]]
    partial = [r for r in rows if not r["full"]]
    best = max(rows, key=lambda r: r["net"])
    worst = min(rows, key=lambda r: r["net"])
    gross, cost, net = (sum(r[k] for r in rows) for k in ("gross", "cost", "net"))
    sales = sum(r["sales"] for r in rows)
    assert sales == int(account["sales"])
    assert gross == D(account["gross"]) and cost == D(account["cost"])
    assert gross - cost == net == D(account["total_net"]) == D(account["cash"]) - 8
    assert sum(r["sales"] > 0 for r in rows) == int(account["sale_months"])
    assert sum(r["net"] > 0 for r in rows) == int(account["positive_months"])
    assert sum(r["net"] < 0 for r in rows) == int(account["negative_months"])
    result = dict(period=period, micro=micro, sales=sales)
    for label, part in (("full", full), ("partial", partial)):
        result[label + "_months"] = len(part)
        for status in ("gain", "loss", "flat", "inactive"):
            result[label + "_" + status] = sum(r["status"] == status for r in part)
        result[label + "_net"] = sum(r["net"] for r in part)
    result.update(full_median=median(r["net"] for r in full),
                  full_losing_sum=sum(r["net"] for r in full if r["net"] < 0),
                  worst=worst["month"], worst_net=worst["net"],
                  best=best["month"], best_net=best["net"],
                  total_gross=gross, total_cost=cost, total_net=net, balance=8+net,
                  gross_without_best=gross-best["gross"],
                  balance_without_best=8+net-best["net"],
                  positive_only_with_best=int(net > 0 >= net-best["net"]),
                  gross_positive_net_loss=" ".join(
                      r["month"] for r in rows if r["gross"] > 0 > r["net"]))
    return result


def group(period):
    first, end, folder, sale_hash, account_hash = SCOPE[period]
    months = {k: empty_calendar(period, k) for k in ("0", "200")}
    accounts = [r for r in read(folder/"Accounts.csv", account_hash)
                if r.get("span", r.get("period")) == period]
    assert len(accounts) == 2 and {r["micro"] for r in accounts} == set(months)
    last_sale, balances = {}, dict.fromkeys(months, D(8))
    for r in read(folder/"Sales.csv", sale_hash):
        if r.get("span", r.get("period")) != period:
            continue
        k = r["micro"]
        decision, entry, settled = map(datetime.fromisoformat, (r["decision"], r["entry"], r["exit"]))
        assert first <= r["decision"][:10] and r["exit"][:10] < end
        assert decision < entry <= settled and (k not in last_sale or last_sale[k] < decision)
        assert settled.utcoffset() == timedelta(0)
        last_sale[k] = settled
        gross, net = D(r["gross"]), D(r["net"])
        assert gross >= net == D(r["credit"]) - D(r["debit"])
        balances[k] += net
        assert balances[k] == D(r.get("settled", r.get("closed")))
        row = months[k][settled.strftime("%Y-%m")]
        row["sales"] += 1
        row["gross"] += gross
        row["net"] += net
        row["cost"] += gross - net
    summaries = []
    for k, panel in months.items():
        account, = (r for r in accounts if r["micro"] == k)
        summaries.append(summarize(period, k, list(panel.values()), account))
    return [row for panel in months.values() for row in panel.values()], summaries


def prior_check(monthly, summaries):
    prior = ROOT / "evidence"
    statements = read(prior/"calculator/AccountsMonthly.csv",
        "7d685ab9bf7f92ac010d3bbf3f8bb597902e051a9db413bf9c5e22c1256495cd")
    records = {(r["micro"], r["month"]): r for r in statements if r["span"] == "all"}
    assert len(records) == 34
    for r in monthly:
        if r["period"] == "all":
            earlier = records.pop((r["micro"], r["month"]))
            assert r["sales"] == int(earlier["sales"]) and r["net"] == D(earlier["closed_net"])
            assert r["days"] == int(earlier["days"]) and r["full"] == 1 - int(earlier["partial"])
    assert not records
    previous = read(prior/"round2/Monthly.csv",
        "a4d5b1ad18562afb68362a6d5970282bb598fae561054c8fd9c6c07c7215cb62")
    records = {r["micro"]: r for r in previous if r["span"] == "all"}
    assert len(records) == 2
    for r in summaries:
        if r["period"] == "all":
            previous = records.pop(r["micro"])
            assert int(previous["lost"]) == r["full_loss"]
            assert int(previous["gained"]) == r["full_gain"]
            assert D(previous["median_usd"]) == r["full_median"]
            assert D(previous["partial_usd"]) == r["partial_net"]
            assert D(previous["net_usd"]) == r["total_net"]
    assert not records


def save_or_verify(filename, rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    payload = stream.getvalue().encode("ascii")
    path = HERE / filename
    if sys.argv[1:] == ["--record"]:
        with path.open("xb") as f:
            f.write(payload)
    assert path.read_bytes() == payload
    print(filename, len(rows), "verified rows")


if __name__ == "__main__":
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Use Python 3.12 with assertions enabled")
    monthly, summaries = [], []
    for name in SCOPE:
        months, accounts = group(name)
        monthly.extend(months)
        summaries.extend(accounts)
    prior_check(monthly, summaries)
    assert len(monthly) == 60 and len(summaries) == 4
    assert sum(r["sales"] for r in monthly) == 512
    passed = sum(all(r["balance"] > 8 for r in summaries if r["period"] == p) for p in SCOPE)
    queue = json.loads((ROOT/"evidence/round3/Queue.json").read_bytes())
    item, = (r for r in queue if r["id"] == "ideas")
    assert passed == item["done"] and len(SCOPE) == item["total"]
    save_or_verify("Monthly.csv", monthly)
    save_or_verify("Summary.csv", summaries)
    print("Matched all 34 prior statements and two summaries for the later archive")
    print(passed, "of", len(SCOPE), "histories above $8 at both settings")
