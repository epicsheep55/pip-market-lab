"""PIP-301. Offline test of a single prior day's influence."""
import csv
import hashlib
import io
import itertools
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

D = Path(__file__).resolve().parent
LAB = D.parent
SRC = LAB / "teams/company_only"
ROOT = "8d39af24c81bd74996b43ba796479ec9bbb10004693d4506af79439290219c8a"
TURNS = ("turn1", "turn2", "turn3", "turn4")
RULES = ("original", "screen", "dilute", *TURNS, "qqq", "cash")


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(p):
    check(p.is_relative_to(LAB) and p.resolve() == p, "source")
    return hashlib.sha256(p.read_bytes()).hexdigest()


def save(name, data):
    p = D / name
    check(p.parent == D and p.resolve() == p, "destination")
    if p.suffix == ".csv":
        buf = io.StringIO()
        out = csv.DictWriter(buf, fieldnames=list(data[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(data)
        raw = buf.getvalue().encode("ascii")
    else:
        raw = (json.dumps(data, sort_keys=True, indent=2, allow_nan=False)+"\n").encode("ascii")
    if not p.exists():
        with p.open("xb") as stream:
            stream.write(raw)
    check(p.read_bytes() == raw, name+" changed")
    return digest(p)


def parent():
    handoff = SRC / "Handoff.json"
    check(digest(handoff) == ROOT, "archive")
    pinned = json.loads(handoff.read_bytes())["files"]
    for name in ("study.py", "results/Accounts.csv", "results/Signals.csv", "Seal.json"):
        check(digest(SRC/name) == pinned[name], "prior "+name)
    sys.path.insert(0, str(SRC))
    import study
    check(Path(study.__file__).resolve() == SRC/"study.py", "reader")
    pinned = study.pins()
    return study, dict(pinned, **{p.relative_to(LAB).as_posix(): digest(p) for p in (
        handoff, D/"test.py", D/"Plan.md", LAB/"teams/next_decision/Review.md")})


def weights(five,mask):
    check(len(five)==len(mask)==len(set(five))==5, "five")
    n=sum(mask)
    out={"original":dict.fromkeys(five,.2),"dilute":dict.fromkeys(five,n/25.) if n else {},
         "qqq":{"QQQ":1.},"cash":{}}
    for shift,name in enumerate(("screen",*TURNS)):
        out[name]={five[(i+shift)%5]:.2 for i,keep in enumerate(mask) if keep}
    return out


def survival(annual,s,best,sixth):
    revised=annual[s]/best
    beats=(-revised,s)<(-annual[sixth],sixth)
    after=1+sum((-annual[r],r)<(-revised,s) for r in annual if r!=s)
    check(beats==(after<=5),"boundary")
    return int(beats),after


def largest(days,s):
    prev=Fraction(days[0][1][s])
    best,stamp=Fraction(1),""
    for day,row in days[1:]:
        price=Fraction(row[s])
        step=price/prev
        if step>best:
            best,stamp=step,day
        prev=price
    return best,stamp


def tests():
    cases=0
    for mask in itertools.product((0,1),repeat=5):
        w=weights("ABCDE",mask)
        for name in ("screen","dilute",*TURNS):
            check(abs(sum(w[name].values())-sum(mask)/5)<1.e-10,"budget")
            if name!="dilute":
                check(len(w[name])==sum(mask),"slots")
        for s in "ABCDE":
            check(abs(sum(w[n].get(s,0) for n in ("screen", *TURNS))/5-w["dilute"].get(s,0))<1.e-10,"rotations")
    for vals in itertools.product((1,2,3),repeat=6):
        marks=dict(zip("ABCDEF",map(Fraction,vals)))
        names=sorted(marks,key=lambda s:(-marks[s],s))
        for s in names[:5]:
            for jump in (Fraction(1),Fraction(3,2),Fraction(3)):
                result,k=survival(marks,s,jump,names[5])
                new={**marks,s:marks[s]/jump}
                rerank=sorted(new,key=lambda x:(-new[x],x))
                check(result==(s in rerank[:5]) and rerank[k-1]==s,"rank")
                cases+=1
    for y,c in (((4.,2.,1.),(1,"")),((3.,6.,12.),(2,"1")),((4.,6.,15.),(Fraction(5,2),"2"))):
        check(largest([(str(i),dict(A=v)) for i,v in enumerate(y)],"A")==c,"best")
    return dict(reranks=cases,slots=32,ties_and_decreases=3)


def plans(pr,names,spans):
    signal=[]
    schedule={name:{} for name in RULES}
    old={int(r["year"]):r for r in pr.readcsv(SRC/"results/Signals.csv") if r["group"]=="all"}
    for k in range(13,len(spans),12):
        year=int(spans[k][0][0][:4])
        history=spans[k-13:k]
        eligible,meta=pr.order(history,names)
        days=[history[0][-1]]+[x for month in history[1:] for x in month]
        check(days[-1][0]<spans[k][0][0] and meta["signal"]==days[-1][0],"lookahead")
        annual={s:Fraction(days[-1][1][s])/Fraction(days[0][1][s]) for s in eligible}
        rank=sorted(annual,key=lambda s:(-annual[s],s))
        check(rank==eligible and "+".join(rank[:5])==old[year]["top"],"source ranking")
        survivors=[]
        for j,s in enumerate(rank[:5],1):
            best,date=largest(days,s)
            keep,after=survival(annual,s,best,rank[5])
            survivors.append(keep)
            signal.append(dict(year=year,ticker=s,rank=j,sixth=rank[5],best_day=date,rank_after=after,keep=keep))
        for rule,target in weights(rank[:5],survivors).items():
            schedule[rule][year]=target
    check(len(signal)==55,"calendar")
    return signal,schedule


def instrument(pr):
    class Account(pr.Book):
        def capture(self,day):
            if day != self.disposal:
                self.changes[day] = (dict(self.positions),self.cash+self.pending)

        def sell(self,day,p,qty):
            super().sell(day,p,qty)
            self.capture(day)

        def buy(self,prior,target,day,p):
            super().buy(prior,target,day,p)
            self.capture(day)

        def month(self,prior,block,target,last):
            holding,reserve=self.positions.copy(),self.cash+self.pending
            self.changes={}
            self.disposal=block[-1][0] if last else None
            row=super().month(prior,block,target,last)
            exposure=[]
            for day,p in block:
                if day in self.changes:
                    holding,reserve=self.changes[day]
                gross=math.fsum(q*p[s] for s,q in holding.items())
                exposure.append(gross/(gross+reserve))
            row.update(sessions=len(block),exposure=math.fsum(exposure)/len(block))
            check(-1.e-10<=row["exposure"]<=1.+1.e-10,"exposure")
            return row
    # Only this isolated process sees the instrumented reader.
    pr.Book=Account


def baseline(pr,accounts):
    existing={(r["strategy"],r["cost"],r["start"],int(r["months"])):r for r in pr.readcsv(SRC/"results/Accounts.csv")}
    n=0
    for r in accounts:
        if r["strategy"] in ("original","qqq","cash"):
            rule="drift" if r["strategy"]=="original" else r["strategy"]
            b=existing[rule,r["cost"],r["start"],r["months"]]
            for f in b:
                if f!="strategy":
                    check(str(r[f])==b[f], "baseline "+f)
                    n+=1
    return n


def score(pr,seal):
    names,spans,_=pr.history()
    signals,choices=plans(pr,names,spans)
    instrument(pr)
    accounts,monthly=[],[]
    for rule,cost,(idx,n) in itertools.product(RULES,("standard","stress"),pr.INDICES):
        a,m,_=pr.run(spans,rule,choices[rule],cost,idx,n)
        a["exposure"]=math.fsum(x["exposure"]*x["sessions"] for x in m)/sum(x["sessions"] for x in m)
        accounts.append(a)
        if n==126:
            monthly.extend(m)
    checks=baseline(pr,accounts)
    s={(r["strategy"],r["cost"],r["months"]):r for r in accounts if r["months"] in (60,66)}
    comparisons=[]
    for cost,n in itertools.product(("standard","stress"),(60,66)):
        values={k:s[k,cost,n]["cash"] for k in RULES}
        average=math.fsum(values[k] for k in TURNS)/4
        comparisons.append(dict(cost=cost,months=n,screen=values["screen"],dilute=values["dilute"],mean_turns=average,
                          pass_both=values["screen"]>max(values["dilute"],average)))
    report=dict(seal=seal,baseline_checks=checks,counts=[len(x) for x in (signals,accounts,monthly)],
                retain_for_research=all(r["pass_both"] for r in comparisons),comparisons=comparisons,
                signals=save("Signals.csv",signals),accounts=save("Accounts.csv",accounts),months=save("Months.csv",monthly))
    print(save("Result.json",report))
    print(json.dumps(comparisons),report["counts"],checks)


def main():
    check(sys.version_info[:2]==(3,12),"Python 3.12")
    pr,files=parent()
    limits=dict(files=files,synthetic=tests(),trials=len(RULES)*2*len(pr.INDICES))
    if sys.argv[1:]==["seal"]:
        print(save("Seal.json",limits),limits["synthetic"],limits["trials"])
    elif len(sys.argv)==3 and sys.argv[1]=="run":
        check(digest(D/"Seal.json")==sys.argv[2] and json.loads((D/"Seal.json").read_bytes())==limits,"sealed plan")
        score(pr,sys.argv[2])
    else:
        raise ValueError("seal or run HASH")


if __name__=="__main__":
    main()
