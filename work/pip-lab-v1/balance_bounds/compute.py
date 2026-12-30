"""Summarize later simulation amounts, keeping censored paths unresolved."""
import csv, io, json, hashlib, sys, itertools, statistics
from pathlib import Path
from fractions import Fraction as F

HOME=Path(__file__).resolve().parent
LAB=HOME.parent
CASH=8000000
KEYS=["lower","standard","stress"]
H=lambda b:hashlib.sha256(b).hexdigest()


def check(ok):
    if not ok:raise ValueError("source or arithmetic mismatch")


def source(file,digest):
    p=LAB/file
    check(p.resolve()==p and p.is_relative_to(LAB))
    data=p.read_bytes()
    check(H(data)==digest)
    return data


def load(file,digest):
    return json.loads(source(file,digest))


def once(name,data):
    path=HOME/name
    check(path.resolve()==path)
    if not path.exists():
        with path.open("xb")as f:f.write(data)
    check(path.read_bytes()==data)
    return H(data)


def middles(ordered,missing):
    # The k-th combined element lies between the known elements at
    # ranks k-missing and k. Use zero-based ranks, with both bounds finite.
    n=len(ordered)+missing
    a,b=(n-1)//2,n//2
    check(0<=missing<=a<=b<len(ordered) and sorted(ordered)==ordered)
    return [F(ordered[a-d]+ordered[b-d],2) for d in (missing,0)]


def examples():
    checked=0
    for count in range(1,9):
        for missing in range(count):
            for known in (list(range(count)),[0]*count,sorted(x//2-1 for x in range(count))):
                limits=middles(known,missing)
                values=[statistics.median(known+list(extra)) for extra in itertools.combinations_with_replacement([-2,0,1,9],missing)]
                check(limits==[min(values),max(values)])
                checked+=len(values)
    return checked


def analyze():
    plan=load("run01/receipt.json","d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e")
    records=load("run01/outcomes.json",plan['digest'])
    published=load("round_verdict/Outcomes.json","82aab4c3f658daff6892b9744a990f7e2e4c497933e808ef6f11e49224877bf3")
    fees=load("teams/raceaudit/fees/receipt.json","ad8c409149af9002afebfb85cfaa695f459f558d1ec95166b96e51ff10573608")
    table=source("teams/raceaudit/fees/reconciliation.csv",fees["reconciliation_sha256"]).decode()
    entries=list(csv.DictReader(io.StringIO(table)))
    recs={r['case']:r for r in entries}
    check(len(recs)==len(entries)==len(records)==216)
    out={}
    for mode in KEYS:
        r=[v for v in records if v["scenario"]==mode and v["phase"]=="later"]
        p={(x['team'],x['rule']):x for x in published[mode]}
        check(len(p)==len(r)==len(set((a['group'],a['id']) for a in r))==24)
        done=[]
        for case in r:
            tag="{group}-{id:02}-{phase}-{scenario}".format(**case)
            aud=recs[tag]
            res=p[case["group"],case["id"]]
            net=case["net"]
            check(case["n"]==int(aud["n"])==res["trades"])
            check(net==res["after"] and (net is None)==(case["unresolved"]is not None)==(aud["reported_final"]==""))
            if net is None:continue
            check(net==int(aud["reported_final"])==case["closed_net"])
            hold=case["hold_sol"]
            if hold is not None:check(hold==int(aud['hold_sol']))
            w,f,n=case["wins"],case["flat"],case["n"]
            check(0<=w<=w+f<=n and n>=2)
            done.append(dict(key=tag,net=net,balance=CASH+net,sales=n,positive=w,flat=f,negative=n-w-f,
                       without_best=case['without_best'],hold_sol=hold))
        balances=sorted(t['balance']for t in done)
        missing=len(r)-len(done)
        bound=middles(balances,missing)
        ok=[v for v in done if v["sales"]>=100]
        earn=[t for t in done if t["net"]>0]
        ratios=[F(t['positive'],t['sales']) for t in done]
        profitable_and_losing=sum(t["positive"]>0 and t["negative"]>0 for t in done)
        def endpoints(x):
            return [(t['key'],t['positive'],t['sales'])for t in done if F(t['positive'],t['sales'])==x]
        out[mode]=dict(complete=len(done),missing=missing,median=statistics.median(balances),
                        minimum=balances[0],maximum=balances[-1],all_median_times_two=[int(q*2)for q in bound],
                        at_least_100=len(ok),ahead_at_100=sum(v['net']>0 for v in ok),ahead=len(earn),
                        ahead_less_best=sum(t['without_best']>0 for t in earn),
                        positive_and_negative=profitable_and_losing,min_fraction=endpoints(min(ratios)),
                        max_fraction=endpoints(max(ratios)),rows=sorted(done,key=lambda x:x['key']))
    return out


if __name__=="__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    runs=examples()
    results=analyze()
    print("synthetic",runs)
    for k,v in results.items():print(k,{c:x for c,x in v.items()if c!='rows'})
    artifact=dict(method=H(Path(__file__).read_bytes()),examples=runs,results=results)
    print("results",once('Checked.json',(json.dumps(artifact,sort_keys=True,indent=2)+'\n').encode()))
