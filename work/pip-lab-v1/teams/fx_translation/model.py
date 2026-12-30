"""PIP-268. Historical attribution only. No trading logic and no network access."""
import csv, hashlib, io, json, sys, zipfile
from collections import defaultdict
from datetime import datetime, UTC, date
from decimal import Decimal as D, ROUND_HALF_UP, ROUND_CEILING, getcontext
from pathlib import Path

getcontext().prec = 38
HERE = Path(__file__).resolve().parent
MKT = HERE.parent.parent / "multi_asset"
CP = HERE.parent / "compound_pay"
HIST = HERE / ".private" / "eurofxref-hist.zip"
BEGIN, END = "2015-12-31", "2026-06-30"
BASE, GOAL = D(40000), D(4000)
COSTS = {"none": (D(0), D(0)), "example": (D(5), D(".005")), "high": (D(15), D(".01"))}
NAMES = ("cash", "spy", "qqq", "blend", "fixed_ai")
MONTHS = [f"{2016 + n // 12}-{1+n%12:02d}" for n in range(126)]
FIXED_INPUTS = {"../../multi_asset/Adjusted.csv": "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58",
                "../../multi_asset/results/Months.csv": "2f82ec430d1dfe687d6a0dc44aab4047151c79c7cc25fdb2b6e972624a30545b",
                "../compound_pay/Months.csv": "33c40b98d5866ef083842b33ed0b0b188d82dd6d8f6bb1737139a16b5d3e6ddc"}

def digest(value):
    return hashlib.sha256(value).hexdigest()

def numeric(x):
    if x is None:
        return None
    return float(x.quantize(D(".01"), rounding=ROUND_HALF_UP))

def rounded(x, digits=6):
    return None if x is None else round(float(x), digits)

def outbound(amount, rate, cost):
    fixed, pct = COSTS[cost]
    if amount == 0:
        return D(0)
    return None if rate is None else max(D(0),amount-fixed) * (1-pct) * rate

def required(goal, rate, cost):
    fixed, pct = COSTS[cost]
    return None if rate is None else (fixed + goal / ((1-pct)*rate)).quantize(D(".01"), rounding=ROUND_CEILING)

def delta(last, first):
    return None if last is None or first is None else last - first

def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)

def setup():
    assert sys.version_info[:2] == (3,12) and sys.flags.dont_write_bytecode and __debug__
    files = {p:digest((HERE/p).read_bytes()) for p in [*FIXED_INPUTS,"Plan.md","model.py","tests.py","acquire.py","Source.json"]}
    for k,v in FIXED_INPUTS.items():
        assert files[k] == v
    lock = HERE/"Lock.json"
    if sys.argv[1:] == ["freeze"]:
        assert not lock.exists() and not (HERE/"Summary.json").exists()
        lock.write_text(json.dumps(dict(utc=datetime.now(UTC).isoformat(),sha256=files), indent=2)+"\n",encoding="utf-8")
        print("Locked pre-score",digest(lock.read_bytes()))
        raise SystemExit(0)
    assert sys.argv[1:] == [] and json.loads(lock.read_text())["sha256"] == files

def cross(usd, ils):
    if usd in ("", "N/A") or ils in ("", "N/A"):
        return None
    usd, ils = D(usd), D(ils)
    assert all(x.is_finite() and x>0 for x in (usd, ils))
    return ils/usd

def rates_for(requested):
    """For offline reruns the derived cross table alone is sufficient."""
    if not HIST.exists():
        assert digest((HERE/"Derived.csv").read_bytes()) == json.loads((HERE/"Receipt.json").read_text())["sha256"]["Derived.csv"]
        prior = {r["date"]: D(r["ils_per_usd"]) if r["ils_per_usd"] else None for r in rows(HERE/"Derived.csv")}
        assert set(prior) == requested
        return prior
    src = json.loads((HERE/"Source.json").read_text())
    assert digest(HIST.read_bytes()) == src["zip_sha256"]
    with zipfile.ZipFile(HIST) as z:
        data = z.read(src["csv_name"])
    assert digest(data) == src["csv_sha256"]
    found = {}
    for item in csv.DictReader(io.StringIO(data.decode("ascii"))):
        stamp = item["Date"]
        if stamp not in requested:
            continue
        assert stamp not in found and BEGIN <= stamp <= END
        found[stamp] = cross(item["USD"],item["ILS"])
    return {k:found.get(k) for k in requested}

def read_history():
    days = [r["Date"] for r in rows(MKT/"Adjusted.csv") if BEGIN <= r["Date"] <= END]
    assert days == sorted(set(days)) and days[0] == BEGIN and days[-1] == END
    assert all(date.fromisoformat(v).weekday() < 5 for v in days)
    calendar = defaultdict(list)
    for day in days[1:]:
        calendar[day[:7]].append(day)
    assert list(calendar) == MONTHS
    closes = [BEGIN]+[v[-1] for v in calendar.values()]
    inputs = defaultdict(list)
    for row in rows(MKT/"results"/"Months.csv"):
        if row["mode"] == "retain" and row["strategy"] in NAMES and row["cost"] in ("standard","stress"):
            inputs[("241",row["strategy"],row["cost"],"2016-01","retain")].append(row)
    for row in rows(CP/"Months.csv"):
        parts = row["strategy"], row["cost"], row["start"], row["mode"]
        if parts == ("fixed_no_nvda","standard","2016-01","retain") or (
            parts[0] == "fixed_ai" and parts[3] == "delayed" and parts[1:3] in
            (("standard","2016-01"),("stress","2016-01"),("standard","2021-01"))):
            inputs[("245",*parts)].append(row)
    assert len(inputs)==14
    dates = set(closes)
    for (source, strategy, cost, start, mode), path in inputs.items():
        assert [r["month"] for r in path] == MONTHS[MONTHS.index(start):]
        last = BASE
        total = D(0)
        payments = D(0)
        for row in path:
            assert abs(D(row["opening"])-last) < D("1e-6")
            paid, end = D(row["paid"]), D(row["closing"])
            reported = D(row["net" if source=="241" else "gain"])
            assert abs(end+paid-last-reported) < D("1e-6")
            assert 0 <= paid <= GOAL and end>0
            total += reported
            payments += paid
            if paid:
                m = calendar[row["month"]]
                assert mode=="delayed" and row["pay_date"]==m[3] and int(row["eligible"])==1
                dates.update((m[3],m[4]))
            last = end
        assert abs(last+payments-BASE-total)<D("1e-5")
    return inputs, calendar, closes, dates

def sensitivity():
    for change in (-20,-10,0,10,20):
        relative = 1 + D(change)/100
        for name,(fixed,haircut) in COSTS.items():
            need = required(GOAL,relative,name)
            yield dict(change_in_ils_per_usd_pct=change,scenario=name,fixed_usd=fixed,haircut_pct=haircut*100,
                       budget_coverage_pct=rounded(100*outbound(GOAL,relative,name)/GOAL),gross_usd_needed=need,
                       pct_of_40000_usd=rounded(100*need/BASE))

def period(series, start, finish):
    part = series[start:finish]
    matching = [r for r in part if r["ils_change"] is not None]
    worst = min(matching,key=lambda r:r["ils_change"],default=None)
    return dict(num_months=len(part),priced_changes=len(matching),
                usd_gain=numeric(part[-1]["usd_end"]-part[0]["usd_start"]),
                ils_gain=numeric(delta(part[-1]["ils_end"],part[0]["ils_start"])),
                usd_losses=sum(r["usd_change"]<0 for r in part),
                ils_losses=sum(r["ils_change"]<0 for r in matching),
                usd_4000_months=sum(r["usd_change"]>=GOAL for r in part),
                ils_goal_months=sum(r["ils_met"] for r in matching),
                usd_up_ils_down=sum(r["usd_change"]>0>r["ils_change"] for r in matching),
                usd_down_ils_up=sum(r["usd_change"]<0<r["ils_change"] for r in matching),
                worst_ils_month=worst["month"] if worst else None,
                worst_ils_change=numeric(worst["ils_change"]) if worst else None)

def retained(key,path,closes,rates,budget):
    source,strategy,cost,start,mode=key
    identity = dict(study=source,strategy=strategy,cost=cost)
    months = []
    for row,prev,stamp in zip(path,closes[:-1],closes[1:],strict=True):
        assert row["month"]==stamp[:7] and D(row["paid"])==0
        a,b = D(row["opening"]),D(row["closing"])
        x,y = outbound(a,rates[prev],"none"),outbound(b,rates[stamp],"none")
        move=delta(y,x)
        months.append(dict(**identity,month=row["month"],date=stamp,usd_start=a,usd_end=b,usd_change=b-a,
                           ils_start=x,ils_end=y,ils_change=move,ils_met=None if move is None else int(move>=budget)))
    end=months[-1]["usd_end"]
    local=months[-1]["ils_end"]
    opening=months[0]["ils_start"]
    static=end*rates[BEGIN]
    summary=dict(**identity,usd_end=numeric(end),ils_end=numeric(local),ils_unchanged_rate=numeric(static),
                 ils_currency_effect=numeric(local-static),usd_total_pct=rounded(100*(end/BASE-1)),
                 ils_total_pct=rounded(100*(local/opening-1)),
                 usd_cagr_pct=rounded(100*((end/BASE)**(D(12)/len(path))-1)),
                 ils_cagr_pct=rounded(100*((local/opening)**(D(12)/len(path))-1)),
                 ils_end_one_example_transfer=numeric(outbound(end,rates[END],"example")),
                 ils_end_one_high_transfer=numeric(outbound(end,rates[END],"high")),
                 **period(months,0,len(path)))
    slices = [dict(**identity,window=name,first=months[a]["month"],last=months[b-1]["month"],**period(months,a,b))
              for name,a,b in (("first_year",0,12),("remaining",12,126),("from_2021",60,126),("last_year",114,126))]
    return summary,slices,[{k:numeric(v) if isinstance(v,D) else v for k,v in row.items()} for row in months]

def payouts(key,path,calendar,closes,rates,budget):
    source,strategy,cost,start,mode=key
    identity=dict(study=source,strategy=strategy,cost=cost,start=start)
    positive=[r for r in path if D(r["paid"])>0]
    begin=positive[0] if positive else None
    prior=closes[MONTHS.index(begin["month"])] if positive else None
    allocation=D(begin["opening"]) if begin else None
    pre_value=outbound(allocation,rates[prior],"none") if positive else None
    end=D(path[-1]["closing"])
    terminal=end*rates[END]
    total=sum((D(r["paid"]) for r in path),D(0))
    start_date=closes[MONTHS.index(start)]
    rows_out, totals=[],[]
    for delay in (0,1):
        for fee in COSTS:
            obs=[]
            for row in positive:
                amount=D(row["paid"])
                stamp=calendar[row["month"]][3+delay]
                assert (stamp == row["pay_date"]) if delay==0 else (stamp>row["pay_date"])
                rate=rates[stamp]
                nominal=outbound(amount,rate,"none")
                net=outbound(amount,rate,fee)
                requirement=required(budget,rate,fee)
                rec=dict(**identity,delay_sessions=delay,transfer=fee,pay_date=row["pay_date"],
                         reference_date=stamp,paid_usd=amount,nominal_ils=nominal,net_ils=net,
                         target_met=None if net is None else int(net>=budget),
                         gross_usd_needed=requirement,uncovered_ils=None if net is None else max(D(0),budget-net))
                obs.append(rec)
                rows_out.append({k:numeric(v) if isinstance(v,D) else v for k,v in rec.items()})
            valid=[r for r in obs if r["net_ils"] is not None]
            nominal_total=sum((r["nominal_ils"] for r in valid),D(0))
            converted=sum((r["net_ils"] for r in valid),D(0))
            paid_priced=sum((r["paid_usd"] for r in valid),D(0))
            complete=len(valid)==len(obs)
            min_row=min(valid,key=lambda r:r["net_ils"],default=None)
            max_row=max(valid,key=lambda r:r["net_ils"],default=None)
            totals.append(dict(**identity,delay_sessions=delay,transfer=fee,num_months=len(path),
                eligible=sum(int(r["eligible"]) for r in path),first_payment=begin["pay_date"] if begin else None,
                pre_payment_mark_date=prior,pre_payment_mark_usd=numeric(allocation),pre_payment_mark_ils=numeric(pre_value),
                usd_remaining=numeric(end),ils_remaining_mark=numeric(terminal),
                full_usd=sum(D(r["paid"])==GOAL for r in positive),partial_usd=sum(D(r["paid"])<GOAL for r in positive),
                zero_months=len(path)-len(positive),usd_paid=numeric(total),priced=len(valid),missing=len(obs)-len(valid),
                ils_goal_count=sum(r["target_met"] for r in valid),
                ils_nominal_subtotal=numeric(nominal_total),ils_net_subtotal=numeric(converted),
                ils_fee_effect=numeric(nominal_total-converted),
                ils_positive_payment_shortfalls=numeric(sum((r["uncovered_ils"] for r in valid),D(0))),
                using_end_instead_of_dated_nominal_error_ils=numeric(paid_priced*rates[END]-nominal_total),
                min_net_ils=numeric(min_row["net_ils"]) if min_row else None,
                min_net_date=min_row["reference_date"] if min_row else None,
                max_net_ils=numeric(max_row["net_ils"]) if max_row else None,
                max_net_date=max_row["reference_date"] if max_row else None,
                min_gross_usd_needed=numeric(min((r["gross_usd_needed"] for r in valid),default=None)),
                max_gross_usd_needed=numeric(max((r["gross_usd_needed"] for r in valid),default=None)),
                since_payment_usd_account_change=numeric(delta(end,allocation)),
                since_payment_ils_account_change=numeric(delta(terminal,pre_value)),
                since_payment_ils_gain_incl_paid=numeric(terminal-pre_value+converted) if complete and pre_value is not None else None,
                lifetime_usd_gain_incl_paid=numeric(end-BASE+total),
                lifetime_ils_gain_incl_paid=numeric(terminal-BASE*rates[start_date]+converted) if complete and rates[start_date] else None))
    return totals,rows_out

def as_csv(table):
    f=io.StringIO(newline="")
    w=csv.DictWriter(f,fieldnames=list(table[0]),lineterminator="\n")
    w.writeheader()
    w.writerows(table)
    return f.getvalue().encode("utf-8")

def execute():
    setup()
    inputs,calendar,closes,dates=read_history()
    rates=rates_for(dates)
    outputs={"Sensitivity.csv":as_csv(list(sensitivity())),
             "Derived.csv":as_csv([dict(date=t,ils_per_usd=rates[t]) for t in sorted(dates)])}
    result=dict(task="PIP-268",source="European Central Bank. Cross rates, hypothetical costs and growth calculated by Pip.",
                opening=BEGIN,closing=END,months=126,new_trades=0,matched_closing_marks=sum(rates[d]!=None for d in closes[1:]),
                missing_closing_marks=[d for d in closes[1:] if rates[d] is None],
                missing_dated_comparisons=sorted(d for d in dates if rates[d] is None),
                assumptions="Held dollars. Nominal target. No inflation, tax, account eligibility, actual quote or settlement inferred.")
    if rates[BEGIN] and rates[END]:
        initial,final=rates[BEGIN],rates[END]
        target=(GOAL*initial).quantize(D(".01"),rounding=ROUND_HALF_UP)
        held,periods,marks,transfers,receipts=[],[],[],[],[]
        for key,history in inputs.items():
            if key[-1]=="retain":
                main,windows,trail=retained(key,history,closes,rates,target)
                held.append(main)
                periods.extend(windows)
                marks.extend(trail)
            else:
                stats,payments=payouts(key,history,calendar,closes,rates,target)
                transfers.extend(stats)
                receipts.extend(payments)
        for name,table in (("Retained",held),("Periods",periods),("Marks",marks),("Remittances",transfers),("Payments",receipts)):
            outputs[name+".csv"]=as_csv(table)
        result.update(initial_ils_per_usd=rounded(initial,10),final_ils_per_usd=rounded(final,10),
                      cross_change_pct=rounded(100*(final/initial-1)),nominal_goal_ils=numeric(target),
                      initial_ils=numeric(initial*BASE),end_4000_ils=numeric(final*GOAL),
                      end_example_4000_ils=numeric(outbound(GOAL,final,"example")),
                      end_example_usd_needed=numeric(required(target,final,"example")),
                      retained=[{k:r[k] for k in ("strategy","usd_end","ils_end","ils_currency_effect","usd_cagr_pct","ils_cagr_pct","usd_4000_months","ils_goal_months","priced_changes","usd_up_ils_down","usd_down_ils_up")} for r in held if r["cost"]=="standard"],
                      delayed_2016_standard_next_session=[{k:r[k] for k in ("transfer","full_usd","zero_months","priced","missing","ils_goal_count","ils_net_subtotal","min_net_ils","max_net_ils","min_gross_usd_needed","max_gross_usd_needed","usd_remaining","ils_remaining_mark","since_payment_ils_account_change")} for r in transfers if r["cost"]=="standard" and r["start"]=="2016-01" and r["delay_sessions"]==1])
    else:
        result.update(issue="Missing opening or closing, use fee sensitivity only.")
    outputs["Summary.json"]=(json.dumps(result,indent=2)+"\n").encode()
    for name,data in outputs.items():
        out=HERE/name
        if out.exists():
            assert out.read_bytes()==data,name
        else:
            out.write_bytes(data)
    receipt=dict(lock=digest((HERE/"Lock.json").read_bytes()),sha256={k:digest(v) for k,v in outputs.items()})
    ticket=HERE/"Receipt.json"
    if ticket.exists():
        saved=json.loads(ticket.read_text())
        saved.pop("utc")
        assert saved==receipt
    else:
        ticket.write_text(json.dumps(dict(utc=datetime.now(UTC).isoformat(),**receipt),indent=2)+"\n",encoding="utf-8")
    print(outputs["Summary.json"].decode())

if __name__=="__main__":
    execute()
