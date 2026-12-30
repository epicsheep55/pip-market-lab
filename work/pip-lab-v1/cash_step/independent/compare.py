"""Post-score comparison. Never imports operator code or edits any prior output."""
import csv
import json
import sys
from collections import Counter
from datetime import date
from decimal import Decimal as D
from pathlib import Path

BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE))
import replay as own

def check_integrity():
    for receipt,root in (("../Receipt.json","../"),("../Freeze.json","../../")):
        for relative,expected in json.loads((BASE/receipt).read_bytes()).items():
            assert own.sha(root+relative)==expected,relative

def challenged_inputs():
    """Fault injection is in memory only and uses copies of table rows."""
    unmodified=own.read
    cases={}
    def run_bad(label,filename,change):
        def bad(name):
            rows=unmodified(name)
            if name==own.MONTH+filename:
                change(rows)
            return rows
        try:
            own.read=bad
            own.inputs()
        except AssertionError:
            cases[label]="rejected"
        else:
            raise AssertionError(label)
        finally:
            own.read=unmodified
    run_bad("absent monthly factor","Factors.csv",lambda rows:rows.pop(1))
    run_bad("duplicate distribution","Yields.csv",lambda rows:rows.append(rows[-1].copy()))
    run_bad("zero factor","Factors.csv",lambda rows:rows[1].update(price_factor="0"))
    def move(rows):
        for r in rows:
            if r["sale"]=="2016-12-30":
                r["settlement"]="2017-01-31"
    run_bad("sale arriving on purchase date or later","Settlement.csv",move)
    return cases

def compare():
    check_integrity()
    independent=json.loads((BASE/"Summary.json").read_bytes())
    other=json.loads((BASE/"../Results.json").read_bytes())
    benchmark={(r["cost"],r["omit"]):D(r["net"]) for r in own.read(own.MONTH+"Months.csv")
               if r["policy"]=="keep" and r["day"]=="2025-12-31"}
    counters=Counter()
    worst=D(0)
    def check_num(category,a,b,label):
        nonlocal worst
        x,y=D(a),D(b)
        assert abs(x-y)<D("0.000000001") and own.cents(x)==own.cents(y),(category,label,x,y)
        counters[category]+=1
        worst=max(worst,abs(x-y))
    def check_exact(category,a,b,label):
        assert a==b and type(a) is type(b),(category,label,a,b)
        counters[category]+=1
    def keyed(rows,when,operator=False):
        keys={(r["cost"],r["omit"],r["mode"] if operator else r["path"].lower(),
               r[when]):r for r in rows}
        assert len(keys)==len(rows)
        return keys
    monthly=keyed(own.read("Monthly.csv"),"day")
    months_other=keyed(own.read("../Months.csv"),"date",True)
    assert monthly.keys()==months_other.keys() and len(monthly)==1440
    transfers=keyed(own.read("Allocations.csv"),"allocation")
    steps_other=keyed(own.read("../Settlements.csv"),"decision",True)
    assert transfers.keys()==steps_other.keys() and len(transfers)==132
    prior={}
    for ident in sorted(monthly):
        a,b=monthly[ident],months_other[ident]
        when=date.fromisoformat(ident[-1])
        check_exact("monthly_calendar",int(b["year"]),when.year,ident)
        check_exact("monthly_calendar",int(b["month"]),when.month,ident)
        for p,q in (("liquidate","open_net"),("growth_cash","cash"),("awaiting_sale","pending"),
                    ("awaiting_dividend","claims"),("core","core"),("locked","protected"),
                    ("paid","bill"),("spent","spent"),("net","net"),("gain","gain"),("fee","fees")):
            check_num("monthly_usd",a[q],b[p],(ident,p))
        key=ident[:3]
        delta=D(a["dividends_paid"])-prior.get(key,D(0))
        prior[key]=D(a["dividends_paid"])
        check_num("monthly_usd",delta,b["dividend_paid"],(ident,"dividend_paid"))
    for ident in sorted(transfers):
        a,b=transfers[ident],steps_other[ident]
        check_exact("allocation_calendar",a["year"],b["year"],ident)
        for p,q in (("settled","realized"),("previous_unpaid","claims"),("transfer","transfer"),
                    ("core","core"),("locked","protected"),("growth","growth"),("out","transfers"),
                    ("spent","spent"),("net","net")):
            check_num("allocation_usd",a[q],b[p],(ident,p))
    assert len(other)==len(independent["accounts"])==12
    for k,v in independent["accounts"].items():
        omit,cost,path=k.split("/")
        q=other[f"{cost}/{omit}/{path.lower()}"]
        yearend,finish=v["year_end"],v["settled"]
        recovered=D(v["change_from_year5"])>=0
        expected={"active_settled":finish["growth"],"bill_goal":recovered and v["bills_paid"]==60
                  if path=="Spend" else None,"bills":v["bills_paid"],"completed":v["sales"],
                  "core_at_end":yearend["core"],"core_settled":finish["core"],
                  "cumulative_transfer":finish["transfers"],"dividends":60,"end":yearend["net"],
                  "fees":v["fees"],"first_miss":v["first_miss"],"first_transfer":v["first_transfer"],
                  "growth_goal":D(yearend["net"])>=520000 if path!="Spend" else None,
                  "locked_at_end":yearend["protected"],"paid":int(D(v["paid"])),
                  "protected_settled":finish["protected"],"recovered":recovered,
                  "saved":v["year5"],"settled_on":finish["day"],"spent_period_gain":v["spending_period_gain"],
                  "unreceived":finish["claims"]}
        if path=="Reinvest":
            expected["earlier"]=independent["same_close"][f"{omit}/{cost}"]
            new=D(monthly[cost,omit,"reinvest","2025-12-31"]["net"])
            expected["change_vs_earlier"]=own.cents(new-benchmark[cost,omit])
        for p,w in expected.items():
            check_exact("summary_fields",w,q[p],(k,p))
        for section,reader in (("months12","first12"),("months16","first16"),("full","all"),("later","last108")):
            s=v[reader]
            expected[section]={}
            for p,w in {"avg":"average_gain","drawdown_pct":"drawdown_pct","drawdown_to":"trough",
                        "end":"end","first_loss":"first_loss","hits":"hits","n":"months",
                        "negative":"negative","net_profit":"gain","positive":"positive",
                        "worst":"worst_loss_amount","worst_on":"worst_loss"}.items():
                val=s[w] if p!="drawdown_pct" else format(D(s[w]),".4f")
                check_exact("summary_fields",val,q[section][p],(k,section,p))
                expected[section][p]=val
        assert expected==q
    return {"monthly_rows":len(monthly),"allocation_rows":len(transfers),"accounts":len(other),
            "compared_nonkey_fields":dict(counters),"total":sum(counters.values()),
            "max_export_difference_usd":format(worst,"f"),"cent_mismatches":0,
            "historical_baseline_rows_separate":480,"fault_injections":challenged_inputs(),
            "independent_lock":own.sha("Lock.json"),"independent_outputs":own.sha("Calculation.json"),
            "operator_receipt":own.sha("../Receipt.json"),"comparator":own.sha("compare.py")}

if __name__=="__main__":
    assert sys.argv[1:] in ([],["record"])
    own.tests()
    result=own.asjson(compare())
    match=BASE/"Match.json"
    if sys.argv[1:]==["record"]:
        with match.open("xb") as f:
            f.write(result)
    assert match.read_bytes()==result
    print(result.decode())
