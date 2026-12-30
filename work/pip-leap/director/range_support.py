"""Synthetic accounting for the fixed 12-cell comparison.

No source data or collection code. Each marker denotes a stage status in a
constructed example. This checks reporting identities rather than pricing.
"""
from collections import Counter
from dataclasses import dataclass,replace
from itertools import product

SCHEDULE=tuple(product((1,2),("JUP","RAY","PYTH"),("direct","bridge")))
WHY={"ok","interval","near","fee","vault","timing","unsupported","unreached"}


@dataclass(frozen=True)
class Result:
    buy: str
    lot: int|None
    sell: str
    sale: int|None


def require(ok):
    if not ok:
        raise ValueError("inconsistent synthetic row")


def verify(r):
    present=lambda x:type(x)is int and x>0
    require(r.buy in WHY-{"unreached"}and r.sell in WHY)
    require((present(r.lot) if r.buy=="ok" else r.lot is None))
    require((present(r.sale) if r.sell=="ok" else r.sale is None))
    require((r.buy=="ok")==(r.sell!="unreached"))
    return r


def classify(first,second):
    a,b=map(verify,(first,second))
    if a.lot is None:
        if b.lot is None:
            if a.buy!="interval":
                require(a==b)
            return "opening_unavailable"
        require(a.buy=="interval")
        return "added_from_opening" if b.sale else "opening_recovered_only"
    require(b.lot==a.lot)
    if a.sale is not None:
        require(a==b)
        return "identical_complete"
    if b.sale is None:
        if a.sell!="interval":
            require(a==b)
        return "sale_unavailable"
    require(a.sell=="interval")
    return "added_from_sale"


def audit(items):
    counts=Counter()
    by_clock=Counter()
    by_name=Counter()
    odd=set()
    for key,before,after in items:
        require(key in SCHEDULE and key not in odd)
        odd.add(key)
        k=classify(before,after)
        counts[k]+=1
        if k in ("added_from_opening","added_from_sale"):
            by_clock[key[0]]+=1
            by_name[key[1]]+=1
    require(odd==set(SCHEDULE))
    more=counts["added_from_opening"]+counts["added_from_sale"]
    old=counts["identical_complete"]
    missing=len(SCHEDULE)-old-more
    require(missing==counts["opening_recovered_only"]+counts["opening_unavailable"]+
            counts["sale_unavailable"])
    return dict(total=len(SCHEDULE),baseline=old,extended=old+more,missing=missing,
                added=more,origins=counts,covered_starts_with_gain=len(by_clock),
                names_with_gain=len(by_name),fewest_after_one_start=more-max(by_clock.values(),default=0),
                fewest_after_one_name=more-max(by_name.values(),default=0))


def missing_clock_check():
    # Conditional sensitivity only. The sparse request is never sent.
    # Freeze both prices on common banks, vary only a lost clock's baseline.
    examples=0
    for gain in range(7):
        changes=[gain-sum(r)for r in product((0,1),repeat=6)]
        assert (min(changes),max(changes))==(gain-6,gain)
        assert min(changes)<=0
        examples+=len(changes)
    return examples


def run():
    old=Result("ok",55,"ok",10)
    buy=Result("interval",None,"unreached",None)
    end=Result("ok",55,"interval",None)
    unpriced=Result("ok",55,"vault",None)
    near=Result("near",None,"unreached",None)
    fee=Result("fee",None,"unreached",None)
    templates=[(old,old),(buy,old),(buy,unpriced),(end,old),(end,unpriced),(fee,fee)]
    for a,b in templates:
        classify(a,b)
    failures=[
        (old,replace(old,lot=56)),(old,replace(old,sale=9)),
        (old,buy),(end,replace(old,lot=56)),
        (near,old),(fee,unpriced),(unpriced,old),
        (buy,replace(old,sale=True)),(old,replace(old,lot=0)),
        (buy,replace(buy,sell="vault"))]
    for a,b in failures:
        try:
            classify(a,b)
        except ValueError:
            continue
        raise AssertionError("inconsistent comparison accepted")
    groups=[audit([(k,*p) for k,p in zip(SCHEDULE,plan)]) for plan in (
        [(buy,old)]*6+[(old,old)]*6,
        [(buy,old),(old,old)]*6,
        [(buy,unpriced)]*6+[(old,old)]*6,
        [(end,old)]*6+[(old,old)]*6)]
    first,second,third,fourth=groups
    assert [g["added"] for g in groups]==[6,6,0,6]
    assert [g["fewest_after_one_start"]for g in groups]==[0,3,0,0]
    assert [g["missing"]for g in groups]==[0,0,6,0]
    assert first["origins"]!=fourth["origins"]
    assert first["baseline"]==fourth["baseline"]==6
    assert third["origins"]["opening_recovered_only"]==6
    for bad in [SCHEDULE[:-1],SCHEDULE+(SCHEDULE[0],),SCHEDULE[:-1]+(SCHEDULE[0],)]:
        try:
            audit([(k,old,old) for k in bad])
        except ValueError:
            continue
        raise AssertionError("bad denominator")
    return dict(missing_clock_sensitivity=missing_clock_check(),valid_classes=len(templates),rejected_examples=len(failures)+3,
                complete_changes=[g["added"]for g in groups],
                after_omitting_one_time=[g["fewest_after_one_start"]for g in groups])


if __name__=="__main__":
    print(run())
