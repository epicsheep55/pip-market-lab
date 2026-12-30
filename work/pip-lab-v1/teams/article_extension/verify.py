"""Verify saved outputs, independent dollar evidence and synthetic cases, offline."""
import csv
from decimal import Decimal as D
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote

base=Path(__file__).resolve().parent
def need(ok,label):
    if not ok:
        raise ValueError(label)

def bad(fn,*args):
    try:
        fn(*args)
    except (ArithmeticError,ValueError,KeyError):
        return
    raise ValueError("Fail-open: "+fn.__name__)

def altered(rows,num,**kwargs):
    mem = [dict(x) for x in rows]
    mem[num].update(kwargs)
    return mem

def negative_checks(s):
    p,l = s.datafile("Selection.csv"),s.datafile("Search.csv")
    for candidate in [p[:-1],p[::-1],altered(p,0,ticker="STX"),
                      [dict(x,publication_utc="2025-12-30T01:00:00Z") for x in p]]:
        bad(s.validate_selection,candidate,l)
    bad(s.validate_selection,p,altered(l,10,decision="ACCEPT"))
    f=s.datafile("Funds.csv")
    for wrong in [f[1:],altered(f,3,SNDK_units="0"),altered(f,2,session="2026-02-26"),
                  altered(f,8,MU_USD="22800555"),altered(f,7,SNDK_USD="424434")]:
        bad(s.fund_prices,wrong)
    d=s.datafile("Dividends.csv")
    calendar=s.market_data()
    for wrong in [d[1:],altered(d,2,pay="2026-03-01"),altered(d,1,ex_close="")]:
        bad(s.dividends,wrong,calendar)
    marks,_=s.fund_prices(f)
    events=s.dividends(d,calendar)
    del marks[s.EXIT,"SNDK"]
    bad(s.ticket,marks,events,"SNDK",D(".002"),"price",s.START,s.EXIT,D("100"))
    # Verify that cash stays out until paid and a purchase on the ex-date earns none.
    synthetic={(k,"MU"):D(10) for k in ("2026-03-01","2026-03-30","2026-03-31","2026-04-15")}
    held=s.ticket(synthetic,events,"MU",D(0),"paid","2026-03-01","2026-03-31",D(101))
    paid=s.ticket(synthetic,events,"MU",D(0),"paid","2026-03-01","2026-04-15",D(101))
    late=s.ticket(synthetic,events,"MU",D(0),"paid","2026-03-30","2026-04-15",D(101))
    need(held["pending_excluded"]==D("1.5") and held["paid"]==0 and held["ending"]==99,"Prepayment")
    need(paid["paid"]==D("1.5") and paid["ending"]==D("100.5") and late["paid"]==0,"Ex/pay")
    need(s.opening(D("26.05"),D(".002"))==25 and s.opening(D("26.049"),D(".002"))==0,"Ticket boundary")
    return dict(rejected_changes=14,timing_examples=3,minimum_examples=2)

def reconcile(s,lead):
    folder=base/"independent"
    checks=json.loads((folder/"Receipt.json").read_text(encoding="utf-8-sig"))
    for name,expected in checks["SHA256"].items():
        need(sha256((folder/name).read_bytes()).hexdigest()==expected,"Review changed "+name)
    for script in ("check.py","compare.py"):
        subprocess.run([sys.executable,"-B","-I","-S",str(folder/script)],check=True)
    review=json.loads((base/"independent"/"Check.json").read_text())
    matched=0
    def equal(a,b,where):
        nonlocal matched
        if isinstance(a,dict):
            for key in a:
                equal(a[key],b[key],where+"/"+key)
        else:
            need(a==b,where)
            matched+=1
    equal(review["index"],lead["index"],"index")
    for cost in s.RATES:
        for mode in s.METHODS:
            o=review["accounts"][cost][mode]
            row=next(x for x in s.datafile("Positions.csv") if x["cost"]==cost and x["method"]==mode and x["ticker"]=="SNDK")
            measured=dict(lead["accounts"][cost][mode],SNDK_profit_share_pct=s.as_money(D(row["gain_share_pct"])))
            equal(o,measured,cost+"/"+mode)
    need(matched==210, "Expected 204 dollar and 6 percentage fields")
    return matched

def files_ok(first_write=False):
    count=0
    for p in [base/x for x in ("Plan.md","Choice.md","Sources.md","README.md","independent/Review.md","wdc/README.md","VerificationNote.md")]:
        content=p.read_text(encoding="utf-8-sig")
        for h in re.findall(r'\]\(([^)]+)\)',content):
            if h.startswith(("https://","http://","#")):
                continue
            target=p.parent/unquote(h.split("#")[0])
            need(target.is_file() or (first_write and target==base/"Verification.json"),"Missing report link "+str(target))
            count+=1
    return count

def run():
    need(sys.version_info[:2]==(3,12) and __debug__,"Use Python 3.12 without optimization")
    spec=importlib.util.spec_from_file_location("research",base/"study.py")
    s=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s)
    result=s.replay()
    matches=reconcile(s,result)
    report=dict(python=list(sys.version_info[:2]),matched_fields=matches,tests=negative_checks(s),
                missing_primary_exits=result["missing_primary_exits"],links=files_ok(first_write=sys.argv[1:]==["--seal"]),
                SHA256={name:sha256((base/name).read_bytes()).hexdigest() for name in
                  ["verify.py","README.md","Receipt.json","independent/Receipt.json","VerificationNote.md","verification_first/verify.py"]})
    fn=base/"Verification.json"
    if sys.argv[1:]==["--seal"]:
        with fn.open("xb") as f:
            f.write(s.encode(report))
    need(fn.read_bytes()==s.encode(report),"Verification changed")
    need(files_ok()==report["links"],"Missing link after receipt seal")
    print("Verified 210 independent fields, 14 rejection cases and five timing or ticket examples.")
if __name__=="__main__":
    run()
