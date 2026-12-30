"""Additional hypotheses and source-conflict sensitivity, computed separately."""
from reproduce import D, Q, K, L, R, P, H, BASE, UNIVERSE, winner, simulate, fiscal, avg, native
from hashlib import sha256
import json

records = [line.split() for line in (BASE/"Signal.txt").read_text("ascii").splitlines()[1:]]
assert len(records)==16 and set(x[0] for x in records)==set(UNIVERSE)
signals = {s:Q(distribution) for s,_,_,distribution,sec in records if distribution not in {"-","absent"}}
ranking = sorted(signals,key=lambda s:(-signals[s],s))
assert len(ranking)==12 and ranking.index(winner)==3
groups = dict(highest=ranking[:1],top_three=ranking[:3],bottom_three=ranking[:-4:-1],
              rated=ranking,all=sorted(UNIVERSE))


def screen(names,bp):
    side=Q(bp,10000)
    start=K*(1-side)
    end1=avg(start*R[s][0] for s in names)*(1-side)
    end2=avg(start*R[s][0]*R[s][1] for s in names)*(1-side)
    test=simulate(side,names)
    marks=test["marks"]
    changes=[r-l for l,r in zip(marks,marks[1:])]
    best=changes.index(max(changes))+1
    h=avg(signals[s] for s in names) if all(s in signals for s in names) else None
    return dict(annual=fiscal(end1,end2),names=names,headline=h,
                naive_amount=K*h/100 if h is not None else None,
                mark_path=marks,changes=changes,
                high=D[marks.index(max(marks))],low=D[marks.index(min(marks))],
                best=[D[best],changes[best-1]],
                loss_counts=[sum(x<0 for x in changes[i:i+12]) for i in (0,12)],
                hit_counts=[sum(x>=P for x in changes[i:i+12]) for i in (0,12)],
                worst=test["full"]["worst"],drawdown=test["full"]["drawdown_pct"])


def conflict():
    s="NFLY"
    a,b = L[s][0],L[s][12]
    lo,hi=100*((b-H)/(a+H)-1),100*((b+H)/(a-H)-1)
    original=(R[s][0]-1)*100
    alt=Q("64.43")
    assert lo-Q(".005") <= original <= hi+Q(".005") < alt
    shift=K*Q(".999")**2/len(UNIVERSE)*(alt-original)/100
    return dict(source=original,alternate=alt,chart_bounds_pct=[lo,hi],
                year_one_change=shift,final_change=shift*R[s][1])


def delta_interval(name,t,bp):
    x=L[name]
    net=K*(1-Q(bp,10000))**2
    if t==1:
        return net*(x[1]-H)/(x[0]+H)-K, net*(x[1]+H)/(x[0]-H)-K
    diff=x[t]-x[t-1]
    changes=[net*(diff+j)/(x[0]+k) for j in [-1,1] for k in [-H,H]]
    return min(changes),max(changes)


def main():
    reports={}
    for bp in (0,10,50):
        reports[str(bp)]={label:screen(names,bp) for label,names in groups.items()}
    for label,r in reports["10"].items():
        print(label,native(r["annual"]),r["hit_counts"],r["loss_counts"])
    # Same original denominator for consecutive returns. This is tighter
    # than perturbing beginning and ending portfolio marks independently.
    ambiguous=[]
    for bp in (0,10,50):
        for name in UNIVERSE:
            for t in range(1,25):
                lo,hi=delta_interval(name,t,bp)
                for limit in (0,P):
                    if lo<=limit<=hi:
                        ambiguous.append([name,D[t],bp,limit,lo,hi])
    checks=dict(jpmo_june25_50bp=delta_interval("JPMO",D.index("2025-06-30"),50),
                uncertain_hold_months=ambiguous,nfly=conflict(),
                hashes={f:sha256((BASE/f).read_bytes()).hexdigest()
                        for f in ["screen.py","Signal.txt","reproduce.py","Filed.txt","FY24.txt"]})
    print(native(checks))
    (BASE/"Ranked.json").write_text(json.dumps(native(dict(scores=reports,checks=checks,
                    rated=ranking,missing=sorted(set(UNIVERSE)-set(ranking)))),indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
