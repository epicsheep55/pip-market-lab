"""Compare settled PIP-433 and PIP-388 lots with exact arithmetic and no price inputs."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta, UTC
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parent / "round47"
library = release.parent / "round51/residual"
PLAN = "036125ec1be1746d63de685d5a8964c9dd6177da53c6505b16b1fa7bbe98f994"
R59 = "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
R59_RELEASE = "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3"
DAILY = "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112"
assert sha256((library / "attribute51.py").read_bytes()).hexdigest() == (
    "a8379656e4ecc9e82ad058462b220692710c0dc7a544b37f16f3834d130407da")
sys.path.insert(0, str(library))
from attribute51 import (CID, COINS, FIELDS, H, KEYS, R47, R47_RELEASE, amounts,
                         check, effect, exact, load, show, summed)

END = datetime(2026, 12, 1, tzinfo=UTC)
REJECT = ("busy", "late", "close", "open")
LEVELS = "sales debit gross fixed other_cost cost cash".split()
GROUPS = ("shared", "lost", "added")
SUMMARY = ("sales cash best no_best top top_net no_asset zec_count zec_net "
           "other_net no_zec top_to_margin").split()
BRIDGE = CID + [p + "_" + name for p in ("old", "new") for name in LEVELS] + [
    name + "_delta" for name in LEVELS
] + [p + "_" + measure for p in GROUPS for measure in ("gross_delta", "cost_saving")]
REASONS = CID + "change other_review count gross_delta cost_saving signed_delta".split()
STRATEGY = {24: "PIP-388", 48: "PIP-433", 72: "PIP-426"}
HORIZONS = CID + ("hours strategy sales stops debit debit_over_start gross fixed other_cost "
                  "cost net cash daily passive best no_best top top_net no_asset zec_count "
                  "zec_net no_zec best_month month_net no_month empty_months passed").split()


def inspect(sales, reviews, hold, fee):
    """Validate occupancy and deadline in review order using only existing settlements."""
    assert hold in (24, 48) and fee in (Q(0), Q(".0002"))
    assert list(reviews) == sorted(reviews)
    assert set(sales) == {t for t, r in reviews.items() if r["status"] == "bought"}
    cash, occupied = Q(8), None
    for t, r in reviews.items():
        d = datetime.fromisoformat(t)
        assert d < END and d.tzinfo == UTC
        status, symbol = r["status"], r["symbol"]
        if not symbol:
            assert status == "blank"
            continue
        assert symbol in COINS
        if occupied is not None and d <= occupied:
            assert status == "busy", t
            continue
        if d + (hold + 1)*H >= END:
            assert status == "late", t
            continue
        assert status in ("close", "open", "bought")
        if status != "bought":
            continue
        trade = sales[t]
        assert trade["decision"] == t and trade["symbol"] == symbol
        entry, ex = (datetime.fromisoformat(trade[k]) for k in ("entry", "exit"))
        assert entry == d+H and entry <= ex <= entry+hold*H and (ex-entry) % H == timedelta()
        assert trade["reason"] == ("time" if ex == entry+hold*H else "stop")
        q, _, cost, net = amounts(trade)
        buy, sell, debit, credit, cap = (Q(trade[k]) for k in ("buy","sell","debit","credit","cap"))
        assert cap == min(Q(".62"), cash / 10) and Q(".42") <= q*buy < debit <= cap
        assert q*buy*Q("1.001")+fee == debit and q*sell*Q(".999")-fee == credit > 0
        assert cost >= 2*fee
        cash += net
        assert cash == Q(trade["settled"])
        occupied = ex
    return cash


def matched(a, b):
    """Both buys occur at D+1. A day-one stop binds both accounts."""
    assert a["entry"] == b["entry"] and Q(a["buy"]) == Q(b["buy"])
    if Q(a["cap"]) == Q(b["cap"]):
        assert Q(a["units"]) == Q(b["units"]) and Q(a["debit"]) == Q(b["debit"])
    if a["reason"] == "stop":
        assert b["reason"] == "stop" and a["exit"] == b["exit"]
        assert Q(a["sell"]) == Q(b["sell"]) and amounts(a)[1] == amounts(b)[1]
        if Q(a["units"]) == Q(b["units"]):
            assert Q(a["net"]) == Q(b["net"])
    else:
        # The longer position can first stop during the old scheduled sale hour.
        assert b["exit"] >= a["exit"]


def split(a, b):
    g = (Q(b["gross"]) if b else Q(0)) - (Q(a["gross"]) if a else Q(0))
    saving = (amounts(a)[2] if a else Q(0)) - (amounts(b)[2] if b else Q(0))
    return g, saving


def compare(old, new, before, after, fee):
    assert list(before) == list(after)
    first, second = inspect(old, before, 24, fee), inspect(new, after, 48, fee)
    names, stops, why = defaultdict(list), defaultdict(list), defaultdict(list)
    bridge = {group: [Q(0), Q(0)] for group in GROUPS}
    for t, a in before.items():
        b = after[t]
        assert a["symbol"] == b["symbol"]
        left, right = old.get(t), new.get(t)
        if not left and not right:
            continue
        if left and right:
            matched(left, right)
            group = "shared"
        else:
            group, status = ("lost", b["status"]) if left else ("added", a["status"])
            assert status in REJECT
            assert not (group == "added" and status == "late")
        row = effect(left, right)
        g, saving = split(left, right)
        assert g + saving == row[10]
        bridge[group][0] += g
        bridge[group][1] += saving
        if group != "shared":
            why[group, status].append((g, saving))
        names[a["symbol"]].append(row)
        exits = tuple(r["reason"] if r else "absent" for r in (left, right))
        stops[exits].append(row)
    by_name = {s: summed(names[s]) for s in COINS}
    by_exit = {k: summed(stops[k]) for k in product(("stop", "time", "absent"), repeat=2)
               if k != ("absent", "absent")}
    total = summed(list(by_name.values()))
    assert total == summed(list(by_exit.values()))
    assert total[0]+total[1] == len(old) and total[0]+total[2] == len(new)
    assert total[10] == second-first
    reasons = []
    for group, status in product(("lost", "added"), REJECT):
        rows = why[group, status]
        g, c = (sum((row[i] for row in rows), Q(0)) for i in (0, 1))
        reasons.append([group, status, len(rows), g, c, g+c])
    for i, label in enumerate(GROUPS):
        assert sum(bridge[label]) == total[7+i]
        if i:
            assert sum(r[2] for r in reasons if r[0] == label) == total[i]
            assert sum(r[5] for r in reasons if r[0] == label) == total[7+i]
    assert bridge["shared"] == [total[4]+total[5], total[6]]
    zec = by_name["ZEC"][10]
    moved = sum(old[t]["exit"] != new[t]["exit"] for t in old.keys() & new.keys()
                if old[t]["reason"] == new[t]["reason"] == "stop")
    assert moved == 0
    return total+[zec, total[10]-zec, moved], by_name, by_exit, reasons, bridge


def levels(book, fee):
    debit, gross, net = (sum((Q(r[field]) for r in book.values()), Q(0))
                         for field in ("debit", "gross", "net"))
    fixed = 2*fee*len(book)
    return [len(book), debit, gross, fixed, gross-net-fixed, gross-net, 8+net]


def turnover(old, new, fee, bridge):
    a, b = (levels(book, fee) for book in (old, new))
    diffs = [y-x for x, y in zip(a, b, strict=True)]
    assert diffs[2]-diffs[5] == diffs[6] and diffs[3]+diffs[4] == diffs[5]
    assert sum(v[0] for v in bridge.values()) == diffs[2]
    assert sum(v[1] for v in bridge.values()) == -diffs[5]
    return a+b+diffs+[x for g in GROUPS for x in bridge[g]]


def checks(account, book, fee):
    assert account["missing"] == account["unresolved"] == "0"
    by_name = defaultdict(Q)
    count, _, gross, _, _, cost, cash = levels(book, fee)
    assert int(account["sales"]) == count and Q(account["gross"]) == gross
    assert Q(account["cost"]) == cost and Q(account["cash"]) == cash
    for r in book.values():
        by_name[r["symbol"]] += Q(r["net"])
    best = max([Q(0), *(Q(r["net"]) for r in book.values())])
    top = min((s for s in by_name if by_name[s] > 0), key=lambda s: (-by_name[s], s), default="")
    strongest, zec = by_name[top], by_name["ZEC"]
    assert account["top"] == top and Q(account["no_asset"]) == cash-strongest
    assert Q(account["no_best"]) == cash-best and Q(account["no_zec"]) == cash-zec
    return [count, cash, best, cash-best, top, strongest, cash-strongest,
            sum(r["symbol"] == "ZEC" for r in book.values()), zec, cash-8-zec,
            cash-zec, str(strongest/(cash-8)) if cash > 8 else ""]


def overlap(full, restart):
    """Identical order and sale terms count once. Running cash can reset."""
    boundary = "2026-08-01T00:00Z"
    assert all(t >= boundary for t in restart)
    def identity(t, r):
        return (t, r["symbol"], r["entry"], r["exit"], r["reason"],
                *(Q(r[k]) for k in ("units", "buy", "sell", "debit", "credit", "gross", "net", "cap")))
    a, b = ({identity(t, r) for t, r in book.items()} for book in (full, restart))
    same = a & b
    recent = {k for k in a if k[0] >= boundary}
    return [len(a), len(b), len(same), len(recent-same), len(b-same), len(a|b),
            sum((Q(full[k[0]]["net"]) for k in same), Q(0))]


def tables(original, current):
    a, old, before = original
    b, new, after = current
    fractions = [name+"_exact" for name in FIELDS[4:7]]
    summaries = [CID + FIELDS + ["zec_delta", "other_delta", "moved_stops"] + fractions]
    symbols = [CID + ["symbol"] + FIELDS + fractions]
    exits = [CID + ["old_exit", "new_exit"] + FIELDS + fractions]
    repeated = ["strategy feed micro full_sales restart_sales repeated suffix_only restart_only distinct repeated_net".split()]
    reasons, costs, tests = [REASONS], [BRIDGE], [CID+["strategy"]+SUMMARY]
    for k in KEYS:
        fee = Q(int(k[2]), 10**6)
        start = datetime(2025 if k[0] == "full" else 2026, 8, 1, tzinfo=UTC)
        times = [(start+i*6*H).strftime("%Y-%m-%dT%H:%MZ") for i in range((END-start)//(6*H))]
        assert list(before[k]) == times
        result, coins, paths, why, split_cost = compare(old[k], new[k], before[k], after[k], fee)
        for name, account, book, net in (("PIP-388",a[k][""],old[k],result[11]),
                                         ("PIP-433",b[k][""],new[k],result[12])):
            r = checks(account, book, fee)
            assert r[1] == 8 + net
            tests.append([*k, name, *map(show, r)])
        summaries.append([*k, *exact(result)])
        symbols.extend([*k, s, *exact(v)] for s, v in coins.items())
        exits.extend([*k, *r, *exact(v)] for r, v in paths.items())
        reasons.extend([*k, *map(show, row)] for row in why)
        costs.append([*k, *map(show, turnover(old[k], new[k], fee, split_cost))])
    for name, book in (("PIP-388", old), ("PIP-433", new)):
        for feed, fee in product(("kucoin", "binance"), ("0", "200")):
            row = overlap(book["full",feed,fee], book["restart",feed,fee])
            repeated.append([name, feed, fee, *map(show, row)])
    output = {"Attribution.csv": summaries, "Symbols.csv": symbols, "Exits.csv": exits,
              "Repeated.csv": repeated, "Reasons.csv": reasons, "Bridge.csv": costs,
              "Checks.csv": tests}
    assert all(len(row) == len(t[0]) for t in output.values() for row in t)
    return output


def controls():
    path = release.parents[1]/"source/Accounts.csv"
    check(path, DAILY)
    values = {}
    with path.open(encoding="ascii", newline="") as stream:
        for r in csv.DictReader(stream):
            if r["mode"] != "daily" or r["signal"] != r["execution"]:
                continue
            k = r["window"], r["execution"], r["micro"]
            assert k not in values and r["missing"] == r["unresolved"] == "0"
            values[k] = (Q(r["cash"]), Q(r["passive"]))
    assert set(values) == set(KEYS)
    return values


def best_positive(bucket):
    name = min((s for s in bucket if bucket[s] > 0), key=lambda s: (-bucket[s], s), default="")
    return name, bucket.get(name, Q(0))


def duration(k, hours, account, book, control):
    """Sum published cash flows independently of the paired decomposition."""
    window, _, micro = k
    start = datetime(2025 if window == "full" else 2026, 8, 1, tzinfo=UTC)
    months = {f"{y}-{m:02d}": Q(0) for y in (2025, 2026) for m in range(1, 13)
              if start <= datetime(y, m, 1, tzinfo=UTC) < END}
    assert len(months) == (16 if window == "full" else 4)
    traded = set()
    coins = defaultdict(Q)
    count = len(book)
    stops = zec_count = 0
    debit = credit = gross = best = Q(0)
    daily, passive = control
    assert account["missing"] == account["unresolved"] == "0"
    assert (Q(account["control"]), Q(account["passive"])) == (daily, passive)
    for t in sorted(book):
        row = book[t]
        d, entry, ex = (datetime.fromisoformat(stamp) for stamp in (t,row["entry"],row["exit"]))
        assert d.tzinfo == entry.tzinfo == ex.tzinfo == UTC
        assert start <= d and d+H == entry <= ex <= entry+hours*H < END
        assert row["decision"] == t and row["symbol"] in COINS
        assert row["reason"] == ("time" if ex == entry+hours*H else "stop")
        debit += Q(row["debit"])
        credit += Q(row["credit"])
        gross += Q(row["gross"])
        gain = Q(row["credit"])-Q(row["debit"])
        assert gain == Q(row["net"]) and 8+credit-debit == Q(row["settled"])
        best = max(best, gain)
        stops += row["reason"] == "stop"
        zec_count += row["symbol"] == "ZEC"
        coins[row["symbol"]] += gain
        month = ex.strftime("%Y-%m")
        months[month] += gain
        traded.add(month)
    net, cash = credit-debit, 8+credit-debit
    assert sum(coins.values()) == sum(months.values()) == net
    cost, fixed = gross-net, Q(2*int(micro)*count, 10**6)
    assert cost >= fixed
    top, amount = best_positive(coins)
    month, month_net = best_positive(months)
    zec = coins.get("ZEC", Q(0))
    assert count == int(account["sales"]) and stops == int(account["stops"])
    assert top == account["top"]
    for field, value in (("cash",cash), ("gross",gross), ("cost",cost), ("no_best",cash-best),
                         ("no_asset",cash-amount), ("no_zec",cash-zec)):
        assert Q(account[field]) == value, (k, hours, field)
    passed = cash > max(8, daily, passive) and (window != "full" or (
        count >= 100 and cash-best > 8 and cash-amount > 8))
    return [*k, hours, STRATEGY[hours], count, stops, debit, debit/8, gross, fixed,
            cost-fixed, cost, net, cash, daily, passive, best, cash-best, top, amount,
            cash-amount, zec_count, zec, cash-zec, month, month_net, cash-month_net,
            len(months)-len(traded), int(passed)]


def horizons(original, current, longer, reference):
    table = [HORIZONS]
    for k in KEYS:
        schedule = [(t, r["symbol"]) for t, r in original[2][k].items()]
        for hours, records in ((24, original), (48, current), (72, longer)):
            accounts, books, reviews = records
            assert schedule == [(t, r["symbol"]) for t, r in reviews[k].items()]
            assert books[k].keys() == {t for t,r in reviews[k].items() if r["status"] == "bought"}
            assert all(r["symbol"] == reviews[k][t]["symbol"] for t,r in books[k].items())
            row = duration(k, hours, accounts[k][""], books[k], reference[k])
            assert len(row) == len(HORIZONS)
            shown = list(map(show, row))
            assert all(Q(s) == v for s, v in zip(shown, row, strict=True) if isinstance(v, Q))
            table.append(shown)
    assert len(table) == 25
    return table


def report(pin):
    check(release/"Plan.md", PLAN)
    check(prior/"Release.json", R47_RELEASE)
    longer = release.parent/"round59"
    check(longer/"Release.json", R59_RELEASE)
    current = load(release, pin)
    original = load(prior, R47)
    output = tables(original, current)
    output["Horizons.csv"] = horizons(original, current, load(longer, R59), controls())
    assert not any((here/name).exists() for name in output)
    for name, table in output.items():
        with (here/name).open("x", encoding="ascii", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(table)
        print(name, len(table)-1, sha256((here/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    assert len(sys.argv) == 3 and sys.argv[1] == "--release"
    report(sys.argv[2])
