"""Attribute changes in recorded settlements. Does not calculate signals or replay orders."""
import csv
from decimal import Decimal as D
from hashlib import file_digest
from itertools import product
import json
from pathlib import Path
import sys


def money(sale):
    value = D(sale["net"])
    assert D(sale["credit"]) - D(sale["debit"]) == value
    return value


def tally(book):
    zec = [money(r) for r in book.values() if r["symbol"] == "ZEC"]
    other = [money(r) for r in book.values() if r["symbol"] != "ZEC"]
    z, o = sum(zec, D(0)), sum(other, D(0))
    return [len(zec), z, len(other), o, D(8) + o, D(8) + o + z]


def held_only_in(book, other, t):
    held = [d for d, s in book.items() if s["entry"] <= t <= s["exit"]]
    assert len(held) == 1 and held[0] < t and held[0] not in other


def compare(a, b, old_reviews, new_reviews, old_picks, new_picks):
    """Return before/after totals and signed net contributions by asset and mechanism."""
    assert list(old_reviews) == list(new_reviews)
    for t in old_reviews:
        assert not new_picks[t] or old_picks[t] == new_picks[t]
        for book, reviews, choices in ((a, old_reviews, old_picks), (b, new_reviews, new_picks)):
            status = reviews[t]["status"]
            assert reviews[t]["symbol"] == choices[t]
            assert (status == "blank") == (not choices[t])
            assert (status == "bought") == (t in book)
            if t in book:
                assert book[t]["symbol"] == choices[t]
    assert a.keys() <= old_reviews.keys() and b.keys() <= new_reviews.keys()
    group = {coin: {why: [] for why in ("filtered", "displaced", "added", "retained")}
             for coin in ("ZEC", "other")}
    for t in sorted(a.keys() | b.keys()):
        symbol = old_picks[t]
        by = group["ZEC" if symbol == "ZEC" else "other"]
        if t in a and t in b:
            by["retained"].append(money(b[t]) - money(a[t]))
        elif t in a and not new_picks[t]:
            by["filtered"].append(-money(a[t]))
        elif t in a:
            assert new_reviews[t]["status"] == "busy"
            held_only_in(b, a, t)
            by["displaced"].append(-money(a[t]))
        else:
            assert old_reviews[t]["status"] == "busy"
            held_only_in(a, b, t)
            by["added"].append(money(b[t]))
    first, second = tally(a), tally(b)
    delta = [second[i] - first[i] for i in (1, 3, 5)]
    for i, bucket in enumerate(group.values()):
        assert sum(sum(values, D(0)) for values in bucket.values()) == delta[i]
        assert first[2*i] == sum(len(bucket[why]) for why in ("filtered", "displaced", "retained"))
        assert second[2*i] == len(bucket["added"]) + len(bucket["retained"])
    assert delta[0] + delta[1] == delta[2]
    return first + second + delta, group


def checked(path, digest):
    with path.open("rb") as stream:
        assert file_digest(stream, "sha256").hexdigest() == digest, path


def rows(path):
    with path.open(encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def by_case(folder, name, keys, original=False):
    data = {k: {} for k in keys}
    for r in rows(folder / name):
        if original and (r["mode"] != "daily" or r["signal"] != r["execution"]):
            continue
        key = r["window"], r["signal" if original else "feed"], r["micro"]
        t = r.get("decision", "")
        assert t not in data[key]
        data[key][t] = r
    return data


def report(pin, schedule_pin, details):
    release = Path(__file__).resolve().parents[1]
    source = release.parents[1] / "source"
    checked(release / "Agreement.json", pin)
    agreement = json.loads((release / "Agreement.json").read_bytes())
    files = ("Accounts.csv", "Sales.csv", "Reviews.csv")
    for name in files:
        checked(release / name, agreement["files"][name])
    checked(release / "breadth/Choices.csv", schedule_pin)
    for receipt, signature, names in (
        ("Receipt.json", "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9", files),
        ("Choices.json", "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c", ["Picks.csv"]),
    ):
        checked(source / receipt, signature)
        hashes = json.loads((source / receipt).read_bytes())["files"]
        for name in names:
            checked(source / name, hashes[name])
    keys = list(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
    old_accounts, a, old_reviews = (by_case(source, name, keys, True) for name in files)
    new_accounts, b, new_reviews = (by_case(release, name, keys) for name in files)
    picks = []
    for path in (source / "Picks.csv", release / "breadth/Choices.csv"):
        decisions = {}
        for r in rows(path):
            assert r["decision"] not in decisions
            decisions[r["decision"]] = r
        picks.append(decisions)
    assert list(picks[0]) == list(picks[1])
    base = ["window", "feed", "micro"]
    fields = ["zec_count", "zec_net", "other_count", "other_net", "cash_without_zec", "cash"]
    summary = [base + [prefix + f for prefix in ("old_", "new_") for f in fields]
               + ["zec_delta", "other_delta", "cash_delta"]]
    groups = [base + ["assets", "filtered", "filtered_delta", "displaced", "displaced_delta",
                      "added", "added_delta", "retained", "retained_delta"]]
    for k in keys:
        choices = [{t: row[k[1]] for t, row in book.items()} for book in picks]
        result, groups_by_asset = compare(a[k], b[k], old_reviews[k], new_reviews[k], *choices)
        assert len(old_reviews[k]) == {"full": 1948, "restart": 488}[k[0]]
        for idx, ac in ((0, old_accounts[k][""]), (6, new_accounts[k][""])):
            assert ac["missing"] == ac["unresolved"] == "0"
            assert int(ac["sales"]) == result[idx] + result[idx+2]
            assert D(ac["cash"]) == result[idx+5]
            if "no_zec" in ac:
                assert D(ac["no_zec"]) == result[idx+4]
        summary.append([*k, *result])
        for assets, bucket in groups_by_asset.items():
            groups.append([*k, assets, *(x for g in bucket.values() for x in (len(g), sum(g, D(0))))])
    csv.writer(sys.stdout, lineterminator="\n").writerows(groups if details else summary)


if __name__ == "__main__":
    assert len(sys.argv) in (4, 5) and sys.argv[1] == "--release"
    assert sys.argv[4:] in ([], ["--groups"])
    report(sys.argv[2], sys.argv[3], bool(sys.argv[4:]))
