"""Score the predeclared fixed industry experiment. Outputs contain research summaries only."""
import csv
import json
import math
import statistics
import sys
from pathlib import Path
from model import ROOT, choose, month, january, simulate, read_local, stats, payment_stats, fingerprint

MED = statistics.median
FEES = (20,50,0)
RULES = ("adaptive","equal","hold")

def save_json(name, data):
    (ROOT / name).write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+"\n", encoding="utf-8")

def save_csv(name, rows):
    with (ROOT / name).open("w",encoding="utf-8",newline="") as f:
        out = csv.DictWriter(f,list(rows[0]))
        out.writeheader()
        out.writerows(rows)

def pre(d, k):
    return {k+"_"+str(name):v for name,v in d.items()}

def rounded(d):
    return {k:(round(v,10) if k.endswith(("cagr","drawdown","cash")) else round(v,2))
            if type(v) is float else v for k,v in d.items()}

def safe_median(seq):
    values = [q for q in seq if q is not None]
    return MED(values) if values else None

def compact(rows):
    successes = [r for r in rows if r["trigger_covered_60"]]
    def col(k):
        return [r[k] for r in rows]
    def count(k):
        return sum(bool(x) for x in col(k))
    def median(k):
        return safe_median(col(k))
    def paid(key):
        return sum(r[key+"_count"]==120 for r in rows)
    def retained(key):
        return sum(r[key+"_count"]==120 and r[key+"_retained"] for r in rows)
    return rounded(dict(
        starts=len(rows),
        terminal_median=median("ending"),terminal_minimum=min(col("ending")),
        terminal_maximum=max(col("ending")),
        median_cagr=median("cagr"),median_drawdown=median("max_drawdown"),
        worst_drawdown=min(col("max_drawdown")),
        worst_drawdown_start=min(rows,key=lambda r:r["max_drawdown"])["start"],
        median_months_4k=median("months_4k"),median_months_down=median("months_down"),
        median_monthly_net=median("average"),
        median_time_first_month=median("first_4k"),
        median_time_first_rolling=median("first_48k"),
        median_time_first_since_launch=median("first_since_launch"),
        hit_rolling=count("first_48k"), hit_since_launch=count("first_since_launch"),
        ended_above_4k_average=count("final_average_4k"),
        trigger_by_month_300=sum(x is not None and x<=300 for x in col("first_48k")),
        trigger_12_observed=sum(x is not None for x in col("trigger_covered_12")),
        immediate_12=count("trigger_covered_12"),
        immediate_60=count("trigger_covered_60"),
        immediate_60_retained=sum(r["trigger_earned_60"] for r in successes),
        median_earnings_during_60_success=safe_median(
            r["trigger_coverage_month_60"]-r["trigger_reference"]+240000 for r in successes),
        ever_60=sum(x>=60 for x in col("trigger_longest")),
        ever_120=sum(x>=120 for x in col("trigger_longest")),
        median_payouts_after_trigger=median("trigger_count"),
        median_balance_after_triggered_payments=median("trigger_terminal"),
        trigger_retained_to_end=count("trigger_retained"),
        median_balance_at_year_20=median("fixed_reference"),
        fixed_120=paid("fixed"),fixed_120_retained=retained("fixed"),
        fixed_120_and_40k=sum(r["fixed_count"]==120 and r["fixed_retained_40k"] for r in rows),
        fixed_median_payments=median("fixed_count"),fixed_median_terminal=median("fixed_terminal"),
        indexed_120=paid("indexed"),indexed_120_retained=retained("indexed"),
        indexed_median_payments=median("indexed_count"),indexed_median_terminal=median("indexed_terminal"),
        median_exits=median("full_sales"),minimum_exits=min(col("full_sales")),median_fraction_cash=median("mean_cash"),
        median_costs=median("model_costs"),
        erased_top_month_120=paid("erased"),erased_top_month_terminal_median=median("erased_ending"),
        excluded_best_industry_120=paid("excluded") if rows[0]["rule"]=="adaptive" else None,
        excluded_best_industry_terminal_median=median("excluded_ending")))

def short_summary(short, n):
    field = "m"+str(n)
    valid = [r for r in short if r[field+"_ending"] is not None]
    gains = [r[field+"_profit"] for r in valid]
    return rounded(dict(starts=len(valid),first_start=valid[0]["start"],last_start=valid[-1]["start"],
                        best_start=valid[gains.index(max(gains))]["start"],
                        median_gain=MED(gains),maximum_gain=max(gains),minimum_gain=min(gains),
                        losses=sum(g<0 for g in gains),hits=sum(r[field+"_final_average_4k"] for r in valid),
                        any_rolling=sum(r[field+"_first_48k"] is not None for r in valid),
                        worst_drawdown=min(r[field+"_max_drawdown"] for r in valid)))

def interval(s,a,b,base):
    values=s.wealth
    deltas=[values[j]-values[j-1] for j in range(a+1,b+1)]
    return rounded(dict(**base,from_month=month(january(2016)+a),
                        through_month=month(january(2016)+b-1),
                        months=b-a,opening=values[a],closing=values[b],
                        gain=values[b]-values[a],months_4k=sum(x>=4000 for x in deltas),
                        losses=sum(x<0 for x in deltas),worst_loss_or_smallest_gain=min(deltas)))

def run(path):
    source, meta = read_local(path)
    signals=[None]*13+[choose(source,t) for t in range(13,len(source))]
    omit={}
    results, year_rows, recent_years, recent_months, short, matched = [],[],[],[],[],[]
    for bps in FEES:
        for rule in RULES:
            c=bps/10000
            base=dict(cost_bps=bps,rule=rule)
            short_batch=[]
            full_batch=[]
            def account(n, mode="none", targets=signals, erased=None):
                return simulate(source,i,n,rule,c,targets,mode,erased)
            for start in range(1928,2026):
                i=january(start)
                n=min(len(source)-i,360)
                keep=account(n)
                # Each shorter horizon liquidates at that boundary, charging its own exit.
                early = {**base,"start":start}
                for horizon in (12,16,120):
                    block = stats(keep,horizon) if n>=horizon else dict.fromkeys(stats(keep,12))
                    early.update(pre(block,"m"+str(horizon)))
                short_batch.append(early)
                if start==2016:
                    current=stats(keep)
                    for k in range(0,n,12):
                        recent_years.append(interval(keep,k,min(n,k+12),base))
                    for k in range(n):
                        recent_months.append(interval(keep,k,k+1,base))
                if start>1996:
                    continue
                assert n==360
                comp=stats(keep)
                assert comp["first_48k"]==keep.first_signal
                triggered=account(n,"signal")
                fixed=account(n,"fixed")
                indexed=account(n,"inflation")
                assert fixed.wealth[:241]==indexed.wealth[:241]==keep.wealth[:241]
                through=keep.first_signal if keep.first_signal is not None else n
                assert triggered.wealth[:through+1]==keep.wealth[:through+1]
                if keep.first_signal is None:
                    assert sum(triggered.payouts)==0
                strongest=max(range(n),key=lambda j:keep.wealth[j+1]/keep.wealth[j])
                trimmed=account(n,erased=strongest)
                trimmed_pay=account(n,"fixed",erased=strongest)
                # On the alternate payout path only the same date's net investment return
                # is suppressed. Payouts due on that date are still deducted.
                if rule=="adaptive":
                    leader=max(range(12),key=lambda k:math.prod(1+r[k] for r in source[i:i+n]))
                    if leader not in omit:
                        omit[leader]=[None]*13+[choose(source,t,leader) for t in range(13,len(source))]
                    other=account(n,targets=omit[leader])
                    other_pay=account(n,"fixed",targets=omit[leader])
                sig=payment_stats(triggered,keep.first_signal)
                wait=payment_stats(fixed,240)
                index=payment_stats(indexed,240,True)
                row={**base,"start":start,**comp,
                     **pre(sig,"trigger"),**pre(wait,"fixed"),**pre(index,"indexed"),
                     "erased_month":month(i+strongest), "erased_ending":trimmed.wealth[-1],
                     "erased_count":sum(x>0 for x in trimmed_pay.payouts),
                     "excluded_ending":other.wealth[-1] if rule=="adaptive" else None,
                     "excluded_count":sum(x>0 for x in other_pay.payouts) if rule=="adaptive" else None}
                full_batch.append(row)
            row=dict(**base,one_year=short_summary(short_batch,12),
                     sixteen_months=short_summary(short_batch,16),ten_years=short_summary(short_batch,120),
                     thirty_years=compact(full_batch),recent_2016=rounded(current))
            row["eras"]={name:compact([x for x in full_batch if lo<=x["start"]<=hi])
                       for lo,hi,name in ((1928,1949,"1928-49"),(1950,1974,"1950-74"),(1975,1996,"1975-96"))}
            print(rule,bps,row["thirty_years"]["terminal_median"],row["thirty_years"]["fixed_120"],
                  row["thirty_years"]["immediate_60"],flush=True)
            results.append(row)
            year_rows.extend(full_batch)
            short.extend(short_batch)
        for peer in ("equal","hold"):
            a=[x for x in year_rows if x["rule"]=="adaptive" and x["cost_bps"]==bps]
            b=[x for x in year_rows if x["rule"]==peer and x["cost_bps"]==bps]
            pairs=list(zip(a,b,strict=True))
            assert all(l["start"]==r["start"] for l,r in pairs)
            matched.append(rounded(dict(cost_bps=bps,compared_with=peer,n=len(pairs),
                         adaptive_higher_terminal=sum(l["ending"]>r["ending"] for l,r in pairs),
                         adaptive_smaller_drawdown=sum(l["max_drawdown"]>r["max_drawdown"] for l,r in pairs),
                         adaptive_more_fixed_payments=sum(l["fixed_count"]>r["fixed_count"] for l,r in pairs),
                         adaptive_larger_terminal_median=MED(x["ending"] for x in a)>MED(x["ending"] for x in b),
                         adaptive_more_fixed_successes=sum(x["fixed_count"]==120 for x in a)>sum(x["fixed_count"]==120 for x in b),
                         median_terminal_difference=MED(l["ending"]-r["ending"] for l,r in pairs))))
    save_csv("Starts.csv",map_rows(year_rows))
    save_csv("Shorter.csv",map_rows(short))
    save_csv("RecentYears.csv",recent_years)
    save_csv("RecentMonths.csv",recent_months)
    save_csv("Separate.csv",map_rows([r for r in year_rows if r["start"] in (1928,1958,1988)]))
    save_json("Summary.json",dict(task="PIP-274",asset_class="non-investable historical US industry portfolios",
             data=meta, observations="Dependent rolling starts, not probabilities",
             dollars="Nominal USD after model trading charges, before tax",
             launch=40000,payment=4000,yearly_growth_target=48000,primary_months=360,
             first_start=1928,last_start=1996,distinct_return_months_primary=1176,
             zero_return_cash=dict(ending=40000,paid=0,first_48k=None,max_drawdown=0),
             comparison_pass=all(r["adaptive_larger_terminal_median"] and r["adaptive_more_fixed_successes"]
                                 for r in matched if r["cost_bps"]),matched=matched,results=results,
             protocols={p:fingerprint(ROOT/p) for p in ("Plan.md","Protocol.json","Source.json","model.py","study.py","test_model.py")}))
    save_json("Evidence.json",{p:fingerprint(ROOT/p) for p in ("Summary.json","Starts.csv","Shorter.csv",
                      "RecentYears.csv","RecentMonths.csv","Separate.csv")})

def map_rows(rows):
    return [rounded(r) for r in rows]

if __name__=="__main__":
    assert sys.version_info[:2]==(3,12)
    assert fingerprint(ROOT/"Plan.md")==json.loads((ROOT/"Protocol.json").read_text())["plan_sha256"]
    path=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/".private"/"12_Industry_Portfolios_CSV.zip"
    run(path)
