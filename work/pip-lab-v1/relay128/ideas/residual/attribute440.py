"""Compare settled PIP-440 and PIP-388 lots with exact arithmetic and no price inputs."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta, UTC
from fractions import Fraction as Q
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parents[1] / "progress50/ideas/round47"
library = release.parents[1] / "progress50/ideas/round51/residual"
PLAN = "2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6"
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


def schedule(rows):
    """One precommitted clock for each nomination, even on busy and late reviews."""
    times = {"kucoin": {}, "binance": {}}
    for r in rows:
        feed, t, s = r["feed"], r["decision"], r["symbol"]
        assert t not in times[feed]
        if s:
            rises = int(r["rising"])
            assert s in COINS and 4 <= rises <= 7
            hold = 72 if rises == 7 else 24
            assert r["hours"] == str(hold), (feed, t, s)
        else:
            assert r["hours"] == ""
            hold = None
        times[feed][t] = (s, hold)
    return times


def inspect(sales, reviews, timing, fee):
    """Validate occupancy and deadline in review order using only existing settlements."""
    assert fee in (Q(0), Q(".0002"))
    assert list(reviews) == sorted(reviews)
    if timing is not None:
        assert list(timing) == list(reviews)
    assert set(sales) == {t for t, r in reviews.items() if r["status"] == "bought"}
    cash, occupied = Q(8), None
    for t, r in reviews.items():
        d = datetime.fromisoformat(t)
        assert d < END and d.tzinfo == UTC
        status, symbol = r["status"], r["symbol"]
        if timing is None:
            hold = 24
        else:
            candidate, hold = timing[t]
            assert symbol == candidate and (hold in (24,72) if symbol else hold is None)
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


def matched(a, b, hold):
    """Both buys occur at D+1. A day-one stop or unchanged duration fixes the exit."""
    assert a["entry"] == b["entry"] and Q(a["buy"]) == Q(b["buy"])
    if Q(a["cap"]) == Q(b["cap"]):
        assert Q(a["units"]) == Q(b["units"]) and Q(a["debit"]) == Q(b["debit"])
    if a["reason"] == "stop" or hold == 24:
        assert a["reason"] == b["reason"] and a["exit"] == b["exit"]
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


def compare(old, new, before, after, fee, timing):
    assert list(before) == list(after)
    first, second = inspect(old, before, None, fee), inspect(new, after, timing, fee)
    names, stops, why = defaultdict(list), defaultdict(list), defaultdict(list)
    bridge = {group: [Q(0), Q(0)] for group in GROUPS}
    for t, a in before.items():
        b = after[t]
        assert a["symbol"] == b["symbol"]
        left, right = old.get(t), new.get(t)
        if not left and not right:
            continue
        if left and right:
            matched(left, right, timing[t][1])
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


def tables(original, current, timing):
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
        if k[0] == "full":
            assert list(timing[k[1]]) == times
            assert {hold for _,hold in timing[k[1]].values() if hold} == {24,72}
        selected = {t: timing[k[1]][t] for t in times}
        result, coins, paths, why, split_cost = compare(old[k], new[k], before[k], after[k], fee, selected)
        for name, account, book, net in (("PIP-388",a[k][""],old[k],result[11]),
                                         ("PIP-440",b[k][""],new[k],result[12])):
            r = checks(account, book, fee)
            assert r[1] == 8 + net
            tests.append([*k, name, *map(show, r)])
        summaries.append([*k, *exact(result)])
        symbols.extend([*k, s, *exact(v)] for s, v in coins.items())
        exits.extend([*k, *r, *exact(v)] for r, v in paths.items())
        reasons.extend([*k, *map(show, row)] for row in why)
        costs.append([*k, *map(show, turnover(old[k], new[k], fee, split_cost))])
    for name, book in (("PIP-388", old), ("PIP-440", new)):
        for feed, fee in product(("kucoin", "binance"), ("0", "200")):
            row = overlap(book["full",feed,fee], book["restart",feed,fee])
            repeated.append([name, feed, fee, *map(show, row)])
    output = {"Attribution.csv": summaries, "Symbols.csv": symbols, "Exits.csv": exits,
              "Repeated.csv": repeated, "Reasons.csv": reasons, "Bridge.csv": costs,
              "Checks.csv": tests}
    assert all(len(row) == len(t[0]) for t in output.values() for row in t)
    return output


def exit_detail(old, new, timing):
    """Split the R59 time-to-time cell without changing the seven table headers."""
    pairs = old.keys() & new.keys()
    groups = {name: [] for name in ("same_stop", "same_time", "time_stop", "long_time")}
    for t in sorted(pairs):
        a, b = old[t], new[t]
        if a["reason"] == "stop":
            label = "same_stop"
        elif timing[t][1] == 24:
            label = "same_time"
        elif b["reason"] == "stop":
            label = "time_stop"
        else:
            label = "long_time"
        groups[label].append(amounts(b)[3]-amounts(a)[3])
    assert sum(map(len,groups.values())) == len(pairs)
    return {k: (len(v), sum(v, Q(0))) for k, v in groups.items()}


def report(pin, verify=False):
    check(release/"Plan.md", PLAN)
    check(prior/"Release.json", R47_RELEASE)
    current = load(release, pin)
    original = load(prior, R47)
    path = release/"breadth/Schedule.csv"
    check(path, json.loads((release/"Agreement.json").read_bytes())["schedule"])
    with path.open(encoding="ascii",newline="") as stream:
        timing = schedule(csv.DictReader(stream))
    output = tables(original, current, timing)
    for k, row in zip(KEYS, output["Attribution.csv"][1:], strict=True):
        groups = exit_detail(original[1][k], current[1][k], timing[k[1]])
        assert sum(n for n,_ in groups.values()) == row[3]
        assert sum(v for _,v in groups.values()) == Q(row[10])
        print(" ".join(k), *(f"{s}={n}/{show(v)}" for s,(n,v) in groups.items()))
    if not verify:
        assert not any((here/name).exists() for name in output)
    for name, table in output.items():
        f = StringIO(newline="")
        csv.writer(f, lineterminator="\n").writerows(table)
        expected = f.getvalue().encode("ascii")
        if not verify:
            with (here/name).open("xb") as out:
                out.write(expected)
        assert (here/name).read_bytes() == expected
        print(name, len(table)-1, sha256((here/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    assert len(sys.argv) == 3 and sys.argv[1] in ("--release","--verify")
    report(sys.argv[2], sys.argv[1]=="--verify")
