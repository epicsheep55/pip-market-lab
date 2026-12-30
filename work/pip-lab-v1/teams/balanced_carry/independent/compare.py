"""Read two reports after the independent reconstruction has finished."""
from core import TEAM, HERE, D, ZERO, need, digest
from verify import MONTHS, read_month, slots
import json
from zipfile import ZipFile
from datetime import datetime

files = [TEAM/"Source.json", TEAM/"Summary.json", TEAM/"Monthly.json", HERE/"Evidence.json"]
source, s, m, evidence = [json.loads(p.read_text(encoding="utf-8-sig"), parse_float=D) for p in files]
cc = {"ceiling":"ceiling", "signed":"0", "base":"0.001", "stress":"0.003"}
checks = {}


def compare(group, row, **fields):
    for label, value in fields.items():
        if isinstance(value, str):
            ok = row[label] == value
        else:
            ok = abs(D(row[label]) - D(value)) < D("0.000000001")
        need(ok, f"{group} {label} {value} vs. {row[label]}")
        checks[group] = checks.get(group, 0) + 1


need(evidence["full_coverage"] and s["phase"] == "complete", "missing month")
pin = json.loads((TEAM/"Precommit.json").read_text(encoding="utf-8-sig"))
need(pin == source["commit"] and pin["plan_sha256"] == digest(TEAM/"Plan.md"), "commitment")
need(len(source["requests"]) == len(set(r["file"] for r in source["requests"])) == 48, "missing receipt")
last = datetime.fromisoformat(pin["utc"])
for r in source["requests"]:
    step = datetime.fromisoformat(r["utc"])
    need(last < step, "receipt order")
    last = step
    compare("source", r, status=200, sha256=evidence["hashes"][r["file"]],
            size=(TEAM/"archive"/r["file"]).stat().st_size)

cals = m["calendar"]
need(list(cals) == MONTHS, "incomplete calendar")
spot = evidence["spot"]
offset = 0
negative = 0
zero = 0
for label, day in zip(MONTHS, spot["months"], strict=True):
    rates, _ = read_month(label)
    with ZipFile(TEAM/"archive"/f"BTCUSDT-fundingRate-{label}.zip") as z:
        stamps = [int(x.split(b",")[0]) for x in z.read(z.namelist()[0]).splitlines()[1:]]
    jitter = max(abs(a-b) for a,b in zip(stamps,slots(label),strict=True))
    offset = max(offset,jitter)
    negative += sum(rates) < 0
    zero += sum(x == 0 for x in rates)
    compare("calendar", cals[label], events=len(rates), negative=sum(r < 0 for r in rates),
            simple_rate=sum(rates), credits_only=sum(r for r in rates if r>0), max_abs_offset_ms=jitter,
            high_vs_open=D(day["peak_vs_open"]), spot_days=len(rates)//3,
            spot_close_vs_first_open=D(day["close"])/D(spot["start"])-1)
    for code in ("signed", "base", "stress"):
        compare("spot", s["spot"][code][label], cash=40000,
                all_btc=D(day["hold_whole_"+cc[code]]), half_btc=D(day["hold_half_"+cc[code]]))
compare("data", s["data"], months=24, events=evidence["events"], negative=evidence["negative"],
        positive=evidence["events"]-evidence["negative"]-zero, zero=zero,
        net_negative_months=negative, max_abs_offset_ms=offset, spot_hash=spot["sha256"], spot_rows=731,
        minimum_as_of=evidence["floor"]["asof"], spot_minimum=D(evidence["floor"]["lower_USDT"]),
        minimum_source_hash=evidence["floor"]["sha256"])
compare("shocks", s["shocks"], largest_spot_month=spot["largest"]["month"],
        largest_high_above_open=D(spot["largest"]["peak_vs_open"]), one_percent_adverse_basis_on_20k=-200)
compare("shocks", s["shocks"]["isolated_cash_left_before_maintenance_and_fees"],
        **{f"+{v}%":200*(100-v) for v in [25,50,100]})


for code, key in cc.items():
    expected = evidence["accounts"][key]
    actual = s["cases"][code]
    cost = ZERO if key == "ceiling" else D(key)
    compare("coverage", actual, skip_best=expected["best_pct"], without_best=D(expected["final_less_best"]),
            fee_per_side=cost)
    if code != "ceiling":
        check30 = ((D("2.2").ln() + 12 * (1 + 2 * cost).ln()) / 1080).exp()
        compare("hurdles", s["hurdles"][code], pilot_per_leg=4/(1+2*cost),
                pilot_cost_reserve=8 - 8/(1+2*cost), minimum_budget_for_spot=10*(1+2*cost),
                full_bill_month_funding_multiplier=D("1.1")*(1+2*cost),
                constant_rate_each_8h_30_days_for_bill=D(evidence["hurdles"][key]["90"]["positive_rate_for_one_month"]),
                constant_rate_each_8h_30_days_for_88k=2*(check30-1))
    balance = D(40000)
    withdrawal = D(40000)
    rows = expected["months"]
    for i, (row, entry) in enumerate(zip(rows, m["cases"][code], strict=True), 1):
        initial = balance/(2+4*cost)
        compare("account_month", entry, month=row["month"], number=i, factor=1 + D(row["month_rate"]),
                start=balance, initial_per_leg=initial, opening_cost_reserve=balance-2*initial,
                gain=D(row["gain"]), end=D(row["balance"]), pilot_end=D(row["pilot"]),
                drawdown=D(row["drawdown"]), withdrawal_start=withdrawal, paid=D(row["out"]),
                after_payment=D(row["remaining"]), unpaid=4000-D(row["out"]))
        balance = D(row["balance"])
        withdrawal = D(row["remaining"])
    for period, start, end in [("month_12",0,12), ("month_16",0,16), ("month_24",0,24),
                               ("observed",0,24), ("year_2",12,24)]:
        part = rows[start:end]
        earnings = sum(D(t["gain"]) for t in part)
        draw = sum(D(t["out"]) for t in part)
        low = min(part, key=lambda t:D(t["gain"]))
        high = max(part, key=lambda t:D(t["gain"]))
        compare("account_period", actual[period], months=len(part), start=D(part[-1]["balance"])-earnings,
                end=D(part[-1]["balance"]), pilot_end=D(part[-1]["pilot"]), gain=earnings,
                target_end=40000+4000*end, average_gain=earnings/len(part),
                best=high["month"], best_gain=D(high["gain"]), worst=low["month"], worst_gain=D(low["gain"]),
                losses=sum(D(t["gain"])<0 for t in part), hits=sum(D(t["gain"])>=4000 for t in part),
                paid=draw, unpaid=4000*len(part)-draw, full_bills=sum(D(t["out"])==4000 for t in part),
                no_payment=sum(D(t["out"])==0 for t in part), after_payment=D(part[-1]["remaining"]),
                month_end_drawdown=min(D(t["drawdown"]) for t in part))

v1 = TEAM/"v1_bad_spot"/"Summary.json"
prior = json.loads(v1.read_text(encoding="utf-8-sig"), parse_float=D)
need(prior["cases"] == s["cases"], "check old funding results")
rejected = sum(prior["spot"][code][date][field] != s["spot"][code][date][field] for date in MONTHS
               for code in ("signed","base","stress") for field in ("all_btc","half_btc"))
need(rejected == 144, "expected original overstatement")
receipt = dict(agreed=checks, total=sum(checks.values()), tolerance_absolute="1e-9",
               rejected_original_spot_fields=rejected, v1_summary_sha256=digest(v1),
               sha256={k.name:digest(k) for k in files+[HERE/"compare.py"]})
print(json.dumps(receipt,indent=2))
(HERE/"Match.json").write_text(json.dumps(receipt,indent=2)+"\n",encoding="utf-8")
