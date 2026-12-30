import json
import runpy
from decimal import Decimal as D
from pathlib import Path

analyze = runpy.run_path(str(Path(__file__).with_name("module.py")))["analyze"]


def row(feed, fee, i, q=".5", sale="1.1", replace=False):
    token = "A" if i < 27 else ("B" if feed == "kucoin" else "C")
    shared = i < 27
    extra = D(fee) / 1000000
    debit = D(q) * D("1.001") + extra
    credit = D(q) * D(sale) * D(".999") - extra
    raw = D(sale) + D(".002")
    d = f"d{i}"
    basic = dict(micro=fee, decision=d, entry="e"+d, symbol="D" if replace else token,
                 units=q, buy="1", sell=sale, debit=str(debit), credit=str(credit),
                 net=str(credit - debit), gross=str(D(q)*(raw-D(".999"))))
    marks = {h: dict(**basic, horizon=str(h), raw_exit=str(raw), reason="time",
                     exit=d+"+"+str(h), gap="0", feed=feed) for h in (1,4,12,24)}
    return dict(**basic, window="restart", signal=feed, execution=feed, mode="daily",
                pair="shared" if shared else "unshared", exit=d+"+24", reason="time",
                other_pick="A" if shared else "", other_status="bought" if shared else "blank",
                active_decision="", active_symbol="", active_exit="", depth="0",
                root="" if shared else d, cause="shared" if shared else "nomination",
                c1="1", o1=".999", marks=marks)


def data():
    return [row(f, m, i) for f in ("kucoin", "binance") for m in ("0", "200") for i in range(35)]


original = json.loads(json.dumps(analyze(data())))
for feed in original.values():
    for label, count in (("all",35), ("shared",27), ("unshared",8)):
        group = feed[label]
        assert group["repeated_context"] == group["common"] == count
        assert D(group["net_change"]) == D(group["fixed"]) == -count * D(".0004")

changed = data()
changed[35] = row("kucoin","200",0,q=".49",sale="1.2")
changed[69] = row("kucoin","200",34,replace=True)
changed[68].update(root="earlier", depth="1", other_status="busy")
result = analyze(changed)["kucoin"]
t = result["all"]
assert t["common"] == 34 and t["base_only"] == t["extra_only"] == 1
assert t["changed_units"] == t["changed_endpoint"] == t["price_fields_changed"] == 1
assert t["dependencies_changed"] == t["labels_changed"] == 1 and t["repeated_context"] == 32
assert D(t["fixed"]) == D("-.0136") and D(t["membership_effect"]) == D("-.0004")
assert D(t["size_effect"]) == D("-.000979") and D(t["endpoint_effect"]) == D(".048951")
assert D(t["net_change"]) == D(".033972")
assert result["unshared"]["base_only"] == result["unshared"]["extra_only"] == 1

faults = ("duplicate", "missing", "pair", "micro", "label", "horizon", "gross", "fee", "endpoint")
for fault in faults:
    rows = data()
    if fault == "duplicate":
        rows.append(rows[0])
    elif fault == "missing":
        rows.pop()
    elif fault == "pair":
        rows[0]["pair"], rows[34]["pair"] = "unshared", "shared"
    elif fault == "micro":
        rows[0]["micro"] = "100"
    elif fault == "label":
        rows[0]["marks"][12]["symbol"] = "C"
    elif fault == "horizon":
        del rows[0]["marks"][1]
    elif fault == "gross":
        rows[0]["marks"][4]["gross"] = "0"
    elif fault == "fee":
        rows[0]["debit"] = ".5"
    elif fault == "endpoint":
        rows[0]["exit"] = "wrong"
    try:
        analyze(rows)
    except ValueError:
        continue
    raise AssertionError(fault)
print(f"{len(faults)+2} synthetic scenarios passed")
