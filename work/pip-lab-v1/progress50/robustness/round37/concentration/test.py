import csv
import json
import runpy
import sys
from decimal import Decimal as D
from pathlib import Path

code = runpy.run_path(str(Path(__file__).with_name("module.py")))
analyze, keys = code["analyze"], code["CASES"]


def purchase(case, symbol):
    w, f, m = case
    e = D(m) / 1000000
    debit = D(".5010005") + e
    zec = symbol == "ZEC"
    common = dict(micro=m, decision="d1" if zec else "d2", symbol=symbol, entry="start",
                  units=".5", buy="1.001", debit=str(debit))
    marks = {}
    for h, raw, sale in ((1, "1", ".999"), (4, "1.2", "1.198"),
                         (12, ".85", ".849"), (24, ".85", ".849")):
        credit = D(".4995") * D(sale) - e
        marks[h] = dict(**common, feed=f, horizon=str(h), raw_exit=raw, sell=sale,
                        exit="t10" if h >= 12 else "t" + str(h), reason="stop" if h >= 12 else "time",
                        gross=str((D(raw) - 1) / 2), net=str(credit - debit), credit=str(credit))
    final = {p: marks[24][p] for p in ("sell", "credit", "exit", "reason", "gross", "net")}
    return dict(**common, **final, marks=marks, window=w, signal=f, execution=f, mode="daily",
                c2="1.1" if zec else ".9", c1=".9" if zec else "1.1", o0=".8", c0="1.2", o1="1")


def sample():
    return {k: [purchase(k, "ZEC"), purchase(k, "ETH")] for k in keys}


out = json.loads(json.dumps(analyze(sample())))
assert len(out) == 8
for key, groups in out.items():
    e = D(".0004") if key.endswith("|200") else D(0)
    zec = groups["zec"]["1"]
    assert D(zec["buy_drag"]) == D(zec["sell_drag"]) == D(".0005")
    assert D(zec["commissions"]) == D(".001") and D(zec["fixed"]) == e
    assert D(zec["net"]) == -D(zec["cost"]) == -D(".002") - e
    assert D(zec["prior_move"]) == D("-.1") and D(zec["delay_move"]) == D(".05")
    assert D(groups["other"]["1"]["delay_move"]) == D("-.05")
    assert D(groups["all"]["1"]["delay_move"]) == 0
    assert D(groups["all"]["4"]["sell_drag"]) == D(".002")
    assert D(groups["all"]["4"]["gross"]) == D(".2")
    assert groups["all"]["12"] == groups["all"]["24"]
    for t in groups["all"].values():
        assert t["n"] == 2 and D(t["prior_cost"]) == D(t["delay_cost"]) == 0

changed = sample()
changed[keys[0]][0].update(c2="500", c1=".001", o0="900", c0=".002")
different = analyze(changed)["|".join(keys[0])]["zec"]
for h, t in different.items():
    for field in ("gross", "net", "cost", "commissions", "fixed", "buy_drag", "sell_drag"):
        assert t[field] == out["|".join(keys[0])]["zec"][h][field]

faults = ("missing", "duplicate", "control", "purchase", "identity", "sale", "gross",
          "net", "credit", "metadata", "endpoint", "stop", "horizon")
for fault in faults:
    cases = sample()
    row = cases[keys[0]][0]
    m = row["marks"][1]
    if fault == "missing":
        del cases[keys[0]]
    elif fault == "duplicate":
        cases[keys[0]].append(row)
    elif fault == "control":
        row["c1"] = "0"
    elif fault == "purchase":
        row["debit"] = ".5012"
    elif fault == "identity":
        m["units"] = ".6"
    elif fault == "sale":
        m["raw_exit"] = ".9995"
    elif fault in ("gross", "net", "credit"):
        m[fault] = "1"
    elif fault == "metadata":
        m["feed"] = "other"
    elif fault == "endpoint":
        row["net"] = "-1"
    elif fault == "stop":
        row["marks"][12]["exit"] = "t11"
    elif fault == "horizon":
        del row["marks"][4]
    try:
        analyze(cases)
    except ValueError:
        continue
    raise AssertionError(fault)
print(f"{len(faults)+2} synthetic scenarios passed")

if "--recorded" in sys.argv:
    # Independent identity for the old totals before the timing study. No new prices.
    root = Path(__file__).resolve().parents[3]

    def read(name):
        with (root / name).open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    source = read("source/Sales.csv")
    daily = [r for r in source if r["mode"] == "daily" and r["signal"] == r["execution"]]
    recorded = read("robustness/round35/Marks.csv")
    old = read("robustness/round35/Cohorts.csv")
    lookup = {(m["feed"], m["micro"], m["decision"], m["symbol"], m["horizon"]): m for m in recorded}
    assert len(lookup) == len(recorded)
    totals = {}
    for r in daily:
        amounts = set()
        for h in ("1", "4", "12", "24"):
            m = lookup[r["signal"], r["micro"], r["decision"], r["symbol"], h]
            u, buy, raw, sell, gross, net = (D(m[k]) for k in ("units", "buy", "raw_exit", "sell", "gross", "net"))
            first = gross - u * (raw - buy)
            last = u * (raw - sell)
            fees = u * (buy + sell) / 1000 + D(m["micro"]) / 500000
            assert first > 0 and last > 0 and first + last + fees == gross - net
            amounts.add(first)
            if h == "24":
                assert all(D(r[k]) == D(m[k]) for k in ("net", "gross", "debit", "credit", "sell"))
            for group in ("all", "zec" if r["symbol"] == "ZEC" else "other"):
                key = (r["window"], r["signal"], r["micro"], group, h)
                t = totals.setdefault(key, [0, D(0), D(0), D(0)])
                t[0] += 1
                t[1] += gross
                t[2] += net
                t[3] += first + last + fees
        assert len(amounts) == 1
    assert len(totals) == len(old) == 96
    for r in old:
        key = tuple(r[k] for k in ("window", "feed", "micro", "group", "hour"))
        assert totals[key] == [int(r["n"]), D(r["gross"]), D(r["net"]), D(r["cost"])]
    print(f"{len(daily)} daily rows and {len(totals)} original groups reconciled")
