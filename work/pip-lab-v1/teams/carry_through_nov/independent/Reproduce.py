"""PIP-130 reproduction via exact original-share equivalents, offline Python 3.12 -B."""
import csv, hashlib, json, sys
from pathlib import Path
from itertools import combinations
from fractions import Fraction as Q

HERE=Path(__file__).resolve().parent
P=HERE.parent
A=P.parent/"article_extension"
FILES=(HERE/"Plan.md", HERE/"Reproduce.py", P/"Plan.md", A/"Funds.csv", A/"Dividends.csv",
       P/"Marks.csv", P/"capital"/"Events.csv")
DATES=("2025-12-31","2026-01-30","2026-02-27","2026-03-31","2026-04-30","2026-05-29",
       "2026-06-30","2026-07-31","2026-08-31","2026-09-30","2026-10-30","2026-11-30")
DEC,JUN,NOV=DATES[0],DATES[6],DATES[-1]
SYMS=("SNDK","WDC","MU")
LAST=dict(zip(SYMS,map(Q,("89.83","321.63","690.46"))))
BASE=Q(40000)
THIRD=BASE/3

def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()

def read(f):
    with f.open(encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))

def display(v):
    if isinstance(v,Q):
        return float(round(v,2))
    if isinstance(v,dict):
        return {k:display(x) for k,x in v.items()}
    if isinstance(v,(tuple,list)):
        return [display(x) for x in v]
    return v

def quotes(rows):
    q={}
    for row in read(FILES[3]):
        d=row["session"]
        assert d in DATES[:7]
        for s in SYMS:
            p=round(Q(int(row[s+"_USD"]),int(row[s+"_units"])),2)
            assert q.setdefault((d,s),p)==p
    assert len(q)==21
    for row in rows:
        d,s=row["session"],row["ticker"]
        assert d in DATES[7:] and s in SYMS and (d,s) not in q
        if not row["close"].strip():
            continue
        price=Q(row["close"])
        assert price>0 and row["source"].strip()
        if d==NOV:
            assert price==LAST[s],"November nominal price conflict"
        q[d,s]=price
    return q

def events(rows):
    cash,splits={},[]
    for r in read(FILES[4])+rows:
        s,ex,pay,amt=r["ticker"],r["ex"],r["pay"],Q(r["amount"])
        ratio=Q(r.get("split","1"))
        assert s in SYMS
        if ex>NOV:
            continue
        if ratio!=1:
            assert amt==0
            splits.append((s,ex,ratio))
        else:
            assert amt>0 and pay>=ex
            assert cash.setdefault((s,ex),(pay,amt))==(pay,amt)
    assert splits==[("SNDK","2026-11-20",8)]
    assert {(s,ex):v for (s,ex),v in cash.items() if ex>JUN}=={
        ("MU","2026-07-06"):("2026-07-21",Q(".15")),
        ("WDC","2026-09-08"):("2026-09-17",Q(".15")),
        ("MU","2026-10-14"):("2026-10-29",Q(".15"))}
    return cash

def paid(cash,s,buy,d):
    return sum((a for (t,ex),(pay,a) in cash.items() if s==t and buy<ex<=pay<=d),Q(0))

def account(q,cash,buy,bps):
    rate=Q(bps,10000)
    cost=(THIRD-1)/(1+rate)
    assert cost>=25 and (Q(8,3)-1)/(1+rate)<25
    units={s:cost/q[buy,s] for s in SYMS}
    assert sum(units[s]*q[buy,s]*(1+rate)+1 for s in SYMS)==BASE
    marks,prev={buy:BASE},buy
    positions,path,changes={},{},{}
    for d in DATES[DATES.index(buy)+1:]:
        positions[d]={}
        for s in SYMS:
            if (d,s) not in q:
                continue
            # Express the later quote per original share. Never adjust quantity.
            gross=units[s]*q[d,s]*(8 if s=="SNDK" and d>="2026-11-20" else 1)
            credit=units[s]*paid(cash,s,buy,d)
            net=gross*(1-rate)-1+credit
            positions[d][s]=dict(net=net,pnl=net-THIRD,paid=credit,gross=gross)
        value=delta=credit=None
        if len(positions[d])==3:
            value=marks[d]=sum(x["net"] for x in positions[d].values())
            credit=sum(x["paid"] for x in positions[d].values())
            if prev in marks:
                delta=changes[d]=value-marks[prev]
        path[d]=dict(value=value,delta=delta,paid=credit)
        prev=d
    summary=dict(entry=buy,basis_points=bps,missing=[d for d in path if d not in marks],
                 months=path,final_positions=positions[NOV],priced_positions=len(positions[NOV]))
    if len(changes)==len(path):
        pairs=list(combinations(marks,2))
        top=max(marks,key=marks.get)
        a,b=max(pairs,key=lambda p:1-marks[p[1]]/marks[p[0]])
        u,v=max(pairs,key=lambda p:marks[p[0]]-marks[p[1]])
        worst=min(changes,key=changes.get)
        summary.update(peak_date=top,peak_usd=marks[top],giveback_usd=marks[top]-marks[NOV],
                       giveback_pct=100*(1-marks[NOV]/marks[top]),worst_month=worst,
                       worst_usd=changes[worst],losing_months=sum(x<0 for x in changes.values()),
                       months_ge_4000=sum(x>=4000 for x in changes.values()),
                       max_drawdown_pct=100*(1-marks[b]/marks[a]),max_drawdown_dates=[a,b],
                       max_drawdown_usd=marks[u]-marks[v],max_dollar_drop_dates=[u,v])
        assert sum(changes.values())==marks[NOV]-BASE
    if NOV in marks:
        target=4000*len(path)
        end=marks[NOV]
        summary.update(ending=end,gain=end-BASE,cash_paid=path[NOV]["paid"],
                       price_only=end-path[NOV]["paid"],gain_pct=100*(end/BASE-1),
                       target=target,margin=end-BASE-target,
                       idle_one={s:end-positions[NOV][s]["pnl"] for s in SYMS})
        # Independent endpoint identity using manually checked cumulative eligible cash.
        div={"SNDK":Q(0),"MU":Q(".45" if buy==DEC else ".30"),
             "WDC":Q(".425" if buy==DEC else ".15")}
        direct=sum(units[s]*(p*(1-rate)+div[s])-1 for s,p in
                   zip(SYMS,map(Q,("718.64","321.63","690.46"))))
        assert direct==end
        stock=positions[NOV]["SNDK"]["gross"]*(1-rate)
        summary["invalid_scenarios"]=dict(ignore_split_end=end-stock*Q(7,8),
                                           double_split_end=end+stock*7)
        if buy==DEC:
            since={}
            for s in SYMS:
                june,nov=positions[JUN][s],positions[NOV][s]
                delta=nov["net"]-june["net"]
                assert delta==(nov["gross"]-june["gross"])*(1-rate)+nov["paid"]-june["paid"]
                since[s]=delta
            assert sum(since.values())==end-marks[JUN]
            summary.update(change_from_june=since,change_since_june_usd=end-marks[JUN],
                           change_since_june_pct=100*(end/marks[JUN]-1))
            summary["invalid_scenarios"]["extra_june_sale_fee"]=sum(
                pos["gross"]*rate+1 for pos in positions[JUN].values())
    return summary

def challenge(q,cash,actions):
    assert paid(cash,"MU",DEC,"2026-01-30")==0
    assert paid(cash,"MU",DEC,"2026-03-31")==0
    assert paid(cash,"MU",DEC,"2026-04-15")==Q(".15")
    assert paid(cash,"MU",JUN,"2026-07-20")==0
    assert paid(cash,"MU",JUN,"2026-07-21")==Q(".15")
    assert paid(cash,"MU","2026-07-06","2026-07-21")==0
    fake=[dict(ticker="SNDK",session=NOV,close="718.64",source="test")]
    split=dict(ticker="SNDK",ex="2026-11-20",pay="",amount="0",split="8")
    for action in (lambda:quotes(fake),lambda:events(actions+[split])):
        try:
            action()
        except AssertionError:
            pass
        else:
            raise AssertionError("Incorrect split basis or duplicate action accepted")
    # Isolate each missing close in a disposable copy. Synthetic values never enter reports.
    complete=dict(q)
    for d in DATES[7:]:
        for s in SYMS:
            complete.setdefault((d,s),LAST[s] if d==NOV else complete[JUN,s])
    count=0
    for buy in (DEC,JUN):
        for bps in (5,20):
            for i,d in enumerate(DATES[7:],start=7):
                for s in SYMS:
                    bad=dict(complete)
                    del bad[d,s]
                    r=account(bad,cash,buy,bps)
                    assert r["months"][d]["value"] is None and "peak_date" not in r
                    assert r["months"][d]["delta"] is None
                    if d!=NOV:
                        assert r["months"][DATES[i+1]]["delta"] is None and "ending" in r
                    else:
                        assert "ending" not in r and r["priced_positions"]==2
                    count+=1
    return count

def main():
    if sys.version_info[:2]!=(3,12) or not __debug__:
        raise RuntimeError("Requires Python 3.12 with assertions enabled")
    assert sha(FILES[0])==json.loads((HERE/"Freeze.json").read_text(encoding="utf-8-sig"))["plan"].lower()
    actions=read(FILES[6])
    q,cash=quotes(read(FILES[5])),events(actions)
    count=challenge(q,cash,actions)
    accounts=[account(q,cash,buy,bps) for buy in (DEC,JUN) for bps in (5,20)]
    meta={f.relative_to(P.parent).as_posix():sha(f) for f in FILES}
    obj=dict(python=sys.version.split()[0],sha256=meta,missing_price_tests=count,
             notes="Invalid scenarios are counterexamples only. All sums are hypothetical.",
             accounts=display(accounts))
    (HERE/"Report.json").write_text(json.dumps(obj,indent=2)+"\n",encoding="utf-8")
    for r in obj["accounts"]:
        print({k:v for k,v in r.items() if k not in ("months",)})

if __name__=="__main__":
    main()
