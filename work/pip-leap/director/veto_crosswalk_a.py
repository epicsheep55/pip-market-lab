"""Offline aggregate cross-check. No row identifiers or primary records are used."""
from pathlib import Path
import json
import hashlib
from collections import Counter

ROOT=Path(__file__).resolve().parent.parent/'architecture'
APPROVED={
    "warmup/block-a.json": "305188406532b703eb1a8ab818153acedbab072ff02f3eb3a947587f642ae9a7",
    "vetoes/saved-a.json": "1c80d91566086c534e78c607c5c36429827bf50511424cd07d4444a8ee24b807",
    "route_review/period-a.json": "e5e3e3ac29d71a0051372daad01f3a8c3483d4b392138dd4a9caf497f44addbf"
}


def read(path):
    raw = (ROOT/path).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == APPROVED[path]
    return json.loads(raw)


def cnt(g,k):
    return g.get(k,{}).get("checks",0)


def run():
    a,b,c=map(read,APPROVED)
    assert a["issues"]==b["issues"]==dict(candidate_records=3078,duplicate=2)
    assert a["begin"]==b["begin"]==c["zone"][0]
    assert a["end"]==b["end"]==c["zone"][1]
    assert b["window_sha"]==APPROVED["warmup/block-a.json"]
    assert c["veto"]==APPROVED["vetoes/saved-a.json"]
    assert b["end"]-b["begin"]==38400
    m=a["stats"]["whole"]
    v=b["counts"]
    g=c["groups"]
    arm=g["counts"]
    tagged=g["macro"]
    assert v["macro"]==tagged["all"]
    n=m["reviews"]
    assert n==3076==c["total"]==cnt(arm["all"],"reviews")
    assert cnt(v["base"],"macro_no")==m["macro"]==n
    assert cnt(v["base"],"rug_no")+m["rug"]==n
    assert cnt(arm["all"],"rug")==cnt(v["roles"],"RUG_GUARD")==m["rug"]==864
    assert cnt(v["roles"],"LIQUIDITY_WARDEN")==44
    for k in ("reviews","rug","pair"):
        assert sum(cnt(p,k) for name,p in arm.items() if name!="all")==cnt(arm["all"],k)
    for name,p in arm.items():
        assert sum(q["checks"] for q in tagged[name].values())==cnt(p,"reviews")
    for key in v["macro"]:
        assert sum(cnt(rows,key) for name,rows in tagged.items() if name!="all")==cnt(v["macro"],key)
    skip=("skip_safety","skip_sale")
    skipped=sum(cnt(arm[k],"reviews") for k in skip)
    skipped_quote=sum(cnt(tagged[k],"quote") for k in skip)
    assert skipped==2211 and skipped_quote==2148
    assert sum(cnt(arm[k],"rug") for k in skip)==0
    broad=cnt(v["macro"],"quote")
    assert broad==2479
    remainder=broad-skipped_quote
    rest=("unsupported_entry","unsupported_exit","unknown","incomplete_entry")
    assert remainder==331==sum(cnt(arm[k],"reviews") for k in rest)
    assert all(cnt(arm[k],"rug")==cnt(arm[k],"reviews") for k in rest)
    priced=cnt(arm["complete"],"reviews")
    assert priced==210==cnt(v["macro"],"impact")+cnt(v["macro"],"round_trip")
    assert cnt(arm["impact_entry"],"reviews")==324
    adverse=cnt(arm["complete"],"rug")+cnt(arm["impact_entry"],"rug")
    assert adverse==533 and adverse+remainder==m["rug"]
    assert cnt(v["macro"],"migration")==skipped-skipped_quote
    # Counts by original number of YES votes. Assign three nonreported YES
    # and override the failed Risk Gate as a deliberately optimistic bound.
    original=Counter()
    rug_gate=Counter()
    for key,row in v["cross"].items():
        u,tag=key.split("_",1)
        assert tag in ("both_no","macro_no")
        original[int(u)] += row["checks"]
        rug_gate[int(u)+4+(tag=="both_no")] += row["checks"]
    assert sum(original.values())==n
    assert sum(k*t for k,t in original.items())==sum(x["checks"] for x in v["roles"].values())
    hist={k:Counter({int(s):e["checks"] for s,e in hist.items()}) for k,hist in g["ceiling"].items()}
    risk=Counter({k+4:z for k,z in original.items()})
    assert risk==hist["risk"]
    assert all(k in ("LIQUIDITY_WARDEN","MIGRATION","RUG_GUARD","VOLUME_ANALYST","WHALE_TRACKER")
               or e["checks"]==0 for k,e in v["roles"].items())
    # If x_s already had Liquidity at score s, the corrected bucket s+5
    # receives h_s-x_s+x_(s+1). Solve from highest prior score downwards.
    fixed=Counter()
    for s in range(max(original),-1,-1):
        fixed[s]=original[s]+fixed[s+1]-hist["both"][s+5]
        assert 0<=fixed[s]<=original[s]
    assert sum(fixed.values())==cnt(v["roles"],"LIQUIDITY_WARDEN")
    assert fixed==Counter({3:36,4:8})
    assert rug_gate==Counter({5:495,6:2295,7:272,8:14})
    assert max(hist["both"])==9 and hist["both"][9]==3
    assert g["ceiling"]["both"]["9"]["mints"]==2
    assert m["through_migrated"]==863
    # Pair = two positive roles on the same review. All five nonzero
    # roles account for the entire sum of favorable votes.
    pair={k:cnt(rec,"pair") for k,rec in arm.items() if k!="all" and cnt(rec,"pair")}
    assert pair==dict(impact_entry=1,incomplete_entry=1,skip_safety=6,unknown=1)
    assert cnt(arm["all"],"pair")==9
    # At most 3 paired reviews can have Rug YES. A score of nine forces
    # Migration, Rug and both signals because every other observed role
    # is zero. Thus all three remaining paired reviews are the nines.
    assert sum(pair.values())-pair["skip_safety"]==hist["both"][9]
    # Compress Volume+Whale to a 0/1/2 count under the reported pair identity.
    # Let x of the three Rug-NO score-three reviews have Liquidity YES.
    # Of these x, y lack Migration. The remaining cells follow from totals.
    views=[]
    for x in range(4):
        for y in range(x+1):
            cells=[
                # Migration, Rug, V+W, Liquidity, count
                (0,0,0,0,494),
                (1,0,0,0,1619+x),(0,0,1,0,17-x),(0,1,0,0,1),
                (1,0,1,0,76-x+y),(0,0,2,0,3+x-y),(1,1,0,0,659),
                (1,0,2,0,3-x),(1,0,1,1,x-y),(0,0,2,1,y),
                (1,1,0,1,36-x),(1,1,1,0,157+x),
                (1,1,1,1,8),(1,1,2,0,3)]
            assert min(row[-1] for row in cells)>=0
            def total(fn):
                return sum(z*fn(mig,rug,vw,liq) for mig,rug,vw,liq,z in cells)
            def table(fn):
                counts=Counter()
                for *row,count in cells:
                    counts[fn(*row)]+=count
                return counts
            assert table(lambda m,r,p,l:m+r+p+l)==original
            assert table(lambda m,r,p,l:5+m+r+p)==hist["both"]
            assert table(lambda m,r,p,l:(m+r+p+l,r))==Counter(
                {(int(k[0]),int(k.endswith("macro_no"))):row["checks"] for k,row in v["cross"].items()})
            assert total(lambda m,r,p,l:m)==2561
            assert total(lambda m,r,p,l:m*r)==863
            assert total(lambda m,r,p,l:l)==44
            assert total(lambda m,r,p,l:p==2)==9
            assert total(lambda m,r,p,l:p==1)==(194-9)+(82-9)==258
            assert total(lambda m,r,p,l:p==2 and r)==3
            assert total(lambda m,r,p,l:m and not r and p==1)==76
            assert total(lambda m,r,p,l:m+r+p>=3 and m)==171
            views.append(total(lambda m,r,p,l:m+r+p>=3 and r))
    assert set(views)==set(range(168,172)) and len(views)==10
    return dict(reviews=n, possible_tens=0, joint_nines=3, nines_with_complete=0,
                active_mints_for_nines=2, review_class_counts=pair, skipped=skipped,
                skipped_broad_label=skipped_quote, broad=broad,
                rug_clear_with_adverse_labels=adverse, rug_clear_remainder=remainder,
                complete_recorded=priced, possible_rug_among_171=(min(views),max(views)),
                role_count_solutions=len(views), risk_only_max=max(risk),
                risk_plus_liquidity_max=max(hist["both"]), risk_plus_rug_max=max(rug_gate))


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
