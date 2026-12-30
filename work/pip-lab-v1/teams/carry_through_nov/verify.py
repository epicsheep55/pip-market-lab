"""Offline evidence, reconstruction and independent agreement checks. No files written by default."""
from pathlib import Path
import json, sys, re
from urllib.parse import unquote
from study import (BASE,OLD,NAMES,DATES,RATES,D,need,show,digest,build,rows,
                   checked,actions,simulate,summary)

def rejected(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise ValueError("Failed to reject invalid input: "+fn.__name__)

def compare():
    independent=json.loads((BASE/"independent/Report.json").read_text("utf-8"),parse_float=D)
    audit=json.loads((BASE/"independent/SourceAudit.json").read_text("utf-8"))
    need(independent["missing_price_tests"]==60 and audit["verified_fund_rows"]==12 and
         audit["late_price_pairs"]==15 and audit["max_absolute_return_gap_pp"]==0,"Coverage")
    for source,prefix in ((independent,"../"),(audit,"")):
        for f,sha in source["sha256"].items():
            need(digest(prefix+f)==sha,f)
    keys={("standard" if x["basis_points"]==5 else "higher",
           "carry" if x["entry"]==DATES[0] else "fresh"):x for x in independent["accounts"]}
    need(len(keys)==4,"Cases")
    def account(r):
        return keys[r["cost"],r["case"]]
    for r in rows("Summary.csv"):
        a=account(r)
        for lead,other in (("ending","ending"),("gain","gain"),("over_target","margin"),("target","target"),
                ("losing","losing_months"),("above_4000","months_ge_4000"),("worst_change","worst_usd"),
                ("peak_net","peak_usd"),("giveback","giveback_usd"),("max_dd_usd","max_drawdown_usd"),
                ("paid_cash","cash_paid"),("price_only_end","price_only"),("max_dd_pct","max_drawdown_pct"),
                ("return_pct","gain_pct"),("giveback_pct","giveback_pct")):
            need(show(r[lead])==show(a[other]),str((r["cost"],r["case"],lead,a[other])))
        need(r["worst"]==a["worst_month"] and r["peak_date"]==a["peak_date"] and
             [r["max_dd_peak"],r["max_dd_low"]]==a["max_drawdown_dates"],"Drawdown")
    prior={(r["cost"],r["session"]):r for r in rows(OLD+"Months.csv") if r["method"]=="paid"}
    for r in rows("Months.csv"):
        sample=account(r)["months"][r["session"]]
        for k,alt in (("net","value"),("change","delta"),("cumulative_cash","paid")):
            need(show(r[k])==show(sample[alt]),r["session"]+k)
        if r["case"]=="carry" and r["session"]<=DATES[6]:
            original=prior[r["cost"],r["session"]]
            for k,alt in (("net","ending"),("change","gain"),("cumulative_cash","paid_cash"),
                          ("pending_excluded","unpaid_excluded"),*((t,t+"_net") for t in NAMES)):
                need(r[k]==original[alt],"Prior half mismatch "+k)
    for r in rows("Positions.csv"):
        a=account(r)
        x=a["final_positions"][r["ticker"]]
        for k,alt in (("cash","paid"),("net","net"),("gain","pnl"),("gross","gross")):
            need(show(r[k])==show(x[alt]),r["ticker"]+k)
        expected=a["change_from_june"][r["ticker"]] if r["case"]=="carry" else x["pnl"]
        need(show(r["latter_change"])==show(expected) and expected<0,"Latter change")
    for r in rows("Omissions.csv"):
        need(show(r["ending"])==show(account(r)["idle_one"][r["idle"]]),r["idle"])
    return dict(accounts=len(keys),monthly_marks=len(rows("Months.csv")),position_checks=len(rows("Positions.csv")),
                omission_checks=len(rows("Omissions.csv")),prior_months_matched=len(prior),
                independent_gap_tests=independent["missing_price_tests"])

def stress():
    lead,other=rows("Marks.csv"),rows("crosscheck/Marks.csv")
    later=rows("capital/Events.csv")
    ev=actions(later)
    rejected(actions,later[:-1])
    rejected(actions,later+[later[0]])
    rejected(actions,later[:-1]+[dict(later[-1],split="1")])
    rejected(actions,[dict(later[0],amount=".30")]+later[1:])
    rejected(checked,lead+[lead[0]],other)
    rejected(checked,lead[:-1]+[dict(lead[-1],session="2026-12-31")],other)
    rejected(checked,lead[:-1]+[dict(lead[-1],close="0")],other)
    p,gaps=checked(lead,other)
    need(len(p)==36 and not gaps,"Price coverage")
    scenarios=0
    for i,q in enumerate(other):
        d,t=q["session"],q["ticker"]
        for f in (other[:i]+other[i+1:],other[:i]+[dict(q,close=show(D(q["close"])*8))]+other[i+1:]):
            p,gaps=checked(lead,f)
            need(set(gaps)=={(d,t)},"Corroboration")
            for start in (0,6):
                for rate in RATES.values():
                    marks,changes,legs=simulate(p,ev,start,rate)
                    j=DATES.index(d)
                    need(legs[d,t]["net"] is None and marks[d] is None,"Missing leg")
                    need(sum(x is None for x in marks.values())==1,"Wrong suppression")
                    need({day for day,v in changes.items() if v is None}==set(DATES[j:j+2]),"Bridged")
                    s=summary(marks,changes)
                    need("max_dd_pct" not in s and bool(s["ending"])==(d!=DATES[-1]),"Compromised result")
                    scenarios+=1
    return dict(lead_gap_or_basis_tests=scenarios,malformed_inputs_rejected=7)

def verify():
    for name,raw in build().items():
        need((BASE/name).read_bytes()==raw,"Output drift "+name)
    for f in BASE.rglob("*.md"):
        for link in re.findall(r'\]\(([^)]+)\)',f.read_text("utf-8")):
            if link.startswith(("https://","http://","#")):
                continue
            need((f.parent/unquote(link.partition("#")[0])).exists(),str(f)+" "+link)
    result={**compare(),**stress()}
    result["sha256"]={f.relative_to(BASE).as_posix():digest(f)
        for f in sorted(BASE.rglob("*")) if f.is_file() and f!=BASE/"Receipt.json"}
    if sys.argv[1:]==["--receipt"]:
        (BASE/"Receipt.json").write_bytes((json.dumps(result,indent=2)+"\n").encode())
    else:
        need(result==json.loads((BASE/"Receipt.json").read_text("utf-8")),"Receipt mismatch")
    print({k:v for k,v in result.items() if k!="sha256"})

if __name__=="__main__":
    verify()
