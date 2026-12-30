"""Extra arithmetic check on already observed results. No archive reader or network."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def table(name):
    with (HERE / name).open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f))

receipt = HERE / "Receipt.json"
assert digest(receipt) == "6b680984a2e700ec5379860479f8c410d5beb358b32ad347adbb3fd22d8f5650"
for path, h in json.loads(receipt.read_bytes())["outputs_sha256"].items():
    assert digest(HERE / path) == h
src = json.loads((HERE / "Sources.json").read_text(), parse_float=D)
effects = table("Effects.csv")
summary = {"receipt_sha256": digest(receipt), "script_sha256": digest(Path(__file__)),
           "timing_usd_standard_8000_each": {}, "deltas_in_usd": []}
summaries = {}
for t, s in src["tickers"].items():
    comparisons = {r["mode"]: r for r in table("Comparisons.csv") if r["ticker"] == t}
    for mode, r in comparisons.items():
        end = s["gspy"][r["end"]]
        exit_mark = (D(end["value"]) / end["shares"]).quantize(D(".01"))
        entry_mark = (exit_mark / D(r["price_factor"])).quantize(D(".01"))
        qty_ex, qty_prior = D(1), D(1)
        for event in s["events"]:
            if not r["start"] < event["ex_date"] <= r["end"]:
                continue
            dist = event["amount"]
            before = (dist / event["amount_over_prev"]).quantize(D(".01"))
            at_ex = (dist / event["amount_over_ex"]).quantize(D(".01"))
            qty_ex += qty_ex * dist / at_ex
            qty_prior += qty_prior * dist / (before - dist)
        assert abs(exit_mark * qty_ex / entry_mark - D(r["ex_close_factor"])) < D("1e-12")
        assert abs(exit_mark * qty_prior / entry_mark - D(r["prior_close_factor"])) < D("1e-12")
    delta = D(comparisons["carried"]["archive_factor"]) - D(comparisons["fresh"]["archive_factor"])
    summary["timing_usd_standard_8000_each"][t] = float(D(7999) * D(".9995") / D("1.0005") * delta)
summary["timing_usd_standard_8000_each"]["three_total"] = sum(summary["timing_usd_standard_8000_each"].values())
for start in ("2016-01", "2025-03", "2026-01"):
    for cost in ("standard", "stress"):
        subset = [r for r in effects if r["account_start"] == start and r["cost"] == cost]
        assert sorted(r["ticker"] for r in subset) == ["CVS", "GE", "NEM"]
        net = sum(D(x["archive_net_usd"]) for x in subset)
        record = dict(start=start, cost=cost, archive_net_for_three=float(net))
        for field in ("reconstructed", "ex_close", "cash_dividends", "price_only"):
            record[field + "_minus_archive"] = float(sum(D(x[field + "_net_usd"]) for x in subset) - net)
        summary["deltas_in_usd"].append(record)
path = HERE / "Sensitivity.json"
data = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("ascii")
if not path.exists():
    with path.open("xb") as f:
        f.write(data)
assert data == path.read_bytes()
print("Sensitivity.json", digest(path))
