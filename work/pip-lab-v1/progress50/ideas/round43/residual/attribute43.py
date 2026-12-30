"""Signed attribution by decision from released sales only. No pricing or replay."""
import csv
from datetime import datetime, timedelta
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

release = Path(__file__).resolve().parents[1]
prior = release.parent / "round37/residual"
assert sha256((prior / "attribute37.py").read_bytes()).hexdigest() == (
    "7f92a80940289d3fd34d25c9ff75480dbea3b848c6a9d957b2f5ed194fd2e9a2")
sys.path.insert(0, str(prior))
from attribute37 import D, by_case, checked, rows, totals, FIELDS

BASE = "common changed changed_delta removed removed_delta added added_delta total_delta".split()
EXTRA = ("exact resized resized_delta directly_displaced indirectly_displaced "
         "common_extended unchanged_after_extension added_extended "
         "removed_sizing added_sizing").split()
H = timedelta(hours=1)


def stamp(value):
    return value.strftime("%Y-%m-%dT%H:%MZ")


def audit(book, reviews, picks, renewals=None):
    assert set(book) == {t for t, r in reviews.items() if r["status"] == "bought"}
    assert list(reviews) == list(picks) == sorted(picks)
    if renewals is not None:
        assert book.keys() == renewals.keys()
    last = None
    blockers, extended = {}, set()
    for t, r in reviews.items():
        assert r["symbol"] == picks[t] and (r["status"] == "blank") == (not picks[t])
        if not picks[t]:
            continue
        busy = last is not None and t <= book[last]["exit"]
        assert busy == (r["status"] == "busy"), t
        if busy:
            blockers[t] = last
        if t not in book:
            continue
        sale = book[t]
        assert sale["symbol"] == picks[t]
        d, entry, end = map(datetime.fromisoformat, (t, sale["entry"], sale["exit"]))
        assert entry == d + H and entry <= end and D(sale["debit"]) <= D(sale["cap"]) <= D(".62")
        if renewals is not None:
            row = renewals[t]
            assert row["symbol"] == picks[t]
            assert row["review"] == stamp(d+24*H) and row["fresh"] == picks[stamp(d+18*H)]
            assert row["status"] in ("extended", "stopped", "late", "different", "close", "open")
            assert (row["status"] == "stopped") == (end < d + 24*H)
            if row["status"] != "stopped":
                exclusive = datetime.fromisoformat(next(reversed(picks))) + 6*H
                assert (row["status"] == "late") == (d+49*H >= exclusive)
            if row["status"] == "extended":
                extended.add(t)
                assert picks[stamp(d+18*H)] == picks[t]
                assert end >= d + 24*H
        deadline = d + (49 if t in extended else 25)*H
        assert sale["reason"] in ("stop", "time") and end <= deadline
        assert (sale["reason"] == "time") == (end == deadline)
        last = t
    return totals(book), blockers, extended


def classify(old, new, extended):
    assert old["symbol"] == new["symbol"] and old["entry"] == new["entry"]
    assert D(old["buy"]) == D(new["buy"])
    if D(old["units"]) != D(new["units"]):
        assert D(old["cap"]) != D(new["cap"]) and D(old["debit"]) != D(new["debit"])
        return "resized"
    assert D(old["debit"]) == D(new["debit"])
    if old["exit"] == new["exit"] and old["reason"] == new["reason"]:
        assert all(D(old[f]) == D(new[f]) for f in ("sell", "credit", "net", "gross"))
        return "exact"
    assert extended and old["reason"] == "time" and new["exit"] >= old["exit"]
    return "changed"


def compare(old, new, before, after, picks, renewals):
    a, old_busy, _ = audit(old, before, picks)
    b, new_busy, ext = audit(new, after, picks, renewals)
    shared = old.keys() & new.keys()
    labels = {t: classify(old[t], new[t], t in ext) for t in shared}
    groups = {}
    for name in ("ZEC", "other"):
        times = {t for t in old.keys() | new.keys() if (picks[t] == "ZEC") == (name == "ZEC")}
        common = times & shared
        exact = {t for t in common if labels[t] == "exact"}
        changed = {t for t in common if labels[t] == "changed"}
        resized = {t for t in common if labels[t] == "resized"}
        removed, added = times - new.keys(), times - old.keys()
        direct = removed_sizing = added_sizing = 0
        for t in removed:
            if after[t]["status"] in ("close", "open"):
                removed_sizing += 1
                continue
            blocker = new_busy[t]
            if blocker in shared:
                assert blocker in ext and old[blocker]["exit"] < t
                direct += 1
        for t in added:
            if before[t]["status"] in ("close", "open"):
                added_sizing += 1
                continue
            assert old_busy[t] not in shared
        effect = sum((D(new[t]["net"]) - D(old[t]["net"]) for t in changed), D(0))
        size = sum((D(new[t]["net"]) - D(old[t]["net"]) for t in resized), D(0))
        lost = -sum((D(old[t]["net"]) for t in removed), D(0))
        gained = sum((D(new[t]["net"]) for t in added), D(0))
        groups[name] = [len(common), len(changed), effect, len(removed), lost, len(added), gained,
                        effect + size + lost + gained, len(exact), len(resized), size, direct,
                        len(removed)-direct-removed_sizing, len(common & ext), len(exact & ext),
                        len(added & ext), removed_sizing, added_sizing]
    total = [x + y for x, y in zip(*groups.values(), strict=True)]
    assert total[0] == total[1] + total[8] + total[9]
    assert total[0] + total[3] == len(old) and total[0] + total[5] == len(new)
    assert total[7] == b["cash"] - a["cash"]
    assert total[13] + total[15] == len(ext)
    z = b["zec_net"] - a["zec_net"]
    o = b["other_net"] - a["other_net"]
    assert [z, o] == [group[7] for group in groups.values()]
    return total[:8] + [z, o] + total[8:], groups, a, b


def report(pin, table):
    source = release.parents[1] / "source"
    checked(release / "Agreement.json", pin)
    agreement = json.loads((release / "Agreement.json").read_bytes())
    files = ("Accounts.csv", "Sales.csv", "Reviews.csv")
    for name in (*files, "Renewals.csv"):
        checked(release / name, agreement["files"][name])
    for receipt, signature, names in (
        ("Receipt.json", "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9", files),
        ("Choices.json", "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c", ["Picks.csv"]),
    ):
        checked(source / receipt, signature)
        hashes = json.loads((source / receipt).read_bytes())["files"]
        for name in names:
            checked(source / name, hashes[name])
    keys = list(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
    controls, old, before = (by_case(source, name, keys, True) for name in files)
    accounts, new, after = (by_case(release, name, keys) for name in files)
    renewals = by_case(release, "Renewals.csv", keys)
    picks = {r["decision"]: r for r in rows(source / "Picks.csv")}
    assert len(picks) == 1948
    key = ["window", "feed", "micro"]
    summary = [key + BASE + ["zec_delta", "other_delta"] + EXTRA]
    groups = [key + ["assets"] + BASE + EXTRA + ["old_net", "new_net"]]
    checks = [key + ["strategy"] + FIELDS]
    for k in keys:
        window, feed, _ = k
        dates = list(picks)[-{"full": 1948, "restart": 488}[window]:]
        result, by_asset, a, b = compare(old[k], new[k], before[k], after[k],
                                        {t: picks[t][feed] for t in dates}, renewals[k])
        for name, account, total in (("daily", controls[k][""], a), ("revised", accounts[k][""], b)):
            assert account["missing"] == account["unresolved"] == "0"
            assert total["top"] == account["top"]
            for field in ("sales", "cash", "no_best", "no_asset", "no_zec"):
                assert D(account[field]) == total[field], (k, name, field)
            checks.append([*k, name, *(total[f] for f in FIELDS)])
        summary.append([*k, *result])
        for name, field in (("ZEC", "zec_net"), ("other", "other_net")):
            groups.append([*k, name, *by_asset[name], a[field], b[field]])
    csv.writer(sys.stdout, lineterminator="\n").writerows(
        {"summary": summary, "groups": groups, "checks": checks}[table])


if __name__ == "__main__":
    assert len(sys.argv) == 4 and sys.argv[1] == "--release"
    report(*sys.argv[2:])
