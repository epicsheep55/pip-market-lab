"""One finite observation on public references. No signer or transaction client."""
from __future__ import annotations
import time,json,traceback
from pathlib import Path
from collections import Counter,defaultdict
from types import FunctionType
from eight_lab import *
from smaller_stream import check_sources
from smaller_lab import (PRIOR,LEDGER as SMALL,marked,off,inactive,discover,verify_rent,
    from_review,Unavailable,known_metadata,load,checksum,PublicPrices,INTERVALS)
from reference_stream import Experiment
from reference_lab import CLOSE as PUBLIC_END,fingerprint
from smaller_lab import CLOSE as SMALL_END
from quote_only import Samples,_leg,USDC
from freeze import verify
from stream_records import events
from forward import Window
from pool_marks import Marks

FILES=("Eight-dollars.md","eight_lab.py","eight_stream.py","eight_read.py","eight_replay.py","test_eight.py",
       "cash_forecast.py","machine_costs.py","archives.py",
       "smaller-frozen.json","shared-frozen.json","participation-frozen.json","shared_book.py",
       "participation.py","hourly_study.py","snapshot_rules.py","smaller_lab.py",
       "quote_only.py","reference_stream.py","portfolio_study.py","stream_records.py")

def verified():
    data=load(ROOT/'eight-frozen.json')
    if not (data["start"]==OPEN and data["end"]==CLOSE and data["at"]<OPEN and
        set(data["files"])==set(FILES)):raise ValueError("eight protocol origin")
    for name,digest in data["files"].items():
        if checksum(ROOT/name)!=digest:raise ValueError("eight protocol mismatch")
    check_sources()
    verify()
    return checksum(ROOT/"eight-frozen.json")

class Upstream:
    """Read completed public records in temporal order. Only process a control that both skipped."""
    def __init__(self,path):
        self.path=path
        self.pos=0
        self.current=None
        self.history=defaultdict(list)
        self.warn=set()
        self.sampled={}
        self.due={}
        self.next=0
        self.ready=False
        self.dead=False
        self.ended=0
    def ingest(self,x):
        k=x["kind"]
        stamp=x["saved"]
        if k=="seed":
            self.ready=True
            self.warn.update(x["flagged"])
        if k=="cycle":
            self.current=x
            self.warn.update(x["added"])
        if k in ("cycle","seed"):
            for r in x["rows"]:
                if bad(r):self.warn.add(r["mint"])
                if self.path==SMALL and r["at"]>=OPEN-3600:
                    past=self.history[r["mint"]]
                    if past and r["at"]<=past[-1]["at"]:raise ValueError("history out of order")
                    past[:]=[q for q in past if r["at"]-q["at"]<=3600]
                    past.append(marked(r))
        if k=="sample":self.sampled[x["mint"]]=stamp
        if k in ("sample","ticket","features","skip","resale","error"):
            self.next=max(self.next,stamp+(90 if k=="error"else 24))
            s=x.get("status","")
            if "limited"in s or s in ("cooldown","backoff","rate missing","price unavailable"):
                self.next=max(self.next,stamp+1800)
        if k=="ticket"and x["watch"]:
            for h in INTERVALS:self.due[x["cycle"],x["mint"],h]=x["pair"]["buy"]["sent"]+h*60
        if k=="resale":self.due.pop((x["cycle"],x["mint"],x["horizon"]),None)
        if k=="complete":
            self.dead=True
            if x["status"]=="finished"and x["pending"]==0 and not self.due:self.ended=stamp
    def poll(self):
        with self.path.open("rb")as src:
            if src.seek(0,2)<self.pos:raise ValueError("coverage truncated")
            src.seek(self.pos)
            while True:
                line=src.readline()
                if not line.endswith(b"\n"):break
                self.ingest(json.loads(line))
                self.pos=src.tell()
    def matched(self,cy):
        return bool(self.ready and not self.dead and self.current and self.current["cycle"]==cy)
    def free(self,cy,now):
        if self.dead:return bool(self.ended and now>=self.ended+30 and now>=self.next and now>CLOSE)
        cutoff=SMALL_END if self.path==SMALL else PUBLIC_END
        if now>=cutoff+35:
            return bool(self.ready and self.current and now>=self.next
                     and not any(-30<=now-v<=60 for v in self.due.values()))
        return (self.matched(cy) and self.current["picked"]is None and self.next<=now
              and 0<=now-self.current["saved"]<=30 and
              not any(-30<=now-v<=60 for v in self.due.values()))

async def alternative(client,pace,c,src,dst,raw,**kw):
    # The original validator and its full response checks remain authoritative.
    if kw.get("narrow_bridge")is not True or kw.get("alternate") or pace.next_alternate!=float("inf"):
        raise Unavailable("expected one route")
    if (src,dst)not in ((USDC,c.mint),(c.mint,USDC)):raise Unavailable("wrong asset")
    side=hint(dict(quote_mint=c.quote_mint,dex_id=c.dex_id),src==USDC)
    return await _leg(client,pace,c,src,dst,raw,alternate=side,**kw)

def other_route():
    # Preserve every check in the frozen, keyless GET implementation. This
    # copy is private to EightPrices. No global or original caller is modified.
    fn=Samples.leg
    cloned=FunctionType(fn.__code__,dict(fn.__globals__,_leg=alternative),
                  fn.__name__,fn.__defaults__,fn.__closure__)
    cloned.__kwdefaults__=fn.__kwdefaults__.copy()
    return cloned

class EightPrices(PublicPrices):
    leg=other_route()
    def __init__(self,lane):
        super().__init__()
        self.lane=lane
        self.quota=176
        self.sale=False
    def window(self):
        return OPEN<=time.time()<(CLOSE+3635 if self.sale else CLOSE)
    async def before(self,cycle,need=8):
        cy=cycle or load(LIVE/"status.json")["cycle"]
        if not self.window()or not self.lane.clear(cy):raise Unavailable("scanner active")
        await super().before(cy,need)
        if not self.window()or not self.lane.clear(cy):raise Unavailable("scanner active")

class IndependentMark(Marks):
    """Require both the original DEX safety checks and this study's own priority window."""
    def __init__(self,lane):
        super().__init__()
        self.limit=44
        self.lane=lane
    def allowed(self,cy,need):
        return bool(self.lane.samples.sale and self.lane.samples.window()and off(cy,need)
                    and self.lane.clear(cy or load(LIVE/"status.json")["cycle"]))
    async def get(self,r,leg):
        if not self.allowed(None,8):return
        fn=Marks.get
        local=FunctionType(fn.__code__,dict(fn.__globals__,safe=self.allowed),
              fn.__name__,fn.__defaults__,fn.__closure__)
        return await local(self,r,leg)

class Eight(Experiment):
    def __init__(self):
        super().__init__()
        self.primary=Upstream(PRIOR)
        self.small=Upstream(SMALL)
        self.samples=EightPrices(self)
        self.spot=IndependentMark(self)
        self.origin=None
        self.next_mint={}
        self.after=0
        self.inflight=None
    def poll(self):
        self.primary.poll()
        self.small.poll()
        self.tail.poll()
        self.flagged.update(self.primary.warn|self.small.warn|self.tail.flagged)
    def clear(self,cy):
        self.poll()
        now=time.time()
        return (self.primary.free(cy,now)and self.small.free(cy,now)
                 and not self.tail.dead and not super().original_busy())
    def original_busy(self):
        return not self.clear(load(LIVE/"status.json")["cycle"])
    def emit(self,kind,**kw):
        super().emit(kind,**kw)
        if kind=="cycle"and kw["picked"]:self.inflight=(kw["cycle"],kw["picked"])
        if kind in ("skip","ticket"):self.inflight=None
    def abort(self):
        if self.inflight:
            cy,m=self.inflight
            self.emit("skip",cycle=cy,mint=m,status="interrupted")
    def record_due(self,rec):
        b=rec["pair"]["buy"]
        for h in HORIZONS:
            self.transactions.append((b["sent"]+h*60,rec["cycle"],rec["row"],b["minimum"],h,b["raw"]))
        self.transactions.sort(key=lambda t:(t[0],t[1],t[2]["mint"]))
    async def due(self):
        if not self.transactions:return
        if time.time()>=CLOSE+3635:
            when,cy,r,raw,h,principal=self.transactions.pop(0)
            self.emit("resale",cycle=cy,mint=r["mint"],pair=r["pair"],horizon=h,due=when,
                measurement={"status":"window unavailable"},status="window unavailable",
                quantity=raw,principal=principal,mark=None,rates=None)
            return
        self.samples.sale=True
        try:await super().due()
        finally:self.samples.sale=False
    async def visit(self,s,entries):
        cy=s["cycle"]
        self.seen.add(cy)
        prev=self.small.current
        old={r['mint']:r for r in prev['rows']}
        snap={r['mint']:r for r in s["scans"]}
        now=time.time()
        choices=[]
        reason={}
        for r,c in entries:
            if not OPEN<=r["at"]<CLOSE:continue
            m=r["mint"]
            source=old.get(m,{})
            if (prev["screen"].get(m)!="asset pacing"or source.get("problem")not in
                    ("impact","route","unavailable")):
                reason[m]="outside second look"
                continue
            if r!={k:v for k,v in source.items()if k!="problem"}:raise ValueError("original mismatch")
            if self.primary.current["picked"]or prev["picked"]:
                reason[m]="earlier selection"
                continue
            delay=now-self.small.sampled.get(m,now)
            if not 180<=delay<=960 or now<self.next_mint.get(m,0):
                reason[m]="timing"
                continue
            status,names=screening(r,c,snap[m],self.small.history[m],self.flagged,now)
            reason[m]=status
            if status=="eligible":choices.append((r,c,names))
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
        digest=verified()
        if LEDGER.resolve()!=LEDGER or not 0<OPEN-time.time()<=600:raise ValueError("invalid launch time")
        with LEDGER.open("x",encoding="utf8",newline="\n")as self.log:
            self.emit("start",start=OPEN,end=CLOSE,protocol=digest,study="literal eight, public prices only")
            while time.time()<OPEN:await asyncio.sleep(min(10,OPEN-time.time()))
            started=time.monotonic()
            while time.time()<=CLOSE+3646 and time.monotonic()-started<21*3600:
                if time.time()>=CLOSE and not self.transactions:break
                if (ROOT/"END_STUDY").exists()or (ROOT/"END_EIGHT").exists():break
                try:
                    self.poll()
                    await self.due()
                    if time.time()<CLOSE:
                        s=load(LIVE/"status.json")
                        cy=s["cycle"]
                        age=time.time()-s["at"]
                        if cy not in self.seen and s["phase"]=="watching"and 6<=age<=28.5:
                            if not inactive(s):
                                self.seen.add(cy)
                                self.emit("exclude",cycle=cy,status="not public")
                            elif self.primary.matched(cy)and self.small.matched(cy):
                                if "asset pacing"in self.small.current["screen"].values():
                                    data=discover(s)
                                    if data is not None:await self.visit(s,data)
                                    elif age>20:
                                        self.seen.add(cy)
                                        self.emit("exclude",cycle=cy,status="missing evidence")
                                else:
                                    self.seen.add(cy)
                                    subset=[r for r in self.small.current["rows"]if OPEN<=r["at"]<CLOSE]
                                    self.emit("cycle",cycle=cy,at=s["at"],
                                        screen={r["mint"]:"outside second look"for r in subset},
                                        picked=None,cut=time.time())
                            elif age>22:
                                self.seen.add(cy)
                                self.emit("exclude",cycle=cy,status="missing control")
                    if time.time()-self.last_heartbeat>480:self.pulse()
                except (OSError,KeyError,ValueError,TypeError,ArithmeticError,RuntimeError,AttributeError)as e:
                    self.abort()
                    err=traceback.extract_tb(e.__traceback__)[-1]
                    self.emit("error",status=type(e).__name__,where=Path(err.filename).name,line=err.lineno)
                    if self.count["error"]>=8:break
                await asyncio.sleep(1.2 if self.transactions else 1.7)
            self.abort()
            success=time.time()>=CLOSE and not self.transactions and self.count["error"]<8 and self.count['cycle']>0
            self.pulse("finished"if success else"incomplete")
if __name__=="__main__":asyncio.run(Eight().run())
