"""Post-release accounting of recorded transactions and evidence at each decision."""
import csv
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parent / "round29/residual"
assert sha256((prior / "attribute.py").read_bytes()).hexdigest() == (
    "61bbc8f14520e2a941aba2406b6c18d30adc0883699c162467a1a902b2e1969e")
sys.path.insert(0, str(prior))
from attribute import D, by_case, checked, compare, rows


def shadows(original, choices, ledger):
    """Validate the supplied schedule without regenerating any observation."""
    schedule, counts = {}, {}
    for r in choices:
        w, t = r["window"], r["decision"]
        for feed in ("kucoin", "binance"):
            k = (w, feed, t)
            assert k not in schedule
            assert not r[feed] or r[feed] == original[t][feed]
            schedule[k] = r[feed]
    for r in ledger:
        w, feed, t, s = (r[f] for f in ("window", "feed", "decision", "symbol"))
        k = w, feed, t
        assert k not in counts and s and original[t][feed] == s
        count = int(r["count"])
        keep = int(r["keep"])
        assert count >= 0 and keep in (0, 1)
        assert keep == int(count > 0 and D(r["base"]) > 0 and D(r["extra"]) > 0)
        assert schedule[k] == (s if keep else "")
        counts[k] = (s, count)
    assert set(counts) == {k for k in schedule if original[k[2]][k[1]]}
    return schedule, counts


def evidence(k, sales, schedule, counts):
    w, feed, fee = k
    all_pairs, one, zec, zec_one = len(sales), 0, 0, 0
    for t, sale in sales.items():
        index = w, feed, t
        coin, n = counts[index]
        assert n >= 1 and coin == schedule[index] == sale["symbol"]
        one += n == 1
        zec += coin == "ZEC"
        zec_one += coin == "ZEC" and n == 1
    return [*k, all_pairs, one, zec, zec_one, all_pairs-zec, one-zec_one]


def report(pin, shadow_dir, choices_pin, ledger_pin, table):
    source = release.parents[1] / "source"
    checked(release / "Agreement.json", pin)
    agreement = json.loads((release / "Agreement.json").read_bytes())
    files = ("Accounts.csv", "Sales.csv", "Reviews.csv")
    for name in files:
        checked(release / name, agreement["files"][name])
    shadow = (release / shadow_dir).resolve()
    assert shadow.is_relative_to(release)
    checked(shadow / "Choices.csv", choices_pin)
    checked(shadow / "Ledger.csv", ledger_pin)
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
    original = {r["decision"]: r for r in rows(source / "Picks.csv")}
    schedule, counts = shadows(original, rows(shadow / "Choices.csv"), rows(shadow / "Ledger.csv"))
    assert len(original) == 1948 and len(schedule) == (1948 + 488) * 2
    base = ["window", "feed", "micro"]
    fields = ["zec_count", "zec_net", "other_count", "other_net", "cash_without_zec", "cash"]
    summary = [base + [prefix + f for prefix in ("old_", "new_") for f in fields]
               + ["zec_delta", "other_delta", "cash_delta"]]
    groups = [base + ["assets", "filtered", "filtered_delta", "displaced", "displaced_delta",
                      "added", "added_delta", "retained", "retained_delta"]]
    support = [base + ["funded", "one_pair", "zec_funded", "zec_one_pair", "other_funded", "other_one_pair"]]
    for k in keys:
        w, feed, fee = k
        assert len(old_reviews[k]) == {"full": 1948, "restart": 488}[w]
        before = {t: original[t][feed] for t in old_reviews[k]}
        after = {t: schedule[w, feed, t] for t in old_reviews[k]}
        result, groups_by_asset = compare(a[k], b[k], old_reviews[k], new_reviews[k], before, after)
        for t in a[k].keys() & b[k].keys():
            for field in "symbol entry exit reason units buy sell debit credit net gross cap".split():
                assert a[k][t][field] == b[k][t][field], (k, t, field)
        for idx, ac in ((0, old_accounts[k][""]), (6, new_accounts[k][""])):
            assert ac["missing"] == ac["unresolved"] == "0"
            assert int(ac["sales"]) == result[idx] + result[idx+2]
            assert D(ac["cash"]) == result[idx+5]
            if "no_zec" in ac:
                assert D(ac["no_zec"]) == result[idx+4]
        summary.append([*k, *result])
        for assets, bucket in groups_by_asset.items():
            groups.append([*k, assets, *(x for g in bucket.values() for x in (len(g), sum(g, D(0))))])
        support.append(evidence(k, b[k], schedule, counts))
    csv.writer(sys.stdout, lineterminator="\n").writerows(
        {"summary": summary, "groups": groups, "support": support}[table])


if __name__ == "__main__":
    assert len(sys.argv) == 7 and sys.argv[1] == "--release"
    report(*sys.argv[2:])
