"""Reconcile three upstream public observations before using the independent $8 comparison."""
from __future__ import annotations
from continuity_stream import *
from eight_read import Receipts,summary as common_summary,audit_row
from eight_replay import forecasts

class Checked(Receipts):
    def __init__(self,strict=True):
        super().__init__(False)
        self.strict=strict
        self.lanes=[Witness(path)for path in (SMALL,PRIOR,EIGHT)]
        self.sources=[iter(events(w.path))for w in self.lanes]if strict else[]
        self.head=[next(s,None)for s in self.sources]
        self.digest=verify_continuity()if strict else "test"
        self.minimal_after=0
        self.known=prior_units()
    def feed(self,x):
        k=x["kind"]
        ts=x["saved"]
        if k=="start":
            fail_unless(BEGIN-600<=ts<BEGIN and not self.start and x["start"]==BEGIN
               and x["end"]==CLOSE and x["protocol"]==self.digest,"continuity opening")
            self.count[k]+=1
            self.start=self.last=ts
            return
        fail_unless(self.start and self.complete is None and finite(ts)and ts>=BEGIN and ts>=self.last,"ordering")
        if k in ("heartbeat","complete"):
            fail_unless(x["network"]<=168 and x["marks"]<=40 and not x["minutes"],"additional quota")
            if k=="complete"and x["status"]=="finished":fail_unless(bool(self.cycles),"missing cycles")
        if k=="sample":
            c=x["cycle"],x["mint"]
            row=self.candidates[c]["row"]
            if row["reference_amount"]<=.5:
                fail_unless(ts>=self.minimal_after,"frequent smallest-amount requests")
                self.minimal_after=ts+1800
        if k!="cycle":return super().feed(x)
        cy=x["cycle"]
        fail_unless(cy not in self.cycles and 0<=ts-x["at"]<=36 and
           x["at"]<=x["cut"]<=ts,"cycle timing")
        self.cycles.add(cy)
        self.last=ts
        self.count[k]+=1
        self.screens.update(x["screen"].values())
        if self.strict:self.align(x["cut"])
        short=self.lanes[0]
        fail_unless(all(w.matched(cy)for w in self.lanes)and
            {r["mint"]for r in short.current["rows"]if BEGIN<=r["at"]<CLOSE}==set(x["screen"]),
            "earlier receipts inconsistent")
        status=[m for m,v in x["screen"].items()if v=="eligible"]
        if not status:
            fail_unless(x["picked"]is None,"unexpected pick")
            return
        m=x["picked"]
        fail_unless(status==[m]and declined(self.lanes,cy,m,x["cut"]),"no unused public control")
        r=next(r for r in short.current["rows"]if r["mint"]==m)
        audit_row(r,BEGIN,CLOSE)
        self.candidates[cy,m]=dict(row={a:b for a,b in r.items()if a!="problem"},
             cut=x["cut"],earlier=r["problem"],hist=short.history[m].copy(),warn=self.warn.copy())

def capture(at=None):
    a=Checked()
    limit=at if at is not None else time.time()
    if JOURNAL.is_file():
        for x in events(JOURNAL):
            if x["saved"]>limit:break
            a.feed(x)
    return a

def summary(a=None,at=None):
    by=time.time()if at is None else at
    a=capture(by)if a is None else a
    x=common_summary(a,by)
    x.update(start=BEGIN,protocol=a.digest)
    return x
