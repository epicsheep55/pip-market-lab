"""Bounded public observation of cases originally deferred. No wallet control."""
import asyncio
import json
import time
from collections import Counter
from deferred_lab import (Tail,SecondaryPrices,Marks,ROOT,LIVE,OPEN,CLOSE,ORIGINAL,EXTRA,utc,load,
      source_matches,filters,gate,terms,ballot,describe,from_review,known_metadata,checked_modules,
      verify_rent,request_bars,FOCUS,HOURS,rates,safe,FILTERS,checksum,STAGED)
from stream_records import valid_rate

class Check:
    def __init__(self):
        self.tail=Tail()
        self.quote=SecondaryPrices(self.tail)
        self.spot=Marks()
        self.spot.limit=60
        self.metadata=known_metadata()
        self.next_history=0
        self.bars=0
        self.histories=set()
        self.cool={}
        self.waiting=[]
        self.heartbeat=0
        self.latest=None
        self.full=Counter()
        self.skips=Counter()
        self.reasons=Counter()
        self.active=0
        self.log=None
        self.last=0

    def logit(self,kind,**data):
        self.full[kind]+=1
        now=time.time()
        self.log.write(json.dumps(dict(kind=kind,saved=now,**data),allow_nan=False,separators=(',',':'))+'\n')
        self.log.flush()
        if kind in ('receipt','outcome','end','error'):
            print(utc(now),kind,data.get("cycle",""),data.get("status",""),flush=True)

    def skip(self,r,reason):
        self.skips[reason]+=1
        self.logit("skip",cycle=r['cycle'],mint=r["mint"],status=reason)

    def add(self,t):
        b=t['pair']['buy']
        for h in HOURS:
            self.waiting.append((b["sent"]+60*h,t["row"]["cycle"],t["row"],b["minimum"],h,b["raw"]))
        self.waiting.sort(key=lambda item:(item[0],item[1],item[2]["mint"]))

    async def mature(self):
        if not self.waiting:return
        trigger,cy,r,raw,h,principal=self.waiting[0]
        now=time.time()
        if now<trigger:return
        spot=None
        rate=None
        if now>trigger+45:
            sale={"status":"window unavailable"}
        elif now-self.last<5 or not self.tail.available(None,9):
            return
        else:
            sale=await self.quote.leg(r,raw,due=trigger)
            self.last=time.time()
            if sale["status"]=="busy":return
            rate=rates(load(LIVE/"status.json"))
            if sale['status']=='ok' and self.tail.available(None,8):
                spot=await self.spot.get(r,sale)
        self.logit("outcome",cycle=cy,mint=r["mint"],pair=r["pair"],horizon=h,due=trigger,principal=principal,
                 quantity=raw,status=sale["status"],measurement=sale,mark=spot,rates=rate)
        self.waiting.pop(0)

    def eligible(self,s,cur,now):
        market=source_matches(s,cur)
        if market is None:return []
        result=[]
        for r in cur["rows"]:
            if not OPEN<=r['at']<CLOSE:continue
            snap,c=market[r['mint']]
            if str(c.quote_status or "").startswith("Quote deferred"):
                why=gate(r,snap,c,s['portfolio'],cur['rates'],self.tail,now)
                self.reasons[why]+=1
                if why=="eligible":result.append((r,c))
        return sorted(result,key=lambda t:(-len(t[0]['yes']),t[0]['mint']))

    async def observe(self,cur):
        cycle=cur["cycle"]
        self.active+=1
        if cur["picked"] is not None or not cur["healthy"]or not cur["rows"]:return
        rate=cur["rates"]
        if not rate or not verify_rent(time.time()):return
        s=load(LIVE/'status.json')
        if rates(s)!=rate:return
        found=self.eligible(s,cur,time.time())
        if not found:return
        r,c=found[0]
        mint=r["mint"]
        self.logit("possible",cycle=cycle,mint=mint,eligible=[a["mint"]for a,b in found])
        now=time.time()
        if now<self.cool.get(mint,0):return self.skip(r,"same-mint cooldown")
        if now<self.next_history or self.bars>=85:return self.skip(r,"candle budget")
        if self.quote.disabled or self.quote.n>=self.quote.quota or now<self.quote.blocked_until:return self.skip(r,"price budget")
        if self.waiting and self.waiting[0][0]<=now+22:return self.skip(r,"sale priority")
        if not self.tail.available(cycle,13) or not self.tail.bar_ok(s):return self.skip(r,"primary or provider busy")
        until=min(r['at']+30,r["observed_at"]+90)
        if until-time.time()<11:return self.skip(r,"limited decision time")
        status,packet=request_bars(r,1,before=int(r["at"]//60)*60,count=36,quiet_gaps=12)
        if status!="busy":
            self.bars+=1
            self.next_history=time.time()+180
        if status=="HTTP 429":self.next_history=time.time()+1800
        if status in ("HTTP 401","HTTP 403","HTTP 418","HTTP 451"):self.next_history=CLOSE+100
        self.logit("candle",cycle=cycle,mint=mint,status=status,data=packet)
        if not packet:return self.skip(r,"price history "+status)
        by=time.time()
        if not by<until:return self.skip(r,"late price history")
        values,selected=filters(r,self.tail.rows[mint],packet,by)
        self.logit("features",cycle=cycle,mint=mint,values=values,selected=selected,at=by)
        if not selected:return
        self.cool[mint]=now+900
        k=(mint,r['token_program'])
        decimals=self.metadata.get(k)
        if decimals is None and self.tail.available(cycle,13)and until-time.time()>11:
            meta=await self.quote.meta(from_review(r),cycle)
            if meta is not None:
                decimals=meta['rows'][0]["decimals"]
                self.metadata[k]=decimals
                self.logit("units",cycle=cycle,mint=mint,decimals=decimals,program=r["token_program"],received=meta["fetched_at"])
        if decimals is None:return self.skip(r,"units unknown")
        if not self.tail.available(cycle,11)or until-time.time()<7:return self.skip(r,"no price window")
        price=terms(r,rate["sol"],FOCUS)
        size=price.principal_raw
        pair=await self.quote.pair(r,size,cycle,until)
        self.last=time.time()
        check=describe(r,rate["sol"],FOCUS,pair=pair,decimals=decimals)
        repeat=None
        status=pair["status"]
        if pair["status"]=="ok":
            status="costs" if not check['ready']else "unverified"
            if (self.tail.available(cycle,5) and valid_rate(rate,pair["buy"]["sent"]) and
                   rates(load(LIVE/'status.json'))==rate and self.last<=until):
                repeat=await ballot(r,c,s["portfolio"],pair,decimals,self.last)
                if repeat and check['ready']:
                    status="eligible"if repeat["quorum"]and repeat['gates']and repeat["risk"]else"ballot failed"
        elif pair["status"] in ("buy limited","reverse limited"):
            self.quote.blocked_until=max(self.quote.blocked_until,time.time()+1800)
        rec=dict(cycle=cycle,mint=mint,row=r,profile=FOCUS,principal=size,decimals=decimals,rate=rate,
            selected=selected,pair=pair,status=status,repeat=repeat,financial=check)
        self.logit("receipt",**rec)
        if status=="eligible":self.add(rec)

    def metrics(self):
        return dict(checked=self.active,reasons=dict(self.reasons),counts=dict(self.full),skips=dict(self.skips),
            pending=len(self.waiting),latest=self.latest,quotes=self.quote.n,bars=self.bars,marks=self.spot.n)

    async def run(self):
        checked_modules()
        files=load(ROOT/"deferred-frozen.json")
        if (files["stamp"]>=OPEN or any(checksum(ROOT/n)!=v for n,v in files['files'].items()) or
            not ORIGINAL.is_file()or EXTRA.resolve()!=EXTRA or EXTRA.exists() or
            time.time()>OPEN or OPEN-time.time()>600):raise ValueError("not ready")
        begin=time.monotonic()
        with EXTRA.open("x",encoding="utf-8",newline="\n")as self.log:
            self.logit("opened",start=OPEN,cutoff=CLOSE)
            while time.time()<=CLOSE+3646 and time.monotonic()-begin<22.5*3600:
                now=time.time()
                if now>=CLOSE and not self.waiting:break
                if now<OPEN:
                    await asyncio.sleep(min(7.,OPEN-now))
                    continue
                if (ROOT/"END_STUDY").exists()or (ROOT/"END_DEFERRED").exists():break
                try:
                    self.tail.poll()
                    if self.tail.dead:break
                    await self.mature()
                    if time.time()<CLOSE and self.latest!=self.tail.last_cycle and self.tail.last_cycle in self.tail.by:
                        self.latest=self.tail.last_cycle
                        cur=self.tail.by[self.latest]
                        if cur["saved"]>=OPEN and time.time()-cur["saved"]<=12:await self.observe(cur)
                    if now-self.heartbeat>=480:
                        self.logit("pulse",**self.metrics())
                        self.heartbeat=now
                except (ValueError,ArithmeticError,KeyError,TypeError,OSError,AttributeError,RuntimeError)as exc:
                    self.logit("error",status=type(exc).__name__,cycle=self.latest)
                    if self.full['error']>=10:break
                await asyncio.sleep(1.4 if self.waiting else 1.9)
            self.logit("end",status="finished"if time.time()>=CLOSE and not self.waiting else "incomplete",
                       **self.metrics())
if __name__=="__main__":asyncio.run(Check().run())
