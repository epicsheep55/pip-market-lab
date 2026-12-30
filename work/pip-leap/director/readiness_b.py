"""B-only confirmation on anonymous joint review counts.

No raw events or later prices enter. The public report is read only after
explicit release and validation against both external digests.
"""
from collections import Counter
from fractions import Fraction as F
from itertools import product
from pathlib import Path
import hashlib
import json

FIELDS=("exactly2_total","exactly2_both_sides","three_plus_total","three_plus_both_sides")
BOTH={"cost","full_impact"}


def check(ok,note):
    if not ok:
        raise ValueError(note)


def count(x):
    check(type(x) is int and x>=0,"expected nonnegative integer count")
    return x


def check_row(row):
    check(type(row) is dict and set(row)==set(FIELDS),"incorrect count keys")
    a,b,c,d=(count(row[k])for k in FIELDS)
    check(a+c>0 and b<=a and d<=c,"invalid counts")
    return a,b,c,d


def evaluate(rows):
    check(type(rows)is list,"expected list")
    table=[check_row(row)for row in rows]
    shared=[t for t in table if min(t[0],t[2])>0]
    m=len(shared)
    n=sum(a+c for a,b,c,d in table)
    covered=sum(a+c for a,b,c,d in shared)
    deltas=[F(d,c)-F(b,a) for a,b,c,d in shared]
    s=sum(deltas,F(0))
    avg=s/m if m else None
    leave=[(s-z)/(m-1) for z in deltas] if m>=2 else []
    status=("insufficient_overlap" if m<2 else
            "criterion_met" if avg>0 and min(leave)>0 else "criterion_not_met")
    marginal=[sum(t[j]for t in table)for j in range(4)]
    a,b,c,d=marginal
    check(n==a+c,"failed review totals")
    complete=b+d
    return dict(
        status=status, reviews=n, shared_mint_reviews=covered,
        shared_review_share=F(covered,n) if n else None,
        counts=dict(zip(FIELDS,marginal)),
        by_support=dict(
          all_mints=len(table), shared=m,
          two_only=sum(c==0 for a,b,c,d in table),
          three_plus_only=sum(a==0 for a,b,c,d in table)),
        difference_pp=100*avg if avg is not None else None,
        deleted_min_pp=100*min(leave) if leave else None,
        deleted_max_pp=100*max(leave) if leave else None,
        complete=complete,
        marginal_only_three_plus_complete_bounds=(max(0,complete-a),min(c,complete)))



def direct(rows):
    # Independent verification by pairwise cross product and literal
    # removal, keeping equal values from different mints as separate rows.
    group=[]
    for row in rows:
        a,b,c,d=check_row(row)
        if a and c:
            group.append(F(a*d-b*c,a*c))
    m=len(group)
    if m<2:
        return "insufficient_overlap"
    for i in range(-1,m):
        z=sum((x for j,x in enumerate(group) if j!=i),F(0))
        if z<=0:
            return "criterion_not_met"
    return "criterion_met"


def disclosed(table):
    check(type(table)is dict,"bad aggregate")
    result={}
    for name,row in table.items():
        check(type(row)is dict,"bad aggregate cell")
        result[name]=count(row.get("checks"))
        check(count(row.get("mints"))<=result[name],"excess mints")
    return result


def summarize(report):
    check(report.get("label")=="b","wrong period")
    groups=report["groups"]
    check(set(groups)=={"aligned","comparison"},"wrong groups")
    idx=Counter()
    for name in ("aligned","comparison"):
        g=groups[name]
        n=count(g["reviews"])
        m=count(g["mints"])
        check((0<m<=n)or(n==m==0),"group size")
        bins=disclosed(g["route"]["signals"])
        hist=Counter()
        check(sum(bins.values())==n,"signal total")
        for mask,z in bins.items():
            check(len(mask)==4 and set(mask)<={"0","1"},"invalid indicator pattern")
            k=mask.count("1")
            check((k>=2)==(name=="aligned"),"mismatched alignment")
            hist[str(k)]+=z
            if mask[:3].count("1")==1 and mask[-1]=="0":
                idx["discordant"]+=z
        check(hist==Counter(disclosed(g["route"]["factors"])),"factor totals")
        codes=disclosed(g["route"]["all"])
        check(sum(codes.values())==n,"disposition totals")
        if name=="aligned":
            idx.update(dict(n=n,mints=m,lower=hist["2"],upper=hist["3"]+hist["4"],
                            both=sum(codes.get(k,0) for k in BOTH)))
    check(idx["n"]==idx["lower"]+idx["upper"],"tier totals")
    return idx



def reconcile(report,rows):
    marginal=summarize(report)
    data=evaluate(rows)
    totals=data["counts"]
    check(data["by_support"]["all_mints"]==marginal["mints"],"mint count")
    check(data["reviews"]==marginal["n"],"review count")
    check(totals[FIELDS[0]]==marginal["lower"],"exactly-two count")
    check(totals[FIELDS[2]]==marginal["upper"],"three-plus count")
    check(data["complete"]==marginal["both"],"complete count")
    check(direct(rows)==data["status"],"independent decision")
    data["any_extra_disagreements"]=marginal["discordant"]
    data["equivalent_on_support"]=(marginal["discordant"]==0 if
             sum(g["reviews"]for g in report["groups"].values())else None)
    return data


def unique(pairs):
    out={}
    for key,value in pairs:
        check(key not in out,"duplicate JSON key")
        out[key]=value
    return out


def parse(raw,digest):
    check(hashlib.sha256(raw).hexdigest()==digest,"release digest mismatch")
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda x:check(False,"nonfinite"))


def synthetic():
    mk=lambda *values:dict(zip(FIELDS,values))
    positive=mk(1,0,1,1)
    negative=mk(1,1,1,0)
    tie=mk(2,1,2,1)
    isolated=mk(0,0,5,2)
    # Equal rows describe distinct synthetic mints and must not be deduplicated.
    check(evaluate([])["status"]=="insufficient_overlap","empty")
    check(evaluate([positive,isolated])["status"]=="insufficient_overlap","single")
    check(evaluate([positive,positive])["status"]=="criterion_met","two equal")
    check(evaluate([positive,tie])["status"]=="criterion_not_met","zero removal")
    check(evaluate([positive,negative])["difference_pp"]==0,"zero full")
    check(evaluate([positive,positive,negative])["deleted_min_pp"]==0,"tied leave-out")
    # A strict pass is possible even when more individual mints decline.
    three_losses=[positive,positive]+[mk(5,1,1,0)]*3
    s=evaluate(three_losses)
    check((s["difference_pp"],s["deleted_min_pp"])==(28,10),"unequal votes")
    # Within each of two artificial time blocks the extra-positive group
    # performs worse. Pooling within mint erases the common time effect.
    early=mk(1,1,4,3)
    late=mk(4,1,1,0)
    for row in (early,late):
        check(evaluate([row,row])["difference_pp"]==-25,"within-time reversal")
    together=mk(*(early[k]+late[k] for k in FIELDS))
    check(evaluate([together,together])["deleted_min_pp"]==20,"pooled reversal")
    # Strongly unequal row counts invert the pooled estimate.
    pair=[mk(20,18,1,1),mk(1,0,20,2)]
    check(evaluate(pair)["deleted_min_pp"]==10 and 3<18,"within-mint reversal")

    # One atom beyond float precision must retain its exact sign.
    unit=2**58
    subtle=mk(unit,unit//2,unit,unit//2+1)
    check(evaluate([subtle,subtle])["deleted_min_pp"]==F(100,unit),"strict precision")
    for wrong in (mk(1,2,1,1),mk(0,0,0,0),mk(1,1,2,3),mk(True,1,1,1),
                  mk(1,0,2,1.5),mk(-1,0,1,0),{},dict(tie,extra="x")):
        try:
            evaluate([wrong])
        except ValueError:
            continue
        raise AssertionError("invalid count accepted")
    dup=b'{"k":2,"k":4}'
    try:
        parse(dup,hashlib.sha256(dup).hexdigest())
    except ValueError:
        pass
    else:
        raise AssertionError("duplicate key accepted")
    def c(n,m=1):
        return dict(checks=n,mints=m)
    groups={
        "aligned":dict(reviews=4,mints=2,route=dict(
            signals={"0011":c(2,2),"1110":c(2,2)},factors={"2":c(2,2),"3":c(2,2)},
            all={"full_impact":c(1),"cost":c(1),"unsupported_exit":c(2,2)})),
        "comparison":dict(reviews=2,mints=1,route=dict(
            signals={"1000":c(1),"0001":c(1)},factors={"1":c(2)},all={"impact_entry":c(2)}))}
    fixture=dict(groups=groups,label="b")
    success=reconcile(fixture,[positive,positive])
    check(success["status"]=="criterion_met","aligned")
    check(success["any_extra_disagreements"]==1,"non-depth")
    for report,rows in ((dict(fixture,label="a"),[positive,positive]),
                        (fixture,[positive,positive,positive]),
                        (fixture,[positive,mk(1,0,1,0)])):
        try:
            reconcile(report,rows)
        except ValueError:
            continue
        raise AssertionError("mismatched release accepted")
    # Independent direct enumeration deliberately includes repeated rows,
    # cells absent from one tier and small positive or negative contrasts.
    choices=[positive,negative,tie,isolated,early,late,mk(1,0,0,0)]
    k=0
    tally=Counter()
    for batch in product(choices,repeat=4):
        rows=list(batch)
        answer=evaluate(rows)["status"]
        check(answer==direct(rows),"direct check")
        tally[answer]+=1
        k+=1
    check(dict(tally)=={"criterion_met":175,"criterion_not_met":2050,"insufficient_overlap":176},"independent enumeration")
    return dict(invented_tables=k,tally=tally,eligible_but_timing_confounded_pp=20,
                both_time_blocks_pp=-25,strict_test="passed")




def verify_table(rows):
    check(type(rows)is list,"expected an array")
    tuples=[check_row(row) for row in rows]
    check(tuples==sorted(tuples),"unexpected order")
    return rows


def validate_integrity(report,rows):
    verify_table(rows)
    return reconcile(report,rows)


def released(support_digest,strata_digest):
    # No automatic discovery or fallback. This function is only for an
    # explicitly released and independently signed second-period summary.
    root=Path(__file__).resolve().parent.parent/"architecture"/"route_review"
    support=parse((root/"support-b.json").read_bytes(),support_digest)
    strata=parse((root/"strata-b.json").read_bytes(),strata_digest)
    return validate_integrity(support,strata)


def test_identity_examples():
    mk=lambda *t:dict(zip(FIELDS,t))
    # All four field totals, both rate multisets, number of mints and
    # equal-mint average agree. Only the pairing changes. The aggregate
    # checker cannot independently establish the source mint identities.
    first=[mk(4,0,4,1),mk(4,2,4,3),mk(4,3,4,4)]
    other=[mk(4,0,4,4),mk(4,2,4,3),mk(4,3,4,1)]
    l=evaluate(verify_table(first))
    r=evaluate(verify_table(other))
    check(l["counts"]==r["counts"],"matched margins")
    check(l["difference_pp"]==r["difference_pp"]==25,"paired mean")
    check(l["deleted_min_pp"]==25 and r["deleted_min_pp"]==F(-25,2),"joint effect")
    for k in FIELDS:
        check(sorted(a[k] for a in first)==sorted(a[k] for a in other),"columns")
    try:
        verify_table(first[::-1])
    except ValueError:
        pass
    else:
        raise AssertionError("unordered release accepted")
    check(len(verify_table([first[0]]*2))==2,"legitimate duplicates")
    eq=[mk(10,0,10,1),mk(10,0,10,2),mk(10,3,10,0),mk(4,0,4,1)]
    check(evaluate(eq)["deleted_min_pp"]==0,"zero equality")
    check(evaluate(eq)["status"]=="criterion_not_met","false epsilon")
    return dict(full_mean_pp=25,first_deleted_min_pp=25,second_deleted_min_pp=-12.5)


if __name__=="__main__":
    print(json.dumps(dict(synthetic=synthetic(),identity=test_identity_examples()),sort_keys=True))
