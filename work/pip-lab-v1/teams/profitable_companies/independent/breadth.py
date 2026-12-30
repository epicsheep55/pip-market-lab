"""Exploratory post-failure breadth challenge, pinned before scoring."""
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from ledger import CHARGES, mid, prod, ONE, evaluate
from gains import refit
from rebuild import archive, load, dump, sha, now, LABELS

def baskets(labels):
    low=[i for i,(_,bm,op) in enumerate(labels) if op>=3 and bm<=2]
    high=[i for i,(_,bm,op) in enumerate(labels) if op>=3 and bm>=3]
    for basket in (high,low):
        assert len(basket)==8 and sum(labels[i][0]=="big" for i in basket)==4
    assert not set(low).intersection(high)
    return high,low,list(range(32))
def run(raw):
    streams=[[ONE + sum(row[i] for i in cols)/(100*len(cols)) if row is not None else None
             for row in raw["returns"]] for cols in baskets(raw["labels"])]
    starts=[(m//100,i) for i,m in enumerate(raw["months"]) if m%100==1 and i+180<=len(raw["months"])
            and None not in raw["returns"][i:i+180]]
    recent=raw["months"].index(201601)
    assert raw["months"][recent+125]==202606 and None not in raw["returns"][recent:recent+126]
    out={}
    for cost in CHARGES:
        matched=refit(prod(streams[0][recent:recent+126]),126,cost)
        paths={}
        for year,i in starts:
            final=[refit(prod(s[i:i+180]),180,cost) for s in streams]
            saved=streams[0][i:i+120]
            spending=streams[0][i+120:i+180]
            account=evaluate(saved,spending,cost)[0]
            paths[year]=(*final,account.full,account.both)
        for era,threshold in [("all",0),("later",2000)]:
            valid=[values for year,values in paths.items() if year>=threshold]
            out[f"{era}/{cost}"]=dict(n=len(valid),median=mid(v[0] for v in valid),
                             ahead_growth=sum(v[0]>v[1] for v in valid),
                             ahead_mix=sum(v[0]>v[2] for v in valid),
                             full=sum(v[3] for v in valid),joint=sum(v[4] for v in valid),
                             matched=float(matched))
    return out
if __name__=="__main__":
    assert __debug__ and sys.version_info[:2]==(3,12)
    high,low,all_groups=baskets(LABELS)
    assert high==[10,11,14,15,26,27,30,31] and low==[2,3,6,7,18,19,22,23]
    if sys.argv[1]=="test":
        print("Breadth labels checked")
    else:
        for file in ["Seal.json","GainsSeal.json","BreadthSeal.json"]:
            seal=load(file)
            assert all(sha((HERE/f).read_bytes())==h for f,h in seal["files"].items())
        if sys.argv[1]=="check":
            assert load("BreadthReceipt.json")["result"]==sha((HERE/"Breadth.json").read_bytes())
            print("Breadth fingerprints checked")
        else:
            start=now()
            raw,facts=archive(Path(sys.argv[1]))
            result=run(raw)
            dump("Breadth.json",result)
            if not (HERE/"BreadthReceipt.json").exists():
                dump("BreadthReceipt.json",dict(start=start,end=now(),source=facts["zip_sha256"],
                                               result=sha((HERE/"Breadth.json").read_bytes())))
            print(result)
