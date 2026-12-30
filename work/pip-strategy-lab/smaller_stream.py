"""A finite background-free, quote-only comparison of different transaction sizes."""
from __future__ import annotations
from pathlib import Path
from smaller_lab import *
from delayed import READ_LOG

def check_sources():
    verified_sources()
    s=load(ROOT/'smaller-frozen.json')
    required={"smaller_lab.py","smaller_stream.py","smaller_evidence.py","test_smaller.py",
       "Size-experiment.md","snapshot_rules.py","test_strength.py","reference-frozen.json",
       "portfolio_study.py","public_diagnostic.py","Forward-replays.md"}
    if not (s["at"]<OPEN and s.get("start")==OPEN and s.get("end")==CLOSE and
           set(s.get("files",{}))==required):raise ValueError("study origin")
    for k,v in s["files"].items():
        if checksum(ROOT/k)!=v:raise ValueError("study changed")

class Difference(Experiment):
    def __init__(self):
        super().__init__()
        self.prior=Earlier()
        self.samples=LatePrices(self.prior)
        self.spot.limit=60
        self.next_request=0
        self.next_mint={}
        self.inflight=None
    def emit(self,kind,**kw):
        super().emit(kind,**kw)
        if kind=="cycle" and kw["picked"]is not None:
            self.inflight=(kw["cycle"],kw["picked"])
        if kind in ("skip","ticket"):self.inflight=None
    def abort_observation(self):
        if self.inflight is not None:
            cy,m=self.inflight
            self.emit("skip",cycle=cy,mint=m,status="observer interrupted")
    def mark_unavailable(self):
        when,cy,r,raw,h,principal=self.transactions[0]
        self.emit("resale",cycle=cy,mint=r["mint"],pair=r["pair"],horizon=h,due=when,
          measurement=dict(status="window unavailable"),status="window unavailable",
          quantity=raw,principal=principal,mark=None,rates=None)
        self.transactions.pop(0)
    async def due(self):
        if self.transactions and time.time()>=CLOSE+3630:
            self.mark_unavailable()
            return
        self.samples.sale_guard=True
        try:await super().due()
        finally:self.samples.sale_guard=False
    def add(self,r):
        m=r['mint']
        if bad(r):self.flagged.add(m)
        past=self.history[m]
        if past and r["at"]<=past[-1]["at"]:raise ValueError("non-monotone sample")
        past[:]=[q for q in past if r['at']-q["at"]<=3600]
        past.append(marked(r))
    def begin(self):
        rows,self.flagged=snapshot_seed()
        for r in rows:self.add(r)
        self.tail.poll()
        self.prior.poll()
        self.flagged.update(self.tail.flagged|self.prior.warn)
        self.emit("seed",rows=rows,flagged=sorted(self.flagged))
        self.started=True
    def original_busy(self):
        return (super().original_busy()or
             not self.prior.clear(load(LIVE/'status.json')["cycle"]))
    def bar(self,s,r):
        if self.bar_count>=45 or self.prior.earliest>time.time():return "pacing",None
        if not self.prior.clear(r["cycle"]):return "busy",None
        n=self.bar_count
        status,packet=super().bar(s,r)
        if self.bar_count!=n:
            # Share the real candle request time so other local studies observe the provider backoff.
            details=dict(time=time.time(),tag="smaller-minute",cutoff=int(r["at"]//60)*60,step=1,
                     market=r["label"],pair=r["pair"],status=status,bars=len(packet["bars"])if packet else 0)
            with READ_LOG.open("a",encoding="utf8")as g:g.write(json.dumps(details,allow_nan=False)+"\n")
        return status,packet
    async def visit(self,s,entries):
        cy=s["cycle"]
        self.seen.add(cy)
        now=time.time()
        extra=(self.tail.flagged|self.prior.warn)-self.flagged
        self.flagged.update(extra)
        tags={}
        pool=[]
        snap={q['mint']:q for q in s["scans"]}
        for r,c in entries:
            self.add(r)
            m=r["mint"]
            state=checks(r,c,snap[m],self.history[m],self.flagged,now)
            if state=="eligible":
                r["problem"]=original_reason(c,r,snap[m])
                if now<self.next_mint.get(m,0):state="asset pacing"
                else:pool.append((r,c))
            tags[m]=state
        pool.sort(key=lambda x:(-len(x[0]["yes"]),x[0]['mint']))
        self.emit("cycle",cycle=cy,at=s["at"],rows=[r for r,c in entries],screen=tags,added=sorted(extra),
                 picked=pool[0][0]["mint"]if pool else None)
        if not pool:return
        r,c=pool[0]
        m=r['mint']
        prior=self.history[m]
        def skip(status,**kw):
            self.emit("skip",cycle=cy,mint=m,status=status,**kw)
        if now>CLOSE-28:return skip("closing window")
        if self.transactions and self.transactions[0][0]<=now+25:return skip("priority sale")
        if self.original_busy():return skip("earlier study")
        if now<self.next_request:return skip("spacing")
        if not off(cy,14):return skip("busy")
        if not verify_rent(now):return skip("rent data expired")
        if self.samples.n+4+2*len(self.transactions)+8>self.samples.quota:return skip("price cap")
        if self.samples.disabled or now<self.samples.blocked_until:return skip("backoff")
        self.emit("sample",cycle=cy,mint=m)
        sampled=time.time()
        self.next_request=sampled+180
        self.next_mint[m]=sampled+900
        rate=await self.samples.usd(cy)
        if not rate:return skip("price unavailable")
        if time.time()-r['at']>22:return skip("rate late")
        try:req,p,lim,eq,price=reservation(r,c,rate,time.time())
        except ValueError as e:return skip("not smaller"if str(e)=="not smaller"else "reserve",rate=rate)
        except ArithmeticError:return skip("reserve",rate=rate)
        k=(m,r["token_program"])
        decimals=self.meta.get(k)
        # A completed bar packet may add a comparison but never overwrite an original ballot.
        status,minute=self.bar(s,r)
        self.emit('candle',cycle=cy,mint=m,status=status,minute=minute)
        now=time.time()
        if now-r["at"]>24:return skip("evidence late")
        pre=compare(r,prior,minute,by=now,flagged=self.flagged)
        names=ceiling(r,pre)
        units=None
        if decimals is None and names and off(cy,12):
            value=await self.samples.meta(from_review(r),cy)
            if value:
                d=value["rows"][0]
                units=dict(fetched_at=value["fetched_at"],rows=[{key:d[key]for key in ("id","tokenProgram","decimals")}])
                self.meta[k]=decimals=d["decimals"]
        self.emit("features",cycle=cy,mint=m,eligible=names,scores=pre["scores"],metadata=units,
              decimals=decimals,rate=rate,principal=price.principal_raw,
              headroom=float(price.best_stop_cushion_usd),amount=p.amount)
        if not names:return skip("cannot reach ten")
        if decimals is None:return skip("unknown units")
        if not off(cy,11)or self.original_busy():return skip('quote window')
        expiry=min(CLOSE-.001,r["at"]+30,c.observed_at+90)
        try:
            pair=await self.samples.pair(req,price.principal_raw,cy,expiry)
        finally:
            finish=time.time()
            self.next_mint[m]=max(self.next_mint[m],finish+900)
            self.next_request=max(self.next_request,finish+180)
        by=time.time()
        if pair["status"]!="ok":return skip(pair["status"],pair=pair)
        if not off(cy,1)or by>expiry:return skip('changed or late',pair=pair)
        paper=await different_size(r,c,snap[m],rate,pair,decimals,by,prior,self.flagged)
        if not paper:return skip("incomplete paper ballot",pair=pair)
        if time.time()>expiry:return skip("late decision",pair=pair)
        t=compare(paper,prior,minute,by=by,flagged=self.flagged)
        selected=self.window.first(paper,t)
        if set(selected)-set(names):raise ValueError("inconsistent eligibility")
        profiles={k:describe(paper,rate['sol'],k,pair=pair,decimals=decimals)for k in PROFILES}
        watch=bool(selected and self.can_cover(price,profiles,pair,paper,decimals))
        rec=dict(cycle=cy,mint=m,row=paper,at=by,selected=selected,analysis=t,profiles=profiles,
           pair=pair,decimals=decimals,rate=rate,status=pair['status'],principal=price.principal_raw,watch=watch)
        self.emit("ticket",**rec)
        if watch:self.record_due(rec)
    async def run(self):
        check_sources()
        if not 0<OPEN-time.time()<=600 or LEDGER.resolve()!=LEDGER:raise ValueError('launch window')
        with LEDGER.open("x",encoding="utf8",newline="\n")as self.log:
            self.emit("start",start=OPEN,end=CLOSE,study="smaller public simulation only",
                 protocol=checksum(ROOT/'smaller-frozen.json'))
            while time.time()<OPEN:await asyncio.sleep(min(10,OPEN-time.time()))
            self.begin()
            start=time.monotonic()
            while time.time()<=CLOSE+3646 and time.monotonic()-start<=22*3600:
                if time.time()>=CLOSE and not self.transactions:break
                if (ROOT/"END_STUDY").exists()or(ROOT/"END_SMALLER").exists():break
                try:
                    self.tail.poll()
                    self.prior.poll()
                    await self.due()
                    if time.time()<CLOSE:
                        s=load(LIVE/'status.json')
                        cy=s['cycle']
                        if (cy not in self.seen and s["phase"]=="watching"and 4<=time.time()-s["at"]<=28.4):
                            if not inactive(s):
                                self.seen.add(cy)
                                self.emit("exclude",cycle=cy,status="unavailable")
                            elif cy in self.prior.choices:
                                rows=discover(s)
                                if rows is not None:
                                    await self.visit(s,[(r,c)for r,c in rows if OPEN<=r['at']<CLOSE])
                                elif time.time()-s['at']>22:
                                    self.seen.add(cy)
                                    self.emit("exclude",cycle=cy,status="unverified sources")
                            elif time.time()-s['at']>22:
                                self.seen.add(cy)
                                self.emit("exclude",cycle=cy,status="missing control")
                    if time.time()-self.last_heartbeat>480:self.pulse()
                except (KeyError,OSError,ValueError,TypeError,ArithmeticError,RuntimeError,AttributeError)as e:
                    import traceback
                    self.abort_observation()
                    err=traceback.extract_tb(e.__traceback__)[-1]
                    self.emit("error",cycle=len(self.seen),status=type(e).__name__,
                             where=Path(err.filename).name,line=err.lineno)
                    if self.count["error"]>=8:break
                await asyncio.sleep(1.1 if self.transactions else 1.32)
            self.abort_observation()
            if time.time()>=CLOSE+3645:
                while self.transactions:self.mark_unavailable()
            self.pulse("finished"if time.time()>=CLOSE and not self.transactions and
                 self.count["cycle"]>=1 and self.count["error"]<8 else "incomplete")

if __name__=="__main__":asyncio.run(Difference().run())
