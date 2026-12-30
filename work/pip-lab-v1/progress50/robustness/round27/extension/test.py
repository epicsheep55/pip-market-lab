import csv
import json
from collections import Counter
from pathlib import Path

from module import HOUR, SOURCES, STARTS, analyze, compare, identity, review_side, stamp


def synthetic():
    start = STARTS["full"]
    calendar = [(start + i * HOUR, stamp(start + i * HOUR)) for i in (0, 6, 12, 36, 72)]
    sides, blockers = [], []
    states = (("bought", "busy", "busy", "open", "bought"),
              ("close", "bought", "busy", "bought", "bought"))
    for source, statuses in zip(SOURCES, states):
        account = dict(window="full", signal="kucoin", mode="daily", micro="0", execution=source,
                       sales=str(statuses.count("bought")), cash="8", missing="0", unresolved="0",
                       refused_close=str(statuses.count("close")), refused_open=str(statuses.count("open")))
        reviews, sales = {}, {}
        for (time, d), state in zip(calendar, statuses):
            reviews[d] = dict(decision=d, status=state, symbol="SOL")
            if state == "bought":
                sales[d] = dict(account, decision=d, symbol="SOL", entry=stamp(time + HOUR),
                                exit=stamp(time + 25 * HOUR), debit=".5", credit=".5", net="0", settled="8")
        sides.append(reviews)
        blockers.append(review_side(identity(account), account, sales, reviews, calendar))
    report = compare(sides, blockers, calendar)
    assert report["paired"] == 1
    assert report["kucoin_only"] == dict(busy=0, close=1, open=0)
    assert report["binance_only"] == dict(busy=1, close=0, open=1)
    assert report["examples"]["binance_only_busy"]["occupied_until"] == stamp(start + 25 * HOUR)
    first, second = calendar[0][1], calendar[1][1]
    for a, s, r in (
        (dict(account, unresolved="1"), sales, reviews),
        (dict(account, missing="1"), sales, reviews),
        (dict(account, refused_close="0"), sales, reviews),
        (account, sales, {k: v for k, v in reviews.items() if k != first}),
        (account, sales, dict(reviews, **{first: dict(reviews[first], status="busy")})),
        (account, sales, dict(reviews, **{first: dict(reviews[first], status="missing")})),
        (account, sales, dict(reviews, **{second: dict(reviews[second], status="close")})),
        (account, dict(sales, **{second: dict(sales[second], symbol="BTC")}), reviews),
        (account, dict(sales, **{second: dict(sales[second], settled="9")}), reviews),
        (account, {}, reviews),
    ):
        try:
            review_side(identity(account), a, s, r, calendar)
        except ValueError:
            continue
        raise AssertionError("invalid record accepted")
    sides[0][first]["symbol"] = "ETH"
    try:
        compare(sides, blockers, calendar)
    except ValueError:
        return
    raise AssertionError("different symbols accepted")


def read(name):
    with (Path(__file__).resolve().parents[3] / "source" / (name + ".csv")).open(
            encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def ledger():
    accounts = list(read("Accounts"))
    cases = {identity(a)[:-1]: ({}, {}) for a in accounts}
    for row in read("Sales"):
        side = cases[identity(row)[:-1]][SOURCES.index(row["execution"])]
        assert row["decision"] not in side
        side[row["decision"]] = row
    result = analyze(cases, accounts, list(read("Reviews")))
    json.dumps(result, allow_nan=False)
    totals = Counter()
    first = {}
    unique = Counter()
    for case, pair in cases.items():
        key = "|".join(case)
        item = result[key]
        totals["reviews"] += item["matched_reviews"]
        totals["paired"] += item["paired"]
        assert item["paired"] == len(pair[0].keys() & pair[1].keys())
        for when in pair[0].keys() ^ pair[1].keys():
            idx = int(when in pair[1])
            unique[(when, pair[idx][when]["symbol"], SOURCES[idx])] += 1
        for source, side in zip(SOURCES, pair):
            reasons = item[source + "_only"]
            assert len(side) == item["paired"] + sum(reasons.values())
            totals.update({source + "_" + k: v for k, v in reasons.items()})
        for label, example in item["examples"].items():
            first.setdefault(label, (key, example))
        print(key, item["paired"], item["kucoin_only"], item["binance_only"])
    print(dict(totals), first, sorted(unique.items()))


if __name__ == "__main__":
    synthetic()
    ledger()
