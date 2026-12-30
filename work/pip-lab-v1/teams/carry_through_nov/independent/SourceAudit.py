"""Read the two copies of marks independently and replay verified quantities. Offline."""
import Reproduce as r
import json
from fractions import Fraction as Q

case=r.HERE/"Report.json"
other=r.P/"crosscheck"/"Marks.csv"
raw=r.P/"Funds.csv"
checks={x.relative_to(r.P).as_posix():r.sha(x) for x in (other,raw,case,r.HERE/"SourceAudit.py")}
q=r.quotes(r.read(r.FILES[5]))
outside=r.quotes(r.read(other))
cash=r.events(r.read(r.FILES[6]))
assert len(q)==len(outside)==36
maxdiff=Q(0)
for start in (r.DEC,r.JUN):
    for t in r.SYMS:
        for d in r.DATES[7:]:
            k=8 if t=="SNDK" and d==r.NOV else 1
            pp=100*k*abs(q[d,t]/q[start,t]-outside[d,t]/outside[start,t])
            maxdiff=max(maxdiff,pp)
            assert pp<=Q("0.25")
assert maxdiff==0
n=0
for row in r.read(raw):
    d=row["session"]
    for s in r.SYMS:
        count,value=int(row[s+"_units"]),int(row[s+"_USD"])
        assert abs(count*q[d,s]-value)<=Q("0.50")
        assert round(Q(value,count),2)==q[d,s]
        n+=1
assert n==12
saved=json.loads(case.read_text(encoding="utf-8"))
for account in saved["accounts"]:
    again=r.account(outside,cash,account["entry"],account["basis_points"])
    assert r.display(again)==account
audit=dict(sha256=checks,verified_fund_rows=n,late_price_pairs=15,
           max_absolute_return_gap_pp=float(maxdiff),accounts_reproduced=len(saved["accounts"]))
(r.HERE/"SourceAudit.json").write_text(json.dumps(audit,indent=2)+"\n",encoding="utf-8")
print(audit)
