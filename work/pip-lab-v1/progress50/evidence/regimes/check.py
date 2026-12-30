"""29 Dec 2026. Attribute existing strict sales by prior BTC direction. No reselection."""
import csv, hashlib, json, sys
from datetime import datetime
from decimal import Decimal as D, getcontext
from pathlib import Path

assert sys.version_info[:2] == (3, 12) and __debug__ and sys.dont_write_bytecode
getcontext().prec = 50
here = Path(__file__).resolve().parent
lab = here.parents[2]
sales = lab / "teams/quantity_hold/Sales.csv"
bars = lab / "venue_public/BTC.csv"
ledger = lab / "runs/brief29/margin/Lots.json"
for file, sha in (
    (sales, "a5a048b7d87b0546e1d0be29a6b135ac063eb2c70f710bf123ae74906c7f8ba9"),
    (bars, "7cc3bd89e7cbe150b204e16aa5c8ce35be0eb5b13ccacd87a7b7613ae5796e5c"),
    (ledger, "09dce3632c14a27cd4b2e81468409eeb162cafe386865069a9687f078e19780a"),
):
    assert hashlib.sha256(file.read_bytes()).hexdigest() == sha

def epoch(iso):
    assert iso.endswith("Z")
    return int(datetime.fromisoformat(iso).timestamp())

hour = 3600
with bars.open(encoding="ascii", newline="") as f:
    btc = {}
    for bar in csv.DictReader(f):
        t = int(bar["epoch"])
        assert t == epoch("2025-07-25T00:00Z") + hour * len(btc)
        btc[t] = D(bar["close"])
        assert btc[t].is_finite() and btc[t] > 0
assert t + hour == epoch("2026-12-28T00:00Z")
with sales.open(encoding="ascii", newline="") as f:
    source = [r for r in csv.DictReader(f) if r["case"] == "all/10/lot"]
logs = json.loads(ledger.read_bytes())
assert len(source) == 266
cash = [D(8), D(8)]
last_exit = epoch("2025-08-01T00:00Z") - 1
paired = []
fields = "decision_utc symbol entry_utc exit_utc reason units buy sale debit credit net settled".split()
for r, base, extra in zip(source, logs["0"]["active"], logs["200"]["active"], strict=True):
    assert [r[k] for k in fields] == base and base[:5] == extra[:5]
    d, e, x = map(epoch, (base[0], base[2], base[3]))
    assert last_exit < d and d % (6 * hour) == 0 and e == d + hour
    assert e <= x <= e + 24 * hour and x < epoch("2026-12-28T00:00Z")
    assert base[4] == ("time" if x == e + 24 * hour else "stop")
    last_exit = x
    # Hour stamps mark opens. Closes of D-25 and D-1 are 24 hours apart.
    delta = btc[d - hour] - btc[d - 25 * hour]
    direction = "up" if delta > 0 else "down" if delta < 0 else "flat"
    for i, row in enumerate((base, extra)):
        qty, buy, sale, debit, credit, net, settled = map(D, row[5:])
        fixed = D("0.0002") * i
        assert D("0.42") <= qty * buy < debit <= min(cash[i] / 10, D("0.62"))
        assert debit == qty * buy * D("1.001") + fixed
        assert credit == qty * sale * D("0.999") - fixed
        assert credit - debit == net and cash[i] + net == settled
        cash[i] = settled
    paired.append((direction, d >= epoch("2026-08-01T00:00Z"), D(base[10]), D(extra[10])))

def totals(rows):
    values = [r[2] for r in rows]
    net = sum(values, D(0))
    return dict(sales=len(rows), wins=sum(x > 0 for x in values),
                base=net, base_less_largest_gain=net - max([D(0)] + values),
                extra=sum((r[3] for r in rows), D(0)))

results = {"all": totals(paired)}
for group in ("up", "down", "flat"):
    rows = [r for r in paired if r[0] == group]
    results[group] = totals(rows)
    results[group + "_before_aug26"] = totals([r for r in rows if not r[1]])
    results[group + "_from_aug26"] = totals([r for r in rows if r[1]])
for i, key in enumerate(("base", "extra")):
    assert sum(results[g][key] for g in ("up", "down", "flat")) == cash[i] - 8 == results["all"][key]
print(json.dumps(results, indent=2, default=str))
