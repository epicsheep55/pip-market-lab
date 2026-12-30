"""Independent checks of the economic test before spending begins."""
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from rebuild import (archive, load, dump, sha, now)
from ledger import (D, ONE, START, TARGET, CHARGES, GROUPS, mid, form_series, prod)

def refit(gross,horizon,cost):
    fee, drag = CHARGES[cost]
    return START * gross * (ONE-drag)**horizon * (ONE-fee)/(ONE+fee)

def drifting(rows):
    # No rebalancing. Calculate one terminal payoff per originally equal holding.
    return sum(prod((ONE + ret/100 for ret in column),start=ONE)
               for column in zip(*rows,strict=True))/32

def aggregate(series):
    return {k:dict(n=len(vals),median=mid(vals),below=sum(v<START for v in vals),
                   hits=sum(v>=START+TARGET*horizon for v in vals))
            for (k,horizon),vals in series.items()}

def win(x, y):
    assert len(x)==len(y)
    return dict(n=len(x),higher=sum(a>b for a,b in zip(x,y,strict=True)),
                median_value=mid(x),median_other=mid(y))

def collect(raw):
    strategies = list(GROUPS) + ["drift"]
    prepared = {s:form_series(raw,"both",s) for s in GROUPS}
    pairs = {(z,s):form_series(raw,z,s) for z in ["small","big"] for s in ["value","growth"]}
    records, comparisons, signs, sizes = {}, {}, {}, {}
    for horizon in [12,16,120,126,180,240]:
        starts = {ym//100:i for i,ym in enumerate(raw["months"]) if
                  ym%100==1 and i+horizon<=len(raw["months"]) and
                  None not in raw["returns"][i:i+horizon]}
        by_start = {y:{**{s:prod(series[i:i+horizon],start=ONE) for s,series in prepared.items()},
                       "drift":drifting(raw["returns"][i:i+horizon])}
                    for y,i in starts.items()}
        eras = {"all":list(starts),"later":[y for y in starts if y>=2000]}
        if horizon==126:
            eras["matched2016"]=[2016] if 2016 in starts else []
        for era,years in eras.items():
            if not years:
                continue
            for s in strategies:
                for charge in CHARGES:
                    key = f"{horizon}/{era}/{s}/{charge}"
                    records[key,horizon] = [refit(by_start[y][s],horizon,charge) for y in years]
            if horizon!=180:
                continue
            for own,other in [("base","base"),("stress","stress"),("stress","base")]:
                for s in ("growth","weak","mix"):
                    a = records[f"{horizon}/{era}/value/{own}",horizon]
                    b = records[f"{horizon}/{era}/{s}/{other}",horizon]
                    comparisons[f"{era}/{own}/{s}/{other}"]=win(a,b)
            contrasts=[]
            for y in years:
                g=by_start[y]
                ratio=(g["value"]*g["cheapGrowthWeak"])/(g["growth"]*g["weak"])
                contrasts.append(ratio.ln())
            signs[era]=dict(n=len(years),median=mid(contrasts),positive=sum(v>0 for v in contrasts))
            for z in ("small","big"):
                a,b = [[prod(pairs[z,s][starts[y]:starts[y]+horizon],start=ONE) for y in years]
                       for s in ("value","growth")]
                sizes[f"{era}/{z}"] = win(a,b)
    return dict(gains=aggregate(records),comparisons=comparisons,interaction=signs,
                same_size_gross_multiples=sizes)

def tests():
    rows=[[D(100)]*16+[D(-50)]*16,[D(-50)]*16+[D(100)]*16]
    assert drifting(rows)==ONE
    assert prod(sum((ONE+r/100 for r in row),start=D(0))/32 for row in rows)==D("1.5625")
    assert refit(D(1),180,"stress") < refit(D(1),180,"base") < START
    assert win([D(4),D(2)],[D(3),D(2)])["higher"]==1

if __name__=="__main__":
    assert __debug__ and sys.version_info[:2]==(3,12)
    tests()
    if sys.argv[1]=="test":
        print("Synthetic checks passed")
    else:
        for file in ["Seal.json","GainsSeal.json"]:
            seal=load(file)
            assert all(sha((HERE/f).read_bytes())==h for f,h in seal["files"].items())
        if sys.argv[1]=="check":
            assert load("GainsReceipt.json")["result"]==sha((HERE/"Gains.json").read_bytes())
            print("Precommit, inputs and gains output fingerprints checked")
        else:
            start=now()
            raw,facts=archive(Path(sys.argv[1]))
            result=collect(raw)
            dump("Gains.json",result)
            if not (HERE/"GainsReceipt.json").exists():
                dump("GainsReceipt.json",dict(start=start,end=now(),source=facts["zip_sha256"],
                                             result=sha((HERE/"Gains.json").read_bytes())))
            print("Checked",len(result["gains"]),"reinvestment cases")
