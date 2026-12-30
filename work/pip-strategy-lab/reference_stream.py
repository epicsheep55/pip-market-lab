"""Foreground, finite public paper sample. Independent of the wallet-sized study."""
from __future__ import annotations
import re
from pathlib import Path
from reference_lab import *
from forward import Study,Window,known_metadata
from delayed import last_status
from prices import request_bars
from pool_marks import Marks

def verified_sources():
    checked_modules()
    path=ROOT/"reference-frozen.json"
    artifact=load(path)
    if not (artifact["at"]<OPEN and len(artifact["files"])>=6):raise ValueError("protocol")
    for name,digest in artifact["files"].items():
        if checksum(ROOT/name)!=digest:raise ValueError("version conflict")

class Experiment:
    emit=Study.emit
    record_due=Study.record_due
    def __init__(self):
        self.samples=PublicPrices()
        self.spot=Marks()
        self.spot.limit=90
        self.seen=set()
        self.started=False
        self.transactions=[]
        self.flagged=set()
        self.tail=Tail()
        self.count=Counter()
        self.history=defaultdict(list)
        self.window=Window()
        self.bar_count=0
        self.next_bar=0
        self.meta=known_metadata()
        self.last_heartbeat=0
        self.last_public=0
        self.log=None
    def add(self,r):
        key=r["mint"]
        if bad(r):self.flagged.add(key)
        data=self.history[key]
        if data and r["at"]<=data[-1]["at"]:raise ValueError("overlapping history")
        data[:]=[x for x in data if r["at"]-x["at"]<=3600]
        data.append(compact(r))
    def begin(self):
        previous,self.flagged=seed()
        for r in previous:self.add(r)
        self.tail.poll()
        self.flagged.update(self.tail.flagged)
        self.emit("seed",rows=previous,flagged=sorted(self.flagged))
        self.started=True
    def bar(self,s,r):
        now=time.time()
        last,code=last_status()
        if re.search(r"primary limited for [1-9]",str(s.get("sources",{}).get("Trade samples",""))):
            return "live provider limit",None
        if (self.bar_count>=92 or now<self.next_bar or now-last<32 or now-self.tail.last_geo<33 or
           (code=="HTTP 429"and now-last<1800)or code in ("HTTP 401","HTTP 403","HTTP 418","HTTP 451")):
            return "pacing",None
        if not off(r["cycle"],14):return "busy",None
        status,bars=request_bars(r,1,before=int(r["at"]//60)*60,count=36,quiet_gaps=11)
        if status!="busy":
            self.next_bar=time.time()+180
            self.bar_count+=1
        if status=="HTTP 429":self.next_bar=time.time()+1800
        if status in ("HTTP 401","HTTP 403","HTTP 418","HTTP 451"):self.next_bar=CLOSE+4000
        return status,bars
    def can_cover(self,price,profiles,pair,r,decimals):
        """Also sample if a current reserve changes the precise funded size."""
        if any(v["ready"]for v in profiles.values()):return True
        import cost_replay
        q=pair_quote(pair,r,decimals)
        return bool(q and not cost_replay.check(price,q))
    def original_busy(self):
        now=time.time()
        return (now-self.tail.last_public<15 or
           any(-25<=now-t<=55 for t in self.tail.due.values()))
    async def visit(self,s,entries):
        now=time.time()
        cy=s['cycle']
        self.seen.add(cy)
        additional=self.tail.flagged-self.flagged
        self.flagged.update(additional)
        tags={}
        options=[]
        for r,c in entries:
            self.add(r)
            status=screen(r,c,self.history[r["mint"]],self.flagged,now)
            tags[r['mint']]=status
            if status=="eligible":options.append((r,c))
        options.sort(key=lambda p:(-len(p[0]['yes']),p[0]["mint"]))
        self.emit('cycle',cycle=cy,at=s["at"],rows=[r for r,c in entries],screen=tags,
               added=sorted(additional),picked=options[0][0]['mint'] if options else None)
        if not options:return
        r,c=options[0]
        mint=r['mint']
        def reject(status,**kw):
            self.emit('skip',cycle=cy,mint=mint,status=status,**kw)
        if self.transactions and self.transactions[0][0]<=now+20:return reject('priority sale')
        if self.original_busy()or not off(cy,14):return reject('busy')
        if not verify_rent(now):return reject('reserve data expired')
        if self.samples.n>=self.samples.quota-2:return reject("price limit")
        if self.samples.disabled or now<self.samples.blocked_until:return reject("cooldown")
        rate=await self.samples.usd(cy)
        if not rate:return reject('price unavailable')
        if time.time()-r['at']>22 or not off(cy,12):return reject('rate late')
        try:
            p,_,equity=size(c,rate,time.time())
            request_row=dict(r,amount=p.amount,fee=p.gas_usd)
            price=terms(request_row,rate["sol"],equity=equity)
        except (ValueError,TypeError,ArithmeticError):return reject("reserve")
        key=mint,c.token_program
        decimals=self.meta.get(key)
        status,minute=self.bar(s,r)
        self.emit("candle",cycle=cy,mint=mint,status=status,minute=minute)
        meta=None
        if decimals is None or (off(cy,17) and time.time()-r["at"]<=13):
            meta=await self.samples.meta(from_review(r),cy)
            if meta:
                d=meta['rows'][0]['decimals']
                if decimals is not None and d!=decimals:return reject('units changed')
                self.meta[key]=decimals=d
        when=time.time()
        if not 0<=when-r["at"]<=25:return reject("evidence late")
        names,metrics=possible(r,self.history[mint],minute,meta,when,self.flagged)
        self.emit("features",cycle=cy,mint=mint,eligible=names,scores=metrics,
             metadata=meta,decimals=decimals,rate=rate,principal=price.principal_raw,
             headroom=float(price.best_stop_cushion_usd),amount=p.amount)
        if not names:return reject("cannot reach ten")
        if decimals is None:return reject("unknown units")
        if not off(cy,11):return reject('quote window')
        if all(self.window.cool.get((mint,name),0)>r["at"]for name in names):
            return reject("same coin cooldown")
        if not 420000<=price.principal_raw<=820000:return reject("size")
        due=min(r["at"]+30,c.observed_at+90)
        pair=await self.samples.pair(request_row,price.principal_raw,cy,due)
        by=time.time()
        if pair["status"]!="ok":return reject(pair["status"],pair=pair)
        if not off(cy,1)or by>due:return reject('changed or late',pair=pair)
        paper=await ballot(r,c,rate,pair,decimals,by)
        if not paper:return reject("unverified paper ballot",pair=pair)
        if time.time()>due:return reject("late decision",pair=pair)
        trial=evaluate_rules(paper,self.history[mint],minute,meta,received_by=by,flagged=self.flagged)
        selected=self.window.first(paper,trial)
        if set(selected)-set(names):raise ValueError('bad ceiling')
        profiles={k:describe(paper,rate["sol"],k,pair=pair,decimals=decimals)for k in PROFILES}
        ready=self.can_cover(price,profiles,pair,paper,decimals)
        rec=dict(cycle=cy,mint=mint,row=paper,at=by,selected=selected,analysis=trial,
             profiles=profiles,pair=pair,decimals=decimals,rate=rate,status=pair["status"],
             principal=price.principal_raw,watch=bool(ready and selected))
        self.emit("ticket",**rec)
        if rec["watch"]:self.record_due(rec)
    async def due(self):
        if not self.transactions:return
        now=time.time()
        when,cy,r,raw,h,principal=self.transactions[0]
        if now<when:return
        rate=spot=None
        if now>when+45:sale={"status":"window unavailable"}
        elif not off(None,13) or self.original_busy():return
        else:
            rate=await self.samples.usd()
            if not rate:sale=dict(status="rate missing")
            elif not off(None,10)or time.time()>when+41:sale=dict(status="window changed")
            else:
                sale=await self.samples.leg(r,raw,due=when)
                if sale["status"]=="busy"and time.time()<=when+31:return
                if sale["status"]=="ok"and off(None,7):spot=await self.spot.get(r,sale)
                if not off(None,1):spot=None
        self.transactions.pop(0)
        self.emit("resale",cycle=cy,mint=r["mint"],pair=r["pair"],horizon=h,due=when,
            measurement=sale,status=sale["status"],quantity=raw,principal=principal,mark=spot,rates=rate)
    def pulse(self,final=None):
        self.emit('complete'if final else 'heartbeat',counts=dict(self.count),network=self.samples.n,
            minutes=self.bar_count,marks=self.spot.n,pending=len(self.transactions),
            status=final or "collecting")
        self.last_heartbeat=time.time()
    async def run(self):
        verified_sources()
        if LEDGER.resolve()!=LEDGER or not 0<OPEN-time.time()<=600:raise ValueError("start window")
        with LEDGER.open("x",encoding="utf8",newline="\n")as self.log:
            self.emit('start',start=OPEN,end=CLOSE,study='public model only',
                 protocol=checksum(ROOT/'reference-frozen.json'))
            while time.time()<OPEN:await asyncio.sleep(min(8,OPEN-time.time()))
            self.begin()
            epoch=time.monotonic()
            while time.time()<=CLOSE+3646 and time.monotonic()-epoch<=23*3600:
                if time.time()>=CLOSE and not self.transactions:break
                if (ROOT/"END_STUDY").exists()or(ROOT/"END_REFERENCE").exists():break
                try:
                    self.tail.poll()
                    await self.due()
                    if time.time()<CLOSE:
                        s=load(LIVE/"status.json")
                        cy=s["cycle"]
                        if (cy not in self.seen and s["phase"]=="watching" and
                              4<=time.time()-s["at"]<=28.5):
                            if not inactive(s):
                                self.seen.add(cy)
                                self.emit("exclude",cycle=cy,status="no reference window")
                            else:
                                rows=discover(s)
                                if rows is not None:await self.visit(s,rows)
                                elif time.time()-s["at"]>22:
                                    self.seen.add(cy)
                                    self.emit("exclude",cycle=cy,status="unverified sources")
                    if time.time()-self.last_heartbeat>480:self.pulse()
                except (KeyError,ValueError,TypeError,ArithmeticError,OSError,RuntimeError,AttributeError)as e:
                    import traceback
                    err=traceback.extract_tb(e.__traceback__)[-1]
                    self.emit("error",cycle=len(self.seen),status=type(e).__name__,
                              where=Path(err.filename).name,line=err.lineno)
                    if self.count["error"]>=12:break
                await asyncio.sleep(1.05 if self.transactions else 1.4)
            self.pulse('finished'if time.time()>=CLOSE and not self.transactions else 'incomplete')

if __name__=="__main__":asyncio.run(Experiment().run())
