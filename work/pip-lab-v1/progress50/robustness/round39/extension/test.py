import json
import runpy
from copy import deepcopy
from pathlib import Path


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
clock = m["CLOCK"][-12:]
stamp = m["stamp"]
when = list(map(stamp, clock))


def fixture():
    account = dict(sales="1", refused_close="2", refused_open="1", cash="7.95",
                   missing="0", unresolved="0")
    states = ("bought", "busy", "close", "open", "blank", "blank", "blank", "close",
              "late", "blank", "blank", "blank")
    reviews = {t: dict(status=s, symbol="" if s == "blank" else "SOL") for t, s in zip(when, states)}
    trade = dict(symbol="SOL", status="ok", decision=when[0], entry=stamp(clock[0] + m["HOUR"]),
                 exit=when[1], reason="stop", units=".005", buy="99", sell="91", debit=".50",
                 credit=".45", net="-.05", gross="-.04", settled="7.95", cap=".62")
    empty = dict.fromkeys(m["TERMS"], "")
    offers = {t: dict(empty, symbol="SOL", status="open" if i == 3 else "close")
              for i, t in enumerate(when) if i in (1, 2, 3, 7)}
    offers[when[0]] = trade.copy()
    return account, reviews, offers, {when[0]: trade}


def synthetic():
    inputs = fixture()
    report, evidence = m["ledger"](*inputs, clock)
    assert report["reason_counts"] == dict(bought=1, busy=1, blank=6, close=2, open=1, late=1)
    assert report["min_cash"] == "7.95" and report["min_cap"] == "0.62"
    assert report["min_after_debit"] == "7.50" and report["last_possible"] == when[7]
    flags = m["flags"](dict(symbol="ETH"), evidence[when[1]])
    assert flags["nomination"] and flags["occupied"] and not flags["close"]
    assert m["flags"](dict(symbol="SOL"), evidence[when[3]])["open"]
    invalid = []
    for group, i, k, v in ((1, 1, "status", "close"), (1, 2, "status", "open"),
                          (1, 3, "status", "close"), (1, 8, "status", "close"),
                          (2, 0, "credit", ""), (2, 0, "debit", ".63"),
                          (2, 2, "status", "missing"), (3, 0, "settled", "8.00"),
                          (3, 0, "cap", ".50")):
        broken = deepcopy(inputs)
        broken[group][when[i]][k] = v
        invalid.append(broken)
    for group, i in ((1, 5), (2, 1), (3, 0)):
        broken = deepcopy(inputs)
        del broken[group][when[i]]
        invalid.append(broken)
    for field in ("missing", "unresolved"):
        broken = deepcopy(inputs)
        broken[0][field] = "1"
        invalid.append(broken)
    for broken in invalid:
        try:
            m["ledger"](*broken, clock)
        except ValueError:
            continue
        raise AssertionError("invalid ledger accepted")
    print(len(invalid), "malformed synthetic inputs rejected")


def archived():
    # Identify overlaps directly from archived endpoints, outside the sequential ledger.
    reviews = m["index"](m["read"]("source/Reviews.csv"))
    sales = m["index"](m["read"]("source/Sales.csv"))
    rows = []
    for (feed, micro), group in sales.items():
        other = ("binance" if feed == "kucoin" else "kucoin", micro)
        for t, sale in group.items():
            active = [s for s in sales[other].values() if s["decision"] < t <= s["exit"]]
            assert len(active) <= 1
            holding = active[0] if active else {}
            review = reviews[other][t]
            shared = any((s["entry"], s["symbol"]) == (sale["entry"], sale["symbol"])
                         for s in sales[other].values())
            rows.append(dict(sale, pair="shared" if shared else "unshared",
                             other_pick=review["symbol"], other_status=review["status"],
                             active_decision=holding.get("decision", ""),
                             active_symbol=holding.get("symbol", ""), active_exit=holding.get("exit", "")))
    report = m["analyze"](rows)
    json.dumps(report, allow_nan=False)
    for case, r in report.items():
        flags = r["unshared_flags"].values()
        k = case.startswith("kucoin|")
        assert sum(f["occupied"] and f["nomination"] for f in flags) == int(k)
        assert sum(f["nomination"] for f in flags) == (4 if k else 5)
        assert r["reason_counts"]["close"] == (102 if k else 103)
        assert r["min_cap"] == "0.62"
        print(case, r["min_cash"], r["min_after_debit"], r["reason_counts"])


if __name__ == "__main__":
    synthetic()
    archived()
