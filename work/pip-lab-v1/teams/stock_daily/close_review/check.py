"""PIP-233 independent static and economic cross-check. No browser or network."""
import csv
import hashlib
import json
import re
import sys
from decimal import Decimal as D, getcontext
from math import prod
from pathlib import Path

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
getcontext().prec = 64
here = Path(__file__).resolve().parent
root = here.parent
pins = {}


def source(name, pin):
    b = (root / name).read_bytes()
    pins[name] = hashlib.sha256(b).hexdigest()
    assert pins[name] == pin, name
    return b.decode("utf-8")


def read(name, pin):
    return json.loads(source(name, pin))


digest = "9947fdb0312e6216ee6ed6b34692a011ba4cfec33ae5ae6f4f7cc7bd4c1f1ad8"
page = source("Preview-9947fdb0312e.html", digest)
if sys.argv[1:] == ["published"]:
    assert hashlib.sha256((root/"Market.html").read_bytes()).hexdigest() == digest
elif sys.argv[1:]:
    raise SystemExit("Run without arguments or use published for the final copy.")
proof = read("independent/DailyProof.json", "f6b8bd4dd5324cb91da568b91676aeb3a0c9b988f5c3b24f65d9de7834c52436")
daily = read("independent/Daily.json", proof["independent"]["Daily"])
risk = read("independent/DailyRisk.json", proof["independent"]["DailyRisk"])
scan = read("primary/Scan.json", proof["primary"]["scan"])
study = read("primary/Study.json", proof["primary"]["months"])
primary_risk = read("primary/DailyRisk.json", proof["primary"]["loss"])
why = read("Attribution.json", "161e69e4c91d1d3f24e1a0a4da74988274b04c18e6c1641bf2905cda156c4012")
source("why.py", "25374bb0a7a7809cd7a46e116b1b52fd04414a7e2e6d31efa55e3594710e3bc6")
assert why["study"] == proof["primary"]["months"]
csv_text = source("../../multi_asset/Adjusted.csv", proof["archive"])
records = list(csv.DictReader(csv_text.splitlines()))
spy = {r["Date"]: D(r["SPY"]) for r in records}
ui = json.loads(re.search(r"^const evidence=(.*);$", page, flags=re.M)[1])
assert ui["date"] == daily["as_of"] == scan["as_of"] == records[-1]["Date"] == "2026-07-17"
assert ui["sessions"] == daily["sessions"] == len(spy) == len(records) == 2902
assert ui["start"] == records[0]["Date"] and ui["pending"] and not ui["example"]
assert ui["months"] == len(daily["intervals"]) == 125
assert ui["range"] == ["2016-02", "2026-06"] and not daily["missing"]
assert study["coverage"]["incomplete"]["economic_gain"] is None
assert not study["coverage"]["incomplete"]["scored"] and not study["coverage"]["withheld_paths"]
assert ui["assess"] == study["assessment"]["simulation_check"] == "failed"
required_text = [
    "Historical close · US market", "17 July 2026", "Saved history, with no live price updates.",
    "Simulation · $40,000 start", "No withdrawals took place.", "No orders or account access",
    "The partial final month is excluded.", "one session before month end", "at the final close",
    "an average of $4,000 a month after costs", "Daily observation only.", "including months with no sale",
    "Cash earns zero.", "fractional adjusted-price units", "FX, personal taxes and broker restrictions",
    "$0.35 and 0.01%", "$1 and 0.05%", "$1 and 0.20%", "The list includes known survivors."
]
assert all(label in page for label in required_text)
groups = {
    "company": "COST GOOGL JNJ JPM KO NVDA WMT XOM",
    "sector": "XLB XLE XLF XLI XLK XLP XLU XLV XLY",
    "index": "EEM EFA IWM QQQ SPY",
    "other": "GLD IEF",
}
tags = {s: tag for tag, names in groups.items() for s in names.split()}
shown = {x["symbol"]: x for x in ui["securities"]}
assert set(shown) == set(tags) == set(records[0]) - {"Date"} and len(ui["securities"]) == 24
assert shown["GOOGL"]["name"] == "Alphabet A" and shown["NVDA"]["name"] == "NVIDIA"
for data in [daily, scan]:
    assert len(data["instruments"]) == 24 and {x["ticker"] for x in data["instruments"]} == set(tags)
    for x in data["instruments"]:
        s = x["ticker"]
        row = shown[s]
        assert row["tag"] == tags[s] and row["above"] == x["above_sma_200"]
        assert row["draw"] == x["drawdown_252_pct"]
        assert row["mom"] == [x[f"return_{n}_pct"] for n in [21, 63, 252]]
assert ui["market"] == scan["market"]
assert ui["market"]["sectors_above_200"] == sum(shown[s]["above"] for s in groups["sector"].split()) == 8
assert ui["market"]["status"] == "matched" and shown["SPY"]["above"]
assert set(ui["cases"]) == {"low", "standard", "stress"}
rows = {}
for fee, cases in ui["cases"].items():
    assert set(cases) == {"passive", "breadth", "trend", "cash", "omit_best"}
    for name, panel in cases.items():
        key = fee + "/" + name
        independent = daily["summary"][key]
        a = independent["all"]
        b = study["summaries"][fee][name]
        c = b["all"]
        loss = risk["outcomes"][key]["with_entries"]["percent"]["decline"]
        assert loss == next(x["with_entry"]["max_pct"] for x in primary_risk["paths"]
                            if x["cost"] == fee and x["strategy"] == name)
        expected = dict(avg=a["per_month"], bad=a["loss_months"], end=a["value"],
                        hits=sum(D(r["net"]) >= 48000 for r in independent["rolling"]),
                        loss=loss, next=independent["next"]["per_month"], sales=a["sales"],
                        target=a["income_months"], year=independent["first"]["net"],
                        years=len(independent["rolling"]))
        assert expected == panel == dict(avg=c["monthly_average"], bad=c["losing_months"],
              end=c["ending_cash"], hits=b["rolling_years_at_goal"], loss=loss,
              next=b["following"]["monthly_average"], sales=c["sales"], target=c["months_at_goal"],
              year=b["first_year"]["net"], years=b["rolling_years"])
        rows[key] = {"average": panel["avg"], "ending_cash": panel["end"], "sales": panel["sales"]}

# Construct fee-free factors from the original, unrounded adjusted prices and the
# previously independent active-month ledger. Do not import the lead calculator.
periods = {x["period"]: x for x in daily["intervals"]}
ratios = {t: spy[x["end"]] / spy[x["start"]] for t, x in periods.items()}
books, invested, checks = {}, {}, []
def within(given, expected, scale="usd"):
    err = abs(D(given) - expected)
    checks.append((scale, err))
    assert err < D("1e-8" if scale == "usd" else "1e-10"), (given, expected)
    assert round(D(given), 2) == round(expected, 2)

for name in ("breadth", "trend", "passive"):
    ledger = [x for x in daily["months"] if x["cost"] == "standard" and x["strategy"] == name]
    assert [m["period"] for m in ledger] == list(periods)
    active = [m["period"] for m in ledger if m["active"]]
    invested[name] = set(active)
    before = 40000 * prod(ratios[t] for t in active)
    after = D(ledger[-1]["cash"])
    fees = sum(D(x["fees"]) for x in ledger)
    books[name] = dict(before=before, after=after, charged=fees, drag=before-after,
                       compounding_effect=before-after-fees)
    for key, value in books[name].items():
        within(why["books"][name][key], value)
assert invested["breadth"] < invested["trend"] < invested["passive"]
assert set(why["comparisons"]) == {"passive_breadth", "passive_trend", "trend_breadth"}
bridge = {}
for key, pair in why["comparisons"].items():
    more, less = key.split("_")
    extra = sorted(invested[more]-invested[less])
    assert [x["period"] for x in pair["months"]] == extra
    assert pair["count"] == len(extra) and pair["positive"] == sum(ratios[t] > 1 for t in extra)
    for x in pair["months"]:
        month = periods[x["period"]]
        assert (x["held_by"], x["omitted_by"]) == (more, less)
        assert x["signal"] == month["signal_date"] and x["sectors_above_200"] == month["count"]
        within(x["gross_pct"], 100*(ratios[x["period"]]-1), "percentage_points")
    factor = prod(ratios[t] for t in extra)
    within(pair["gross_factor"], factor, "factor")
    within(pair["pct"], 100*(factor-1), "percentage_points")
    gross = books[more]["before"] - books[less]["before"]
    net = books[more]["after"] - books[less]["after"]
    explicit = books[less]["charged"] - books[more]["charged"]
    amounts = dict(gap_gross=gross, gap_net=net, gap_due_to_charges_only=explicit,
                   gap_due_to_total_cost_effect=net-gross)
    for field, amount in amounts.items():
        within(pair[field], amount)
    bridge[key] = dict(months=len(extra), positive=pair["positive"],
                       **{k: str(round(v, 2)) for k, v in amounts.items()})
result = dict(sha256=pins, checker_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              wording_checks=len(required_text), symbols=len(shown), independent_panels=rows,
              attribution_numbers=len(checks), comparisons=bridge,
              max_absolute_difference={u: str(max(v for k, v in checks if k == u))
                                       for u in sorted({k for k, _ in checks})})
encoded = (json.dumps(result, indent=2, sort_keys=True)+"\n").encode()
target = here/"Check.json"
if not target.exists():
    with target.open("xb") as stream:
        stream.write(encoded)
assert target.read_bytes() == encoded
print("PASS", hashlib.sha256(encoded).hexdigest(), result["max_absolute_difference"])
