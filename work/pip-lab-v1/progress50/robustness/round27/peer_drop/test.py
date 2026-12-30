import csv
import json
from decimal import Decimal
from fractions import Fraction as F
from itertools import product
from pathlib import Path

from module import analyze


def synthetic(*examples):
    a, b = {}, {}
    for i, (coin, left, right) in enumerate(examples):
        for book, net in ((a, left), (b, right)):
            if net is not None:
                book[str(i)] = dict(decision=str(i), symbol=coin, entry=str(i),
                                    debit="1", credit=str(1 + Decimal(net)), net=net)
    key = ("full", "kucoin", "daily", "0")
    return analyze({key: (a, b)})["|".join(key)]


def sample_checks():
    r = synthetic(("SOL", ".40", ".10"), ("BTC", ".10", ".40"), ("ZEC", ".99", None))
    assert (r["common"], F(r["floor"]), r["top"], r["best_decision"]) == (2, F(".20"), "BTC", "0")
    assert F(r["no_asset"]) == F(r["no_best"]) == F(".10")
    assert F(r["kucoin_no_asset"]) == F(".40") and F(r["binance_no_best"]) == F(".40")
    r = synthetic(("SOL", ".32", ".30"), ("SOL", "-.27", "-.25"), ("BTC", ".22", ".20"))
    assert r["top"] == "BTC" and F(r["no_asset"]) == F(".03") and F(r["no_best"]) == F("-.07")
    r = synthetic(("ETH", "-.05", "-.10"), ("BTC", "0", ".1"))
    assert r["top"] == r["best_decision"] == "" and r["floor"] == r["no_asset"] == r["no_best"]
    r = synthetic(("BTC", ".03", None), ("BNB", None, "-.02"))
    assert r["common"] == 0 and F(r["floor"]) == 0
    print("4 synthetic scenarios passed")


def audit():
    feeds = ("kucoin", "binance")
    cases = {k: ({}, {}) for k in product(("full", "restart"), feeds, ("daily", "continuation"), ("0", "200"))}
    path = Path(__file__).resolve().parents[3] / "source" / "Sales.csv"
    with path.open(encoding="utf-8", newline="") as stream:
        for r in csv.DictReader(stream):
            key = tuple(r[k] for k in ("window", "signal", "mode", "micro"))
            book = cases[key][feeds.index(r["execution"])]
            assert r["decision"] not in book
            book[r["decision"]] = r
    results = json.loads(json.dumps(analyze(cases)))
    assert len(results) == 16
    for key, (a, b) in cases.items():
        label = "|".join(key)
        out = results[label]
        # Rebuild the common pairs as exact fractions and explicitly sum the retained rows.
        matched = {d: min(F(r["net"]), F(b[d]["net"])) for d, r in a.items() if d in b}
        symbols = {a[d]["symbol"] for d in matched}
        omitted = {c: sum(v for d, v in matched.items() if a[d]["symbol"] != c) for c in symbols}
        lowest, coin = min([(sum(matched.values()), "")] + [(v, c) for c, v in omitted.items()])
        best = min((d for d, v in matched.items() if v > 0), key=lambda d: (-matched[d], d), default="")
        assert out["common"] == len(matched) and F(out["floor"]) == sum(matched.values())
        assert out["top"] == coin and F(out["no_asset"]) == lowest
        assert out["best_decision"] == best and F(out["no_best"]) == sum(v for d, v in matched.items() if d != best)
        for feed, book in zip(feeds, (a, b)):
            assert F(out[feed + "_no_asset"]) == sum(F(book[d]["net"]) for d in matched if book[d]["symbol"] != coin)
            assert F(out[feed + "_no_best"]) == sum(F(book[d]["net"]) for d in matched if d != best)
        print(label, *(out[x] for x in ("common", "floor", "top", "no_asset", "no_best",
                                       "kucoin_no_asset", "binance_no_asset")))


if __name__ == "__main__":
    sample_checks()
    audit()
