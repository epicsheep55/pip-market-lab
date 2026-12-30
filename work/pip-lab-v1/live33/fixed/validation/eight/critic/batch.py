"""Common review and publication time tests. Only synthetic in-memory observations."""
from dataclasses import replace
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

HERE=Path(__file__).resolve().parent
V=runpy.run_path(str(HERE/"verify.py"))
THIRD="43db6617f443854de6108d1de50b77d0ec4b9f87bca404696773c154895f9435"
stamp,need=V["stamp"],V["need"]


class Row:
    """Each row has its own token, proof, guard and synthetic callback clock."""
    def __init__(self,e,bind,number=1,expiry=60.):
        self.reads=0
        token,proof=V["fixture"](e,changes={"sale_at":V["UTC"]+expiry-120})
        if number==2:
            token=replace(token,mint="asset2",pair="pool2",migration_mint="asset2",migration_pool="pool2")
            proof=e["capture"](token,cycle=7,slot=proof.slot,block=proof.block,
                  raw_usdc=proof.raw_usdc,mint_clock=proof.mint_clock,price_clock=proof.price_clock)
        self.c,self.p=token,proof
        checks=Box(market=e["market"],warning=e["warning"],eligible=e["eligible"],
                   priced=e["priced"],reference_usdc=e["reference_usdc"],clear=lambda _:True,
                   clock=self.clock)
        self.check=bind(token,proof,cycle=7,base=stamp(0),anchor=stamp(2.25),
                        stage=stamp(4),rate=1.,checks=checks)
        times=(5.,5.625,7.125,7.625) if number==1 else (9.25,9.875,11.375,11.875)
        for name,t in zip(V["STEPS"][:4],times,strict=True):
            need(self.step(name,stamp(t)),f"{number} {name}")

    def clock(self):
        self.reads+=1
        return self.effective

    def step(self,name,t,after=None):
        self.effective=after if after is not None else t
        result=self.check(name,self.c,self.p,t)
        need(self.check.stamp==(self.effective if result else None),"effective step")
        return result

    def through(self,name,common):
        reads=self.reads
        result=self.check.through(name,common)
        need(self.reads==reads and self.check.stamp==(common if result else None),"common stamp")
        return result


def pair(e,bind,stage,offset,*,axis=None):
    initial=12. if stage=="review" else 12.25
    rows=[Row(e,bind,1,initial+.125),Row(e,bind,2)]
    if stage=="publish":
        for row in rows:
            need(row.step("review",stamp(12.)),"initial review")
        for row in rows:
            if hasattr(row.check,"through"):
                need(row.through("review",stamp(12.0625)),"common review")
    now=stamp(initial)
    base=stamp(initial+.125)
    common=tuple(v+(offset if axis is None or axis==i else 0) for i,v in enumerate(base))
    # A later row performs synchronous validation while the first is already counted.
    first=rows[0].step(stage,now)
    last=rows[1].step(stage,now,common)
    need(first and last,"both individual checks")
    if not hasattr(rows[0].check,"through"):
        return [first,last]
    answer=[row.through(stage,common) for row in rows]
    need(answer==[offset<=0,True],"age at shared close")
    if not answer[0]:
        need(not rows[0].through(stage,common),"failed row cannot be restored")
        need(not rows[0].step("publish",stamp(13.)),"failed row cannot progress")
    return answer


def adverse(e,bind):
    count=0
    for name,t in [("review",stamp(12.)),("finish",stamp(12.))]:
        row=Row(e,bind)
        need(not row.through(name,t) and not row.step("review",t),"early common sample")
        count+=1
    for label,t in [("publish",stamp(12.)),("review",stamp(12.,tick=-1)),
                    ("review",stamp(12.,wall=-1)),("review",(1,True)),("review",None)]:
        row=Row(e,bind)
        need(row.step("review",stamp(12.)),"review fixture")
        need(not row.through(label,t) and not row.step("publish",stamp(13.)),"invalid or reversed")
        count+=1
    for label in ("review","publish"):
        row=Row(e,bind)
        need(row.step("review",stamp(12.)),"review before duplicate")
        if label=="publish":
            need(row.step("publish",stamp(13.)),"omission of optional review close")
        need(row.through(label,stamp(14.)) and not row.through(label,stamp(14.)),"duplicate seal")
        need(not row.step("publish",stamp(14.)),"duplicate terminal")
        count+=1
        for delta in (-1,0,1):
            row=Row(e,bind)
            need(row.step("review",stamp(12.)),"cycle fixture")
            if label=="publish":
                need(row.step("publish",stamp(13.)),"cycle publication")
            need(row.through(label,stamp(30.,wall=delta,tick=delta)) is (delta<0),"strict cycle")
            count+=1
    # A 125 ms lead was already charged at shared review. Advancing UTC by
    # 250 ms without another monotonic tick must not replenish that budget.
    row=Row(e,bind,expiry=12.3)
    need(row.step("review",stamp(12.)) and row.through("review",stamp(12.,tick=125000000)),"drift")
    need(not row.step("publish",stamp(12.25,tick=-125000000)),"carried review age")
    row=Row(e,bind,expiry=12.3)
    need(row.step("review",stamp(12.)) and row.step("publish",stamp(12.25,tick=-125000000)),
         "skipping review close intentionally leaves the intermediate lead unseen")
    return count+2


def verify():
    e=V["setup"]()
    old=V["guard"](HERE/"SecondGuard.txt",V["REVISED"])
    bind=V["guard"](HERE.parent/"guard.py",THIRD)
    locked=V["verify"]()
    replay=dict(fixed_guard=V["exercise"](e,bind),revised_drift=V["drift"](e,bind,True),
                segment_jitter=V["jitter"](e,bind))
    need(all(locked[key]==value for key,value in replay.items()),"historical controls")
    e["canonical_pump_address"]=lambda c:c.pair in ("pool","pool2")
    results={}
    for name in ("review","publish"):
        prior=pair(e,old,name,125000000)
        need(prior==[True,True],"separate sample baseline")
        at_limit=pair(e,bind,name,0)
        later=pair(e,bind,name,125000000)
        for axis in (0,1):
            pair(e,bind,name,1,axis=axis)
        pair(e,bind,name,-1)
        results[name]=dict(prior=prior,exact=at_limit,delayed=later)
    return dict(prior_checks_match=True,individual_cases=replay["fixed_guard"]["attempts"],
                shared_cases=10,other_cases=adverse(e,bind),common=results)


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
