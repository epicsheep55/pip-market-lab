"""Reconcile recorded daily sales only, preserving window, feed and fee distinctions."""
import csv
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
release = here.parent
other = release.parent / "round47"
prior = other / "residual"
assert sha256((prior / "attribute47.py").read_bytes()).hexdigest() == (
    "ffc138f24b636147971d6b67dc8e2bdf925088224c9ae66aef6c1442e4712610")
sys.path.insert(0, str(prior))
from attribute47 import HEAD, fixed, symbols

R47 = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
KEYS = list(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
FILES = ("Accounts.csv", "Sales.csv", "Reviews.csv")
ID = ["window", "feed", "micro"]
BASE = ("common common_delta substituted substituted_delta removed removed_delta "
        "added added_delta total_delta zec_delta other_delta").split()
MORE = ("same_choice switched_choice dropped_choice new_choice both_blank old_sales revised_sales "
        "old_debit revised_debit debit_delta old_best new_best no_best_delta old_top new_top "
        "top_net_delta no_asset_delta").split()
OVERLAP = ("strategy feed micro full_sales restart_sales full_purchases_in_restart repeated "
           "full_suffix_only restart_only distinct_purchases repeated_net carry_in").split()


def load(folder, pin=None):
    daily = pin is None
    if daily:
        fixed.checked(folder / "Receipt.json", "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9")
        fixed.checked(folder / "Choices.json", "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c")
        files = json.loads((folder / "Receipt.json").read_bytes())["files"]
        schedule = folder / "Picks.csv"
        schedule_pin = json.loads((folder / "Choices.json").read_bytes())["files"]["Picks.csv"]
    else:
        fixed.checked(folder / "Agreement.json", pin)
        agreement = json.loads((folder / "Agreement.json").read_bytes())
        files = agreement["files"]
        schedule, schedule_pin = folder / "breadth/Choices.csv", agreement["schedule"]
    fixed.checked(schedule, schedule_pin)
    choices = {}
    for row in fixed.rows(schedule):
        assert row["decision"] not in choices
        choices[row["decision"]] = row
    assert len(choices) == 1948
    for name in FILES:
        fixed.checked(folder / name, files[name])
    accounts, sales, reviews = (fixed.by_case(folder, name, KEYS, daily) for name in FILES)
    return accounts, sales, reviews, choices


def choices_and_cash(a, b, old, new, first, second):
    assert list(a) == list(b)
    same = sum(bool(a[t]) and a[t] == b[t] for t in a)
    switched = sum(bool(a[t]) and bool(b[t]) and a[t] != b[t] for t in a)
    dropped = sum(bool(a[t]) and not b[t] for t in a)
    added = sum(bool(b[t]) and not a[t] for t in a)
    blank = sum(not a[t] and not b[t] for t in a)
    assert same + switched + dropped + added + blank == len(a)
    debit = [sum((D(r["debit"]) for r in book.values()), D(0)) for book in (old, new)]
    return [same, switched, dropped, added, blank, len(old), len(new), *debit, debit[1]-debit[0],
            first["best"], second["best"], second["no_best"]-first["no_best"],
            first["top"], second["top"], second["top_net"]-first["top_net"],
            second["no_asset"]-first["no_asset"]]


def overlap(full, restart, start):
    """Same decision, same coin, identical order and exit terms. Exclude running cash."""
    assert all(t >= start for t in restart)
    recent = {t for t in full if t >= start}
    repeat = recent & restart.keys()
    for t in repeat:
        for field in ("symbol", "entry", "exit", "reason"):
            assert full[t][field] == restart[t][field], (t, field)
        for field in ("cap", "units", "buy", "debit", "sell", "credit", "gross", "net"):
            assert D(full[t][field]) == D(restart[t][field]), (t, field)
    carried = sum(t < start <= r["exit"] for t, r in full.items())
    assert carried <= 1
    return [len(full), len(restart), len(recent), len(repeat), len(recent - repeat),
            len(restart.keys() - repeat), len(full.keys() | restart.keys()),
            sum((D(full[t]["net"]) for t in repeat), D(0)), carried]


def tables(reference, revised, supplemental):
    accounts, old, before, a = reference
    accounts_b, new, after, b = revised
    assert list(a) == list(b)
    sample = [ID + BASE + (MORE if supplemental else [])]
    reasons = [ID + "change other_review count same_coin different_coin signed_delta".split()]
    detail = [ID + HEAD]
    checks = [ID + ["strategy"] + fixed.FIELDS]
    for k in KEYS:
        window, feed, fee = k
        times = list(a)[-{"full": 1948, "restart": 488}[window]:]
        picks = [{t: schedule[t][feed] for t in times} for schedule in (a, b)]
        result, why, left, right = fixed.compare(old[k], new[k], before[k], after[k], *picks)
        for label, acc, totals in (("PIP-388" if supplemental else "daily", accounts[k][""], left),
                                    ("revised", accounts_b[k][""], right)):
            assert acc["missing"] == acc["unresolved"] == "0"
            assert acc["top"] == totals["top"]
            for field in ("cash", "sales", "no_best", "no_asset", "no_zec"):
                assert D(acc[field]) == totals[field], (k, label, field)
            checks.append([*k, label, *(totals[f] for f in fixed.FIELDS)])
        extra = choices_and_cash(*picks, old[k], new[k], left, right) if supplemental else []
        sample.append([*k, *result, *extra])
        reasons.extend([*k, *r] for r in why)
        detail.extend([*k, *r] for r in symbols(old[k], new[k], result))
    prefix = "R47" if supplemental else ""
    return {(prefix or "Attribution")+".csv": sample, prefix+"Reasons.csv": reasons,
            prefix+"Symbols.csv": detail, prefix+"Checks.csv": checks}


def report(pin):
    fixed.checked(release / "Plan.md", "68289a073abb1065217747c723ab54a8500fc94c6bea2ccb46e45f31c2918e64")
    current = load(release, pin)
    daily = load(release.parents[1] / "source")
    previous = load(other, R47)
    out = tables(daily, current, False) | tables(previous, current, True)
    repeated = [OVERLAP]
    for name, dataset in (("daily", daily), ("PIP-388", previous), ("PIP-395", current)):
        for feed, fee in product(("kucoin", "binance"), ("0", "200")):
            full = dataset[1]["full", feed, fee]
            restart = dataset[1]["restart", feed, fee]
            repeated.append([name, feed, fee, *overlap(full, restart, "2026-08-01T00:00Z")])
    out["Repeated.csv"] = repeated
    assert not any((here / name).exists() for name in out)
    assert all(all(len(r) == len(table[0]) for r in table) for table in out.values())
    for name, table in out.items():
        with (here / name).open("x", encoding="ascii", newline="") as stream:
            csv.writer(stream, lineterminator="\n").writerows(table)
        print(name, len(table)-1, sha256((here / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    assert len(sys.argv) == 3 and sys.argv[1] == "--release"
    report(sys.argv[2])
