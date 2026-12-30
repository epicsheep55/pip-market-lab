"""PIP-388. Follow each released nomination through sizing and settlement.

Adapted from the checked round41/expansion/concentration.py, SHA-256
02d181ba07dfcee917f95226125d645bb3a810bcf0afa959a469ea79bfcbcd17.
Counts use the approved choices unchanged. Each purchase requires a completed sale.
"""
import argparse
import csv
import hashlib
import runpy
from collections import Counter
from decimal import Decimal as D, localcontext
from pathlib import Path


OUT = Path(__file__).resolve().parent
NEW = OUT.parent
PRIOR = OUT.parents[1] / "round29/expansion/months.py"
if hashlib.sha256(PRIOR.read_bytes()).hexdigest() != "0d5145bf3d65d4856f857fd26abcd1ecd9949027a5d06d7736a0e7af369e0be5":
    raise ValueError("prior schema reader changed")
lib = runpy.run_path(str(PRIOR))
OLD, utc, hour, require = lib["SOURCE"], lib["utc"], lib["HOUR"], lib["require"]
NAMES = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
LAYERS = ("nominations", "bought", "debit")
STATUSES = ("busy", "late", "close", "open", "bought")
KEYS = ("nominations", *STATUSES, "busy_same", "busy_other", "principal", "debit")
PLACES = D("0.000000000001")


def pct(part, total):
    return (100 * D(part) / total).quantize(PLACES) if total else ""


def concentration(by_name, field):
    values = {s: by_name[s][field] for s in NAMES}
    total = sum(values.values())
    if not total:
        return dict(total=0, active=0, top="", top_value="", top_pct="", hhi="")
    leader = max(NAMES, key=values.get)
    hhi = sum(D(v) ** 2 for v in values.values()) / D(total) ** 2
    return dict(total=total, active=sum(v > 0 for v in values.values()), top=leader,
                top_value=values[leader], top_pct=pct(values[leader], total), hhi=hhi.quantize(PLACES))


def tally(reviews, sales, micro):
    # One observation per decision. A position still blocks entry on its exit hour.
    coins = {s: {field: 0 for field in KEYS} for s in NAMES}
    blocked = Counter()
    active = None
    cash = D(8)
    cursor = None
    accepted = 0
    for review in reviews:
        d, s, status = utc(review["decision"]), review["symbol"], review["status"]
        require(cursor is None or cursor + 6 * hour == d, "review cadence")
        cursor = d
        if active and active[1] < d:
            active = None
        if not s:
            require(status == "blank", "missing symbol")
            continue
        require(s in NAMES and status in STATUSES, "unknown symbol or status")
        require((status == "busy") == (active is not None), "position check")
        item = coins[s]
        item["nominations"] += 1
        item[status] += 1
        if status == "busy":
            owner = active[0]
            blocked[s, owner] += 1
            item["busy_same" if s == owner else "busy_other"] += 1
        elif status == "bought":
            require(accepted < len(sales), "missing funded sale")
            sale = sales[accepted]
            accepted += 1
            entry, exit_time = utc(sale["entry"]), utc(sale["exit"])
            require(sale["decision"] == review["decision"] and sale["symbol"] == s, "sale identity")
            require(entry == d + hour and entry <= exit_time <= entry + 24 * hour, "lot chronology")
            principal = D(sale["units"]) * D(sale["buy"])
            debit = D(sale["debit"])
            require(debit == principal * D("1.001") + D(micro) / 1_000_000, "debit components")
            require(D(".42") <= principal < debit <= D(".62"), "purchase size")
            require(D(sale["credit"]) - debit == D(sale["net"]), "net")
            cash += D(sale["net"])
            require(cash == D(sale["settled"]), "recorded settlement")
            item["principal"] += principal
            item["debit"] += debit
            active = (s, exit_time)
    require(accepted == len(sales), "extra sale")
    completed = Counter(r["symbol"] for r in sales)
    for s, item in coins.items():
        require(sum(item[k] for k in STATUSES) == item["nominations"], "nomination attribution")
        require(item["busy_same"] + item["busy_other"] == item["busy"], "blockers")
        require(completed[s] == item["bought"], "symbol settlements")
    sums = {k: sum(v[k] for v in coins.values()) for k in KEYS}
    require(sums["bought"] == accepted and sums["busy"] == sum(blocked.values()), "status totals")
    sums["blank"] = len(reviews) - sums["nominations"]
    sums["failed_size_checks"] = sums["close"] + sums["open"]
    layers = {k: concentration(coins, k) for k in LAYERS}
    for item in coins.values():
        for k in LAYERS:
            item[k + "_pct"] = pct(item[k], sums[k])
    return coins, sums, layers, blocked, cash


def read(folder, schedule):
    accounts, reviews, sales = [lib["groups"](folder, name + ".csv")
                                for name in ("Accounts", "Reviews", "Sales")]
    results = {}
    for case in lib["CASES"]:
        window, feed, micro = case
        start, end = lib["bounds"](window)
        r = reviews[case]
        require(utc(r[0]["decision"]) == start and utc(r[-1]["decision"]) + 6 * hour == end, "window")
        if schedule is not None:
            choices = schedule if window == "full" else schedule[-488:]
            require(all((p["decision"], p["symbol"]) == (q["decision"], q[feed])
                        for p, q in zip(r, choices, strict=True)), "frozen nominations")
        account, = accounts[case]
        require(int(account["missing"]) == int(account["unresolved"]) == 0, "incomplete account")
        require(D(account.get("outstanding_debit", "0")) == 0 and not account.get("problem"), "outstanding")
        require(all(utc(t["exit"]) < end for t in sales[case]), "sale outside window")
        result = tally(r, sales.pop(case), micro)
        del reviews[case]
        totals = result[1]
        require(totals["nominations"] + totals["blank"] == (end-start) // (6*hour), "review count")
        require(D(account["cash"]) == result[-1] and int(account["sales"]) == totals["bought"], "cash")
        require(all(int(account["refused_" + gate]) == totals[gate] for gate in ("close", "open")), "refusals")
        results[case] = result
    return results, accounts


def pair(row, old, new):
    return dict(row, **{f"{label}_{k}": value for label, values in (("old", old), ("new", new))
                        for k, value in values.items()})


def run(agreement, digest):
    lib["verify"](OLD, "Receipt.json", lib["SOURCE_HASH"])
    lib["verify"](NEW, "Agreement.json", agreement)
    path = NEW / "breadth/Choices.csv"
    require(hashlib.sha256(path.read_bytes()).hexdigest() == digest, "schedule digest")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        schedule = list(csv.DictReader(stream))
    require(len(schedule) == 1948, "schedule length")
    daily, _ = read(OLD, None)
    revised, accounts = read(NEW, schedule)
    coins, layers, causes, busy = [], [], [], []
    for case in lib["CASES"]:
        row = dict(zip(("window", "feed", "micro"), case))
        a, b = daily[case], revised[case]
        require(a[-1] == D(accounts[case][0]["control"]), "matched daily control")
        causes.append(pair(row, a[1], b[1]))
        for name in NAMES:
            coins.append(pair(dict(row, symbol=name), a[0][name], b[0][name]))
        for field in LAYERS:
            entry = pair(dict(row, layer=field), a[2][field], b[2][field])
            for k in ("hhi", "top_pct"):
                x, y = entry["old_" + k], entry["new_" + k]
                entry["change_" + k] = y - x if x != "" and y != "" else ""
            layers.append(entry)
        for symbol, held in sorted(set(a[3]) | set(b[3])):
            busy.append(dict(row, nominee=symbol, held=held, old=a[3][symbol, held], new=b[3][symbol, held]))
    require((len(coins), len(layers), len(causes)) == (56, 24, 8), "matched counts")
    files = (("Coins.csv", coins), ("Layers.csv", layers), ("Causes.csv", causes), ("Busy.csv", busy))
    require(all(not (OUT / f).exists() for f, _ in files), "preserve earlier output")
    for name, data in files:
        fields = list(data[0]) if data else "window feed micro nominee held old new".split()
        with (OUT / name).open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
        print(name, len(data), hashlib.sha256((OUT / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agreement", required=True)
    parser.add_argument("--choices", required=True)
    args = parser.parse_args()
    with localcontext() as ctx:
        ctx.prec = 80
        run(args.agreement, args.choices)
