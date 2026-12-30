"""Prospective observation only when prior public studies have explicitly stood aside."""
from __future__ import annotations
import time,asyncio,traceback,json
from pathlib import Path
from eight_stream import *
from eight_stream import LEDGER as EIGHT, verified as eight_verified
from records import utc

BEGIN=timestamp("2026-12-24T20:25:00")
JOURNAL=ROOT/"continuity.jsonl"
MATERIAL=("eight-frozen.json","Public-continuity.md","continuity_stream.py","continuity_read.py",
          "test_continuity.py","continuity-units.json","eight_replay.py","eight_read.py","eight_stream.py","eight_lab.py")

def verify_continuity():
    eight_verified()
    path=ROOT/"continuity-frozen.json"
    doc=load(path)
    fail_unless(doc["at"]<BEGIN and doc["start"]==BEGIN and doc["end"]==CLOSE and
              doc["files"]=={k:checksum(ROOT/k)for k in MATERIAL},"continuity design")
    return checksum(path)

def prior_units():
    from records import addr
    from live.tokens import TOKEN_2022,TOKEN_PROGRAM
    extra=load(ROOT/"continuity-units.json")
    fail_unless(extra["at"]<BEGIN and len(extra["rows"])==3,"pre-existing units")
    data=known_metadata()
    for x in extra["rows"]:
        k=x["mint"],x["program"]
        src=x["sources"]
        fail_unless(addr(k[0])and k[1]in (TOKEN_PROGRAM,TOKEN_2022)and
               len(set(q["study"]for q in src))>=2 and len(set(q["at"]for q in src))>=2,"units sources")
        for q in src:
            d=q["decimals"]
            fail_unless(0<q["at"]<=extra["at"]and q["study"]in ("smaller_evidence","reference_evidence",
                         "eight_read")and type(q["cycle"])is int and type(d)is int and
                         0<=d<=18 and data.setdefault(k,d)==d,"units conflict")
    return data

def read_local(operation,*args):
    """Retry only local file read conflicts. Never apply this to an HTTP operation."""
    for delay in (.034,.072,.14):
        try:return operation(*args)
        except PermissionError:time.sleep(delay)
    return operation(*args)

class Witness(Upstream):
    def __init__(self,path):
        super().__init__(path)
        self.streak=0
        self.previous=None
        self.blocked=False
        self.local_errors=0
        self.last_error=0
        self.released=None
        self.extra_seen=False
        self.used=None
        self.marks=None
        self.last_pulse=0
    def ingest(self,x):
        k=x["kind"]
        ts=x["saved"]
        if self.path==EIGHT:
            if k=="start":self.ready=True
            if k=="cycle":x=dict(x,rows=[],added=[])
            if k=="sample"and ts>=BEGIN:self.blocked=True
        if k=="error":
            self.streak=0
            self.last_error=ts
            if x.get("status")=="PermissionError"and x.get("where")=="pathlib.py":
                self.local_errors+=1
            else:self.blocked=True
        if k in ("heartbeat","complete"):
            self.used=x["network"]
            self.marks=x["marks"]
            self.last_pulse=ts
            if self.path==EIGHT and (self.used>8 or self.marks>4):self.blocked=True
        if k=="exclude":self.streak=0
        if k=="cycle":
            cy=x["cycle"]
            self.streak=self.streak+1 if self.previous==cy-1 else 1
            self.previous=cy
            self.released=None
            self.extra_seen=False
        if k in ("sample","features","ticket","candle","rate"):
            if self.current and x.get("cycle")==self.current["cycle"]:self.extra_seen=True
        if (k=="skip"and self.path==SMALL and self.current and x["cycle"]==self.current["cycle"]
             and self.current["picked"]==x["mint"]and not self.extra_seen and x["status"]=="earlier study"
             and "pair"not in x):
            self.released=x
            # Explicitly declined before the first price, so this skip did not consume a request.
            return
        super().ingest(x)
    def healthy(self,cy,now):
        if self.blocked or not self.ready or not self.current or now<self.last_error+90:return False
        if self.path==PRIOR and self.local_errors==0:return False
        if self.used is None or self.marks is None:return False
        if self.dead:
            return bool(self.ended and now>=self.ended+35 and now>=self.next and now>CLOSE)
        if not 0<=now-self.last_pulse<=600:return False
        if now<self.next or any(-30<=now-v<=60 for v in self.due.values()):return False
        finish={PRIOR:PUBLIC_END,SMALL:SMALL_END,EIGHT:CLOSE}[self.path]
        if now>finish+35:return self.streak>=3
        if not (self.matched(cy)and self.streak>=3 and 0<=now-self.current["saved"]<=30):
            return False
        if self.current["picked"]is None:return True
        return self.path==SMALL and bool(self.released and not self.extra_seen and self.released["saved"]<=now)

def common_agreement(lanes,cy,now):
    return all(a.healthy(cy,now)for a in lanes)

def declined(lanes,cy,m,now):
    short,market,other=lanes
    if not (BEGIN<=now<CLOSE and common_agreement(lanes,cy,now) and short.released
          and short.released["mint"]==m and short.released["cycle"]==cy
          and short.current["screen"].get(m)=="eligible"and short.current["picked"]==m and
          market.current["picked"]is None and other.current["picked"]is None
          and m in other.current["screen"]):return False
    x=next((z for z in short.current["rows"]if z["mint"]==m),None)
    y=next((z for z in market.current["rows"]if z["mint"]==m),None)
    if not x or not y:return False
    return ({k:t for k,t in x.items()if k!="problem"}==y and
          x.get("problem")in ("impact","route","unavailable")and not x["impact_ok"]and
          not x["route_valid"] and not bad(x) and STILL<=set(x["yes"]) and
          "MACRO_CHIEF"not in x["yes"] and x["reference_only"]and
          not any(m in q.warn for q in lanes))

class Continuation(Eight):
    def __init__(self):
        super().__init__()
        self.primary=Witness(PRIOR)
        self.small=Witness(SMALL)
        self.last_study=Witness(EIGHT)
        self.lanes=[self.small,self.primary,self.last_study]
        self.meta=prior_units()
        self.samples.quota=168
        self.spot.limit=40
        self.minimal_after=0
    def poll(self):
        for w in self.lanes:read_local(w.poll)
        read_local(self.tail.poll)
        self.flagged.update(self.primary.warn|self.small.warn|self.tail.flagged)
    def clear(self,cy):
        self.poll()
        return bool(time.time()>=BEGIN and common_agreement(self.lanes,cy,time.time())
            and not self.tail.dead and not Experiment.original_busy(self))
    async def visit(self,s,entries):
        cy=s["cycle"]
        self.seen.add(cy)
        prev=self.small.current
        old={r["mint"]:r for r in prev["rows"]}
        snap={r['mint']:r for r in s["scans"]}
        now=time.time()
        choices=[]
        reason={}
        for r,c in entries:
            if not BEGIN<=r["at"]<CLOSE:continue
            m=r["mint"]
            if not declined(self.lanes,cy,m,now):
                reason[m]="no unused selection"
                continue
            if r!={k:v for k,v in old[m].items()if k!="problem"}:raise ValueError("source mismatch")
            if now<self.next_mint.get(m,0):
                reason[m]="token spacing"
                continue
            if r["reference_amount"]<=.5 and now<self.minimal_after:
                reason[m]="smallest size pacing"
                continue
            state,names=screening(r,c,snap[m],self.small.history[m],self.flagged,now)
            reason[m]=state
            if state=="eligible":choices.append((r,c,names))
        fail_unless(len(choices)<=1,"multiple upstream selections")

        choices.sort(key=lambda z:(-len(z[0]["yes"]),z[0]["mint"]))
        self.emit("cycle",cycle=cy,at=s["at"],screen=reason,
              picked=choices[0][0]["mint"]if choices else None,cut=now)
        if not choices:return
        r,c,names=choices[0]
        m=r['mint']
        hist=self.small.history[m]
        def skip(status,**kw):self.emit("skip",cycle=cy,mint=m,status=status,**kw)
        if now>=CLOSE-30:return skip('entry cutoff')
        if now<self.after:return skip("spacing")
        if self.transactions and self.transactions[0][0]<=now+32:return skip("priority sale")
        if (self.samples.n+4+2*len(HORIZONS)+2*len(self.transactions)>self.samples.quota
            or self.spot.n+len(HORIZONS)+len(self.transactions)>self.spot.limit):return skip("sample cap")
        if not self.clear(cy)or not off(cy,15):return skip("priority scan")
        if self.samples.disabled or now<self.samples.blocked_until:return skip("backoff")
        if not verify_rent(now):return skip("reserve expired")
        packet=metrics(c)
        restore(r,packet,now)
        self.emit("sample",cycle=cy,mint=m,eligible=names,problem=old[m]["problem"],
                  metrics=packet,evidence_hash=snap[m]['evidence_hash'],metrics_hash=fingerprint(packet))
        self.after=time.time()+240
        if r["reference_amount"]<=.5:self.minimal_after=self.after+1560
        self.next_mint[m]=time.time()+900
        rate=await self.samples.usd(cy)
        if not rate:return skip("no conversion")
        by=time.time()
        if not valid(rate,by)or by-r["at"]>21 or rate["sent"]<r["at"]:return skip("late rate")
        if self.origin is None:self.origin=rate["sol"]
        self.emit("rate",cycle=cy,mint=m,rate=rate,origin=self.origin)
        try:row,p,lim,book,price,setup,eq=request_plan(self.origin,rate,r,c,by)
        except (ArithmeticError,ValueError):return skip("budget")
        raw=price.principal_raw
        key=(m,r["token_program"])
        dec=self.meta.get(key)
        source=None
        if dec is None and off(cy,13):
            packet=await self.samples.meta(from_review(r),cy)
            if packet:
                src=packet["rows"][0]
                source=dict(at=packet["fetched_at"],**{k:src[k]for k in ("id","tokenProgram","decimals")})
                self.meta[key]=dec=src["decimals"]
        self.emit("features",cycle=cy,mint=m,principal=raw,amount=p.amount,decimals=dec,
             metadata=source,policies=costs(book,row,raw,by),hint=hint(row,True))
        if dec is None:return skip("missing units")
        if not off(cy,11)or not self.clear(cy):return skip("quote timing")
        expiry=min(CLOSE-.01,r["at"]+30,c.observed_at+90)
        if time.time()+4>=expiry:return skip("evidence timing")
        try:
            pair=await self.samples.pair(row,raw,cy,expiry)
        finally:
            self.next_mint[m]=time.time()+900
            self.after=time.time()+240
        if pair["status"]!="ok":return skip(pair["status"],pair=pair)
        if not self.clear(cy)or not off(cy,1)or time.time()>expiry:return skip("timing",pair=pair)
        by=time.time()
        model_answer=await recompute(self.origin,r,c,snap[m],hist,self.flagged,rate,pair,dec,by)
        if not model_answer:return skip("incomplete model",pair=pair)
        completed=time.time()
        if completed>expiry:return skip("late ballot",pair=pair)
        paper,proof,policies=model_answer
        if any(x["admission"]and k not in names for k,x in proof["rules"].items()):
            raise ValueError("eligibility increased")
        choice=self.window.first(paper,proof)
        watch=bool(choice and any(x["accepted"]for x in policies.values()))
        rec=dict(cycle=cy,mint=m,row=paper,principal=raw,decimals=dec,at=by,completed=completed,analysis=proof,
                 selected=choice,rate=rate,policies=policies,watch=watch,pair=pair,status="ok")
        self.emit("ticket",**rec)
        if watch:self.record_due(rec)
    async def run(self):
        digest=verify_continuity()
        if JOURNAL.resolve()!=JOURNAL or not 0<BEGIN-time.time()<=600:raise ValueError("launch time")
        with JOURNAL.open("x",encoding="utf8",newline="\n")as self.log:
            self.emit("start",start=BEGIN,end=CLOSE,protocol=digest,study="fresh quotes after unused sample")
            while time.time()<BEGIN:await asyncio.sleep(min(8,BEGIN-time.time()))
            first=time.monotonic()
            while time.time()<=CLOSE+3646 and time.monotonic()-first<20*3600:
                if time.time()>=CLOSE and not self.transactions:break
                if (ROOT/"END_STUDY").exists()or (ROOT/"END_CONTINUITY").exists():break
                try:
                    self.poll()
                    await self.due()
                    if time.time()<CLOSE:
                        s=read_local(load,LIVE/"status.json")
                        cy=s["cycle"]
                        age=time.time()-s["at"]
                        if cy not in self.seen and s["phase"]=="watching" and 7<=age<=28.4:
                            if not inactive(s):
                                self.seen.add(cy)
                                self.emit("exclude",cycle=cy,status="not public")
                            elif all(w.matched(cy)for w in self.lanes):
                                if self.small.released:
                                    rows=read_local(discover,s)
                                    if rows is not None:await self.visit(s,rows)
                                    elif age>20:
                                        self.seen.add(cy)
                                        self.emit("exclude",cycle=cy,status="missing evidence")
                                elif self.small.current["picked"]is None or age>13:
                                    self.seen.add(cy)
                                    rows=[r for r in self.small.current["rows"]if BEGIN<=r["at"]<CLOSE]
                                    self.emit("cycle",cycle=cy,at=s["at"],
                                      screen={r["mint"]:"no unused selection"for r in rows},
                                      picked=None,cut=time.time())
                            elif age>22:
                                self.seen.add(cy)
                                self.emit("exclude",cycle=cy,status="missing control")
                    if time.time()-self.last_heartbeat>480:self.pulse()
                except (OSError,KeyError,ValueError,TypeError,ArithmeticError,RuntimeError,AttributeError) as e:
                    self.abort()
                    loc=traceback.extract_tb(e.__traceback__)[-1]
                    self.emit("error",status=type(e).__name__,where=Path(loc.filename).name,line=loc.lineno)
                    if self.count["error"]>=8:break
                await asyncio.sleep(1.04 if self.transactions else 1.3)
            self.abort()
            success=time.time()>=CLOSE and not self.transactions and self.count["error"]<8 and self.count["cycle"]>0
            self.pulse("finished"if success else"incomplete")

if __name__=="__main__":asyncio.run(Continuation().run())
