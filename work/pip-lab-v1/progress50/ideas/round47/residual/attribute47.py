"""Run the R41 ledger comparison and reconcile each signed trade change by asset."""
from decimal import Decimal as D
import csv
from hashlib import sha256
from pathlib import Path
import sys

release = Path(__file__).resolve().parents[1]
prior = release.parent / "round37/residual"
assert sha256((prior / "attribute37.py").read_bytes()).hexdigest() == (
    "7f92a80940289d3fd34d25c9ff75480dbea3b848c6a9d957b2f5ed194fd2e9a2")
sys.path.insert(0, str(prior))
import attribute37 as fixed

fixed.release = release
COINS = "BNB BTC ETH SOL TAO XRP ZEC".split()
HEAD = ("symbol daily_sales revised_sales exact switched_out switched_in removed added "
        "switched_out_delta switched_in_delta removed_delta added_delta daily_net revised_net delta").split()


def net(book, dates):
    return sum((D(book[t]["credit"]) - D(book[t]["debit"]) for t in dates), D(0))


def symbols(old, new, summary):
    results = []
    for s in COINS:
        a = {t for t, sale in old.items() if sale["symbol"] == s}
        b = {t for t, sale in new.items() if sale["symbol"] == s}
        same = a & b
        out, inward = (a - b) & new.keys(), (b - a) & old.keys()
        removed, added = a - new.keys(), b - old.keys()
        assert len(same) + len(out) + len(removed) == len(a)
        assert len(same) + len(inward) + len(added) == len(b)
        assert net(old, same) == net(new, same)
        signed = [-net(old, out), net(new, inward), -net(old, removed), net(new, added)]
        original, revised = net(old, a), net(new, b)
        assert sum(signed) == revised - original
        results.append([s, len(a), len(b), len(same), len(out), len(inward),
                        len(removed), len(added), *signed, original, revised, sum(signed)])
    cols = dict(zip(HEAD[1:], map(sum, list(zip(*results))[1:]), strict=True))
    assert cols["daily_sales"] == len(old) and cols["revised_sales"] == len(new)
    assert cols["exact"] == summary[0] and summary[1] == 0
    assert cols["switched_in"] == cols["switched_out"] == summary[2]
    assert cols["switched_out_delta"] + cols["switched_in_delta"] == summary[3]
    assert [cols[c] for c in ("removed", "removed_delta", "added", "added_delta", "delta")] == summary[4:9]
    assert results[-1][-1] == summary[9] and sum(row[-1] for row in results[:-1]) == summary[10]
    return results


def report(pin, choices, table):
    if table != "symbols":
        return fixed.report(pin, choices, table)
    fixed.checked(release / "Agreement.json", pin)
    fixed.checked(release / "breadth/Choices.csv", choices)
    import json
    from itertools import product
    source = release.parents[1] / "source"
    candidate = json.loads((release / "Agreement.json").read_bytes())["files"]
    fixed.checked(source / "Receipt.json", "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9")
    fixed.checked(source / "Choices.json", "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c")
    original = json.loads((source / "Receipt.json").read_bytes())["files"]
    fixed.checked(source / "Picks.csv", json.loads((source / "Choices.json").read_bytes())["files"]["Picks.csv"])
    keys = list(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
    files = ("Sales.csv", "Reviews.csv")
    for name in files:
        fixed.checked(release / name, candidate[name])
        fixed.checked(source / name, original[name])
    old, before = (fixed.by_case(source, f, keys, True) for f in files)
    new, after = (fixed.by_case(release, f, keys) for f in files)
    picks = [{r["decision"]: r for r in fixed.rows(path)}
             for path in (source / "Picks.csv", release / "breadth/Choices.csv")]
    assert len(picks[0]) == 1948 and list(picks[0]) == list(picks[1])
    result = [["window", "feed", "micro", *HEAD]]
    for k in keys:
        window, feed, _ = k
        times = list(picks[0])[-{"full": 1948, "restart": 488}[window]:]
        schedules = [{t: pick[t][feed] for t in times} for pick in picks]
        summary = fixed.compare(old[k], new[k], before[k], after[k], *schedules)[0]
        result.extend([*k, *row] for row in symbols(old[k], new[k], summary))
    csv.writer(sys.stdout, lineterminator="\n").writerows(result)


if __name__ == "__main__":
    assert len(sys.argv) == 5 and sys.argv[1] == "--release"
    report(*sys.argv[2:])
