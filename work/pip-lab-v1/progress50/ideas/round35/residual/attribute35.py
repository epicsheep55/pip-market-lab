"""Difference of two released daily ledgers only. No signal search, quotes or replay."""
from datetime import datetime, timedelta
from hashlib import sha256
from pathlib import Path
from itertools import product
import csv
import json
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parent / "round29/residual"
assert sha256((prior / "attribute.py").read_bytes()).hexdigest() == (
    "61bbc8f14520e2a941aba2406b6c18d30adc0883699c162467a1a902b2e1969e")
sys.path.insert(0, str(prior))
from attribute import D, by_case, checked, money, rows, tally

FIELDS = "common changed changed_delta removed removed_delta added added_delta total_delta".split()
H = timedelta(hours=1)


def changed_exit(old, new):
    for f in ("entry", "symbol"):
        assert old[f] == new[f], f
    for f in ("units", "buy", "debit", "cap"):
        assert D(old[f]) == D(new[f]), f
    if new["reason"] == "early":
        assert new["exit"] <= old["exit"]
        return True
    for f in ("exit", "reason"):
        assert old[f] == new[f], f
    for f in ("sell", "credit", "net", "gross"):
        assert D(old[f]) == D(new[f]), f
    return False


def check_book(book, reviews, picks, revised):
    assert {t for t, r in reviews.items() if r["status"] == "bought"} == book.keys()
    assert all(r["symbol"] == picks[t] for t, r in reviews.items())
    prior_exit = None
    for t in sorted(book):
        r = book[t]
        d, entry, end = map(datetime.fromisoformat, (t, r["entry"], r["exit"]))
        assert prior_exit is None or d > prior_exit
        assert r["symbol"] == picks[t] and picks[t] and entry == d + H
        assert entry <= end <= d + 25*H and D(r["cap"]) == D("0.62")
        if r["reason"] == "early":
            assert revised and end == d + 8*H
        elif r["reason"] == "time":
            assert end == d + 25*H
        else:
            assert r["reason"] == "stop" and end < d + 25*H
        prior_exit = end


def blocker(t, book, reviews):
    assert reviews[t]["status"] == "busy", t
    occupied = [d for d, r in book.items() if r["entry"] <= t <= r["exit"]]
    assert len(occupied) == 1, t
    return occupied[0]


def compare(old, new, before, after, picks):
    assert list(before) == list(after)
    check_book(old, before, picks, False)
    check_book(new, after, picks, True)
    shared = old.keys() & new.keys()
    changed = {t for t in shared if changed_exit(old[t], new[t])}
    groups = {}
    for name in ("ZEC", "other"):
        times = {t for t in old.keys() | new.keys() if (picks[t] == "ZEC") == (name == "ZEC")}
        common = shared & times
        altered = changed & times
        removed = (old.keys() - new.keys()) & times
        added = (new.keys() - old.keys()) & times
        for t in removed:
            assert blocker(t, new, after) in new.keys() - old.keys()
        direct = 0
        for t in added:
            previous = blocker(t, old, before)
            if previous in shared:
                assert previous in changed and new[previous]["exit"] < t
                direct += 1
        effect = sum((money(new[t]) - money(old[t]) for t in altered), D(0))
        lost = -sum((money(old[t]) for t in removed), D(0))
        gained = sum((money(new[t]) for t in added), D(0))
        groups[name] = [len(common), len(altered), effect, len(removed), lost,
                        len(added), gained, effect + lost + gained, direct, len(added)-direct]
    summary = [a + b for a, b in zip(*groups.values())][:len(FIELDS)]
    summary.extend(v[7] for v in groups.values())
    a, b = tally(old), tally(new)
    assert summary[0] + summary[3] == len(old) and summary[0] + summary[5] == len(new)
    assert summary[7:] == [b[5] - a[5], b[1] - a[1], b[3] - a[3]]
    return summary, groups, a, b


def report(pin, detailed):
    source = release.parents[1] / "source"
    checked(release / "Agreement.json", pin)
    agreement = json.loads((release / "Agreement.json").read_bytes())
    files = ("Accounts.csv", "Sales.csv", "Reviews.csv")
    for name in files:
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
    picks = {r["decision"]: r for r in rows(source / "Picks.csv")}
    assert len(picks) == 1948
    key = ["window", "feed", "micro"]
    summary = [key + FIELDS + ["zec_delta", "other_delta"]]
    details = [key + ["assets"] + FIELDS + ["added_after_early", "added_after_removal",
                                            "old_net", "new_net"]]
    for k in keys:
        window, feed, _ = k
        expected = list(picks)[-{"full": 1948, "restart": 488}[window]:]
        assert list(before[k]) == expected
        result, by_asset, a, b = compare(old[k], new[k], before[k], after[k],
                                         {t: picks[t][feed] for t in expected})
        for account, total in ((controls[k][""], a), (accounts[k][""], b)):
            assert account["missing"] == account["unresolved"] == "0"
            assert int(account["sales"]) == total[0] + total[2]
            assert D(account["cash"]) == total[5]
            if "no_zec" in account:
                assert D(account["no_zec"]) == total[4]
        summary.append([*k, *result])
        for name, idx in (("ZEC", 1), ("other", 3)):
            details.append([*k, name, *by_asset[name], a[idx], b[idx]])
    csv.writer(sys.stdout, lineterminator="\n").writerows(details if detailed else summary)


if __name__ == "__main__":
    assert len(sys.argv) in (3, 4) and sys.argv[1] == "--release" and sys.argv[3:] in ([], ["--groups"])
    report(sys.argv[2], bool(sys.argv[3:]))
