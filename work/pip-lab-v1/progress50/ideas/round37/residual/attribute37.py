"""Reconcile recorded daily trades at matching decision times. No hypothetical fills."""
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
from pathlib import Path
import csv
import json
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parent / "round29/residual"
assert sha256((prior / "attribute.py").read_bytes()).hexdigest() == (
    "61bbc8f14520e2a941aba2406b6c18d30adc0883699c162467a1a902b2e1969e")
sys.path.insert(0, str(prior))
from attribute import by_case, checked, rows

WHY = ("busy", "close", "open", "blank")
FIELDS = "sales cash best no_best top top_net no_asset zec_count zec_net other_net no_zec".split()


def totals(sales):
    by_coin = Counter()
    best = D(0)
    cash = D(8)
    zec = 0
    for t in sorted(sales):
        r = sales[t]
        gain = D(r["settled"]) - cash
        assert gain == D(r["credit"]) - D(r["debit"]) == D(r["net"])
        cash += gain
        by_coin[r["symbol"]] += gain
        best = max(best, gain)
        zec += r["symbol"] == "ZEC"
    top = min((coin for coin in by_coin if by_coin[coin] > 0),
              key=lambda c: (-by_coin[c], c), default="")
    top_net = by_coin.get(top, D(0))
    z = by_coin.get("ZEC", D(0))
    other = sum((g for s, g in by_coin.items() if s != "ZEC"), D(0))
    assert D(8) + z + other == cash
    return dict(sales=len(sales), cash=cash, best=best, no_best=cash-best, top=top,
                top_net=top_net, no_asset=cash-top_net, zec_count=zec, zec_net=z,
                other_net=other, no_zec=cash-z)


def audit(sales, reviews, picks):
    assert list(reviews) == list(picks) and list(reviews) == sorted(reviews)
    assert set(sales) == {t for t, rec in reviews.items() if rec["status"] == "bought"}
    occupied_until = ""
    for t, review in reviews.items():
        status = review["status"]
        assert review["symbol"] == picks[t] and (status == "blank") == (not picks[t])
        if not picks[t]:
            continue
        assert (status == "busy") == (t <= occupied_until), t
        if t in sales:
            r = sales[t]
            assert r["symbol"] == picks[t] and D(r["cap"]) == D(".62")
            d, e, x = map(datetime.fromisoformat, (t, r["entry"], r["exit"]))
            assert e == d + timedelta(hours=1) and e <= x <= d + timedelta(hours=25)
            occupied_until = r["exit"]
    return totals(sales)


def compare(old, new, before, after, original, revised):
    assert list(before) == list(after)
    a, b = audit(old, before, original), audit(new, after, revised)
    effects = {name: [] for name in ("common", "substituted", "removed", "added")}
    causes = {(change, why): [] for change in ("removed", "added") for why in WHY}
    for t in sorted(old.keys() | new.keys()):
        same = original[t] == revised[t]
        if t in old and t in new:
            change = "common" if same else "substituted"
            if same:
                for field in ("symbol", "entry", "exit", "reason"):
                    assert old[t][field] == new[t][field], (t, field)
                for field in ("units", "buy", "sell", "debit", "credit", "net", "gross", "cap"):
                    assert D(old[t][field]) == D(new[t][field]), (t, field)
            effect = D(new[t]["net"]) - D(old[t]["net"])
        else:
            if t in old:
                change, why, effect = "removed", after[t]["status"], -D(old[t]["net"])
            else:
                change, why, effect = "added", before[t]["status"], D(new[t]["net"])
            assert why in WHY and (not same or why == "busy"), (t, change, why)
            causes[change, why].append((effect, same))
        effects[change].append(effect)
    signed = {why: sum(vals, D(0)) for why, vals in effects.items()}
    delta = b["cash"] - a["cash"]
    assert sum(signed.values(), D(0)) == delta
    assert len(effects["common"]) + len(effects["substituted"]) + len(effects["removed"]) == len(old)
    assert len(effects["common"]) + len(effects["substituted"]) + len(effects["added"]) == len(new)
    z, other = b["zec_net"] - a["zec_net"], b["other_net"] - a["other_net"]
    assert z + other == delta
    summary = [x for name, vals in effects.items() for x in (len(vals), signed[name])]
    summary.extend((delta, z, other))
    detail = []
    for (change, why), vals in causes.items():
        same = sum(match for effect, match in vals)
        different = len(vals) - same if why != "blank" else 0
        detail.append([change, why, len(vals), same, different, sum((v for v, _ in vals), D(0))])
    return summary, detail, a, b


def report(pin, schedule_pin, table):
    source = release.parents[1] / "source"
    checked(release / "Agreement.json", pin)
    checked(release / "breadth/Choices.csv", schedule_pin)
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
    schedules = []
    for path in (source / "Picks.csv", release / "breadth/Choices.csv"):
        book = {}
        for rec in rows(path):
            assert rec["decision"] not in book
            book[rec["decision"]] = rec
        schedules.append(book)
    assert len(schedules[0]) == 1948 and list(schedules[0]) == list(schedules[1])
    base = ["window", "feed", "micro"]
    summary = [base + "common common_delta substituted substituted_delta removed removed_delta added added_delta total_delta zec_delta other_delta".split()]
    reasons = [base + "change other_review count same_coin different_coin signed_delta".split()]
    checks = [base + ["strategy"] + FIELDS]
    for k in keys:
        window, feed, _ = k
        dates = list(schedules[0])[-{"full": 1948, "restart": 488}[window]:]
        choices = [{t: book[t][feed] for t in dates} for book in schedules]
        result, detail, a, b = compare(old[k], new[k], before[k], after[k], *choices)
        for name, account, total in (("daily", controls[k][""], a), ("revised", accounts[k][""], b)):
            assert account["missing"] == account["unresolved"] == "0"
            assert total["top"] == account["top"]
            for field in ("sales", "cash", "no_best", "no_asset", "no_zec"):
                assert D(account[field]) == total[field], (k, name, field)
            checks.append([*k, name, *(total[f] for f in FIELDS)])
        summary.append([*k, *result])
        reasons.extend([*k, *r] for r in detail)
    csv.writer(sys.stdout, lineterminator="\n").writerows(
        {"summary": summary, "reasons": reasons, "checks": checks}[table])


if __name__ == "__main__":
    assert len(sys.argv) == 5 and sys.argv[1] == "--release"
    report(*sys.argv[2:])
