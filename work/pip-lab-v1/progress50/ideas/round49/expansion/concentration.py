"""PIP-395. Follow each released nomination through sizing and settlement.

Adapted from the checked round47/expansion/concentration.py, SHA-256
c2eb88295fb2368bb0e9dc55381ec2ed3594bcab2ad2178cd6ca1f8f6d904739.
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
RAW = OUT.parents[1] / "round47"
RAW_RELEASE = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
DIAGNOSTICS = "4a464f7c7a15d66eaa12966da7501ba16060088da23025b38d9c8c1334defc63"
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


def compare_rows(before, after):
    """Track identical nominated decisions separately from other gains and losses."""
    same = set(before) & set(after)
    old, new = [{k for k, status in mapping.items() if status == "bought"} for mapping in (before, after)]
    paired = dict(same_pick=len(same), both_funded=len(old & new),
                  funded_old_only_same=len((old-new) & same), funded_new_only_same=len((new-old) & same),
                  funded_old_only_changed=len(old-set(after)), funded_new_only_changed=len(new-set(before)),
                  new_only_former_busy=sum(before[k] == "busy" for k in (new-old) & same),
                  old_only_now_busy=sum(after[k] == "busy" for k in (old-new) & same))
    require(len(old) == paired["both_funded"] + paired["funded_old_only_same"] +
            paired["funded_old_only_changed"], "original choice attribution")
    require(len(new) == paired["both_funded"] + paired["funded_new_only_same"] +
            paired["funded_new_only_changed"], "revised choice attribution")
    return paired


def prior_comparison(raw, new, previous_accounts, accounts):
    old_reviews, new_reviews = (lib["groups"](root, "Reviews.csv") for root in (RAW, NEW))
    old_sales, new_sales = (lib["groups"](root, "Sales.csv") for root in (RAW, NEW))
    log = OUT / "Changes.csv"
    require(hashlib.sha256(log.read_bytes()).hexdigest() == DIAGNOSTICS, "nomination audit changed")
    with log.open(encoding="utf-8", newline="") as stream:
        picks = {(r["feed"], r["decision"]): (r["raw"], r["new"]) for r in csv.DictReader(stream)}
    pairs, detail = [], []
    for case in lib["CASES"]:
        window, feed, micro = case
        tag = dict(window=window, feed=feed, micro=micro)
        left, right = old_reviews.pop(case), new_reviews.pop(case)
        for a, b in zip(left, right, strict=True):
            require(a["decision"] == b["decision"] and
                    picks[feed, a["decision"]] == (a["symbol"], b["symbol"]), "pre-score mismatch")
        pools = [{(p["decision"], p["symbol"]): p["status"] for p in ledger if p["symbol"]}
                 for ledger in (left, right)]
        values = []
        for rows in (old_sales.pop(case), new_sales.pop(case)):
            amounts = dict.fromkeys(NAMES, D(0))
            for r in rows:
                amounts[r["symbol"]] += D(r["credit"]) - D(r["debit"])
            values.append(amounts)
        brief = []
        for i, study in enumerate((raw, new)):
            _, totals, layers, _, balance = study[case]
            require(sum(values[i].values()) + 8 == balance, "net from recorded sales")
            top = max(NAMES, key=values[i].get)
            positive = max(D(0), values[i][top])
            record = dict(totals, net=balance-8, top_gain_name=top if positive else "",
                          top_gain=positive, net_without_top=balance-8-positive)
            for layer in LAYERS:
                record[layer + "_leader"] = layers[layer]["top"]
                record[layer + "_max_pct"] = layers[layer]["top_pct"]
            account = (previous_accounts, accounts)[i][case][0]
            require(record["net_without_top"] + 8 == D(account["no_asset"]), "top coin accounting")
            require(record["top_gain_name"] == account["top"], "top coin identifier")
            brief.append(record)
        require(new[case][-1] == D(accounts[case][0]["cash"]), "new cash")
        pairs.append(dict(pair(tag, *brief), **compare_rows(*pools)))
        for name in NAMES:
            local = [{k: v for k, v in pool.items() if k[1] == name} for pool in pools]
            detail.append(dict(pair(dict(tag, symbol=name),
                dict(raw[case][0][name], net=values[0][name]),
                dict(new[case][0][name], net=values[1][name])), **compare_rows(*local)))
    return pairs, detail


def run(agreement, digest):
    lib["verify"](OLD, "Receipt.json", lib["SOURCE_HASH"])
    lib["verify"](NEW, "Agreement.json", agreement)
    lib["verify"](RAW, "Agreement.json", RAW_RELEASE)
    path = NEW / "breadth/Choices.csv"
    require(hashlib.sha256(path.read_bytes()).hexdigest() == digest, "schedule digest")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        schedule = list(csv.DictReader(stream))
    require(len(schedule) == 1948, "schedule length")
    daily, _ = read(OLD, None)
    revised, accounts = read(NEW, schedule)
    raw, prior_accounts = read(RAW, None)
    prior, names = prior_comparison(raw, revised, prior_accounts, accounts)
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
    files = (("Coins.csv", coins), ("Layers.csv", layers), ("Causes.csv", causes), ("Busy.csv", busy),
             ("R47.csv", prior), ("R47Coins.csv", names))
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
