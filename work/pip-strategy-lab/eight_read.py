"""Validate the separate literal eight-dollar paper stream, reprice only recorded sizes."""
from __future__ import annotations
import re
from eight_stream import *
from stream_records import audit_row,verified_sale,isolated_block
from portfolio_study import price_sale,lead
from archives import Archive
from strategy import market_key

class Receipts:
    def __init__(self,strict=True):
        self.lanes=[Upstream(SMALL),Upstream(PRIOR)]
        self.sources=[iter(events(x.path))for x in self.lanes]if strict else[]
        self.head=[next(s,None)for s in self.sources]
        self.strict=strict
        self.count=Counter()
        self.screens=Counter()
        self.skips=Counter()
        self.excluded=Counter()
        self.errors=Counter()
        self.candidates={}
        self.second={}
        self.start=self.last=0
        self.origin=None
        self.complete=self.beat=None
        self.tickets={}
        self.features={}
        self.sales={}
        self.rates={}
        self.samples={}
        self.trials={}
        self.rows={}
        self.pending={}
        self.finished=set()
        self.cool={}
        self.after=0
        self.known=known_metadata()
        self.cycles=set()
        self.window=Window()
        self.warn=set()
        self.digest=verified()if strict else "test"
    def align(self,when):
        for i,lane in enumerate(self.lanes):
            while self.head[i] and self.head[i]["saved"]<=when:
                lane.ingest(self.head[i])
                self.head[i]=next(self.sources[i],None)
            self.warn.update(lane.warn)
    def feed(self,x):
        k=x["kind"]
        ts=x["saved"]
        fail_unless(self.complete is None and finite(ts)and ts>=self.last,"receipt time")
        self.count[k]+=1
        self.last=ts
        if k=="start":
            fail_unless(OPEN-600<=ts<OPEN and not self.start and x["start"]==OPEN and x["end"]==CLOSE
                    and x["protocol"]==self.digest,"start receipt")
            self.start=ts
            return
        fail_unless(self.start and ts>=OPEN,"receipt before start")
        if k in ("heartbeat","complete"):
            fail_unless(0<=x["network"]<=176 and x["minutes"]==0 and 0<=x["marks"]<=44 and
                    x["pending"]==len(self.pending),"request caps")
            self.beat=x
            if k=="complete":
                self.complete=x["status"]
                if self.complete=="finished":
                    fail_unless(ts>=CLOSE and not self.pending and
                          set(self.candidates)==self.finished,"unfinished records")
            return
        if k=="error":
            self.errors[x["status"]]+=1
            return
        cy=x["cycle"]
        if k=="exclude":
            self.excluded[x["status"]]+=1
            return
        if k=="cycle":
            fail_unless(cy not in self.cycles and 0<=ts-x["at"]<=36 and x["at"]<=x["cut"]<=ts,
                    "duplicate or late observation")
            self.cycles.add(cy)
            self.screens.update(x["screen"].values())
            if self.strict:self.align(x["cut"])
            lane=self.lanes[0]
            if self.strict:
                fail_unless(all(l.matched(cy)for l in self.lanes)and
                     {r["mint"]for r in lane.current["rows"]if OPEN<=r["at"]<CLOSE}==set(x["screen"]),
                     "missing earlier review")
            options=[]
            for r in lane.current["rows"]:
                m=r["mint"]
                if x["screen"].get(m)!="eligible":continue
                audit_row(r,OPEN,CLOSE)
                fail_unless(all(t.current["picked"]is None for t in self.lanes)
                      and lane.current["screen"][m]=="asset pacing"and 180<=x["cut"]-lane.sampled[m]<=960
                      and r["problem"]in ("impact","route","unavailable") and STILL<=set(r["yes"])
                      and "MACRO_CHIEF"not in r["yes"]and r["reference_only"]and not r["route_valid"]
                      and not r["impact_ok"]and not bad(r)and m not in self.warn,"ineligible control")
                options.append(r)
            if not options:
                fail_unless(not x["picked"],"wrong market")
                return
            first=min(options,key=lambda r:(-len(r["yes"]),r["mint"]))
            m=x["picked"]
            fail_unless(m==first["mint"],"selection order")
            self.candidates[cy,m]=dict(row={a:b for a,b in first.items()if a!="problem"},
                 cut=x["cut"],earlier=first["problem"],hist=lane.history[m].copy(),warn=self.warn.copy())
            return
        m=x["mint"]
        key=cy,m
        if k=="resale":
            entry=(*key,x["principal"])
            lot=(*entry,x["horizon"])
            fail_unless(lot in self.pending and self.pending[lot]==x["due"]and lot not in self.sales,
                         "unknown sale")
            verified_sale(x,self.tickets[entry])
            if x["status"]=="ok":
                fail_unless(x["rates"]["sent"]>=x["due"]and valid(x["rates"],x["measurement"]["sent"])
                      and x["measurement"]["received"]<=CLOSE+3645,"exit timing")
            self.sales[lot]=x
            self.pending.pop(lot)
            return
        fail_unless(key in self.candidates and key not in self.finished,"unmatched observation")
        c=self.candidates[key]
        raw=c['row']
        if k=="skip":
            self.finished.add(key)
            self.skips[x["status"]]+=1
            self.second[key]=x["status"]
            if "pair"in x:
                b=x["pair"].get("buy",{}).get("sent")
                if b:
                    fail_unless(self.features[key]["saved"]<=b<=ts,"price ordering")
                    self.after=max(self.after,b+240)
                    self.cool[m]=max(self.cool[m],b+900)
            return
        if k=="sample":
            proof=score(raw,c["hist"],c["cut"],c["warn"])
            fail_unless(x["problem"]==c["earlier"]and ts>=self.after and ts>=self.cool.get(m,0)
                and key not in self.samples and x["eligible"]and x["eligible"]==ceiling(raw,proof)
                and OPEN<=raw["at"]<=c["cut"]<=ts<CLOSE,"precheck or spacing")
            if self.strict:
                fail_unless(re.fullmatch("[0-9a-f]{64}",x["evidence_hash"])and
                            fingerprint(x["metrics"])==x["metrics_hash"],"metric source")
                restore(raw,x["metrics"],c["cut"])
            self.samples[key]=x
            self.cool[m]=ts+900
            self.after=ts+240
            return
        fail_unless(key in self.samples,"unplanned rate")
        if k=="rate":
            rate=x["rate"]
            if self.origin is None:self.origin=rate["sol"]
            fail_unless(self.samples[key]["saved"]<=rate["sent"]<=ts and valid(rate,ts)and
                        self.origin==x["origin"]and key not in self.rates,"rate timing")
            self.rates[key]=rate
            return
        rate=self.rates[key]
        book=base(self.origin,rate["sol"])
        if k=="features":
            key0=m,raw["token_program"]
            d=x["metadata"]
            if d is not None:
                fail_unless(rate["at"]<=d["at"]<=ts and (d["id"],d["tokenProgram"])==key0
                  and type(d["decimals"])is int and 0<=d["decimals"]<=18 and
                  self.known.setdefault(key0,d["decimals"])==d["decimals"],"asset metadata")
            fail_unless(self.known.get(key0)==x["decimals"],"unit change")
            row=dict(raw,amount=x["amount"])
            _,p,_,_=allocate(book,row,True,ts)
            fail_unless(key not in self.features and .42<=x["amount"]<=.80 and p.principal_raw==x["principal"]
               and x["policies"]==costs(book,row,p.principal_raw,ts) and x["policies"]["shared"]["accepted"]
               and x["hint"]==hint(raw,True),"budget mismatch")
            if self.strict:
                src=restore(raw,self.samples[key]["metrics"],c["cut"])
                _,plan,_,_,price,_,_=request_plan(self.origin,rate,raw,src,rate["at"])
                fail_unless(row["amount"]==plan.amount and price.principal_raw==x["principal"],
                           "unproven original plan")
            self.features[key]=x
            return
        fail_unless(k=="ticket"and x["status"]=="ok"and key in self.features,"unrecognized receipt")
        f=self.features[key]
        r=x["row"]
        t=x["at"]
        pair=x["pair"]
        b=pair["buy"]
        s=pair["reverse"]
        audit_row(r,OPEN,CLOSE)
        q=pair_quote(pair,r,x["decimals"])
        fail_unless(q and x["decimals"]==f["decimals"]and q.principal_raw==f["principal"]==x["principal"]
                  and f["saved"]<=b["sent"]<=s["received"]<=t<=x["completed"]<=ts and valid(rate,t)and valid(rate,b["sent"])
                  and all(0<=z["received"]-z["sent"]<=6 for z in (b,s))
                  and x["completed"]<=min(raw["at"]+30,raw["observed_at"]+90)and x["completed"]<CLOSE and x["rate"]==rate
                  and q.principal_raw<D(str(raw["reference_amount"]))*model.MICRO,"time or amount")
        fail_unless(all(r[k]==v for k,v in raw.items()if k not in ("yes","approved","route_valid"))
                  and (set(r["yes"])&(SLOTS|FLOWS))<=set(raw["yes"])and r["simulation"]is True
                  and r["route_valid"]is True and r["amount"]==f["amount"]
                  and r["entry_quote_raw"]==q.principal_raw and r["tokens_quote_raw"]==q.buy_min_raw
                  and r["return_quote_raw"]==q.reverse_min_raw and r["quote_at"]==b["received"]
                  and r["exit_quote_at"]==s["received"]and r["impact_pct"]==max(b["impact"],s["impact"]),
                    "inconsistent quote or ballot")
        proof=score(r,c["hist"],t,c["warn"])
        if self.strict:
            src=restore(raw,self.samples[key]["metrics"],t)
            result=asyncio.run(evaluate_at(self.origin,raw,src,c["hist"],c["warn"],rate,pair,x["decimals"],t))
            fail_unless(result and result==(r,proof,x["policies"]),"replayed voter or budget mismatch")
        picked=self.window.first(r,proof)
        a=costs(book,r,q.principal_raw,t,q)
        watch=bool(picked and any(z["accepted"]for z in a.values()))
        fail_unless(proof==x["analysis"]and x["policies"]==a and x["selected"]==picked
                  and set(picked)<=set(self.samples[key]["eligible"])and x["watch"]==watch,
                    "inconsistent admission")
        self.tickets[(*key,q.principal_raw)]=x
        self.rows[key]=r
        self.trials[key]=x
        self.after=max(self.after,b["sent"]+240)
        self.cool[m]=max(self.cool[m],b["sent"]+900)
        self.finished.add(key)
        if watch:
            for h in HORIZONS:self.pending[(*key,q.principal_raw,h)]=b["sent"]+60*h

def capture(at=None):
    a=Receipts()
    limit=at if at is not None else time.time()
    if LEDGER.is_file():
        for x in events(LEDGER):
            if x["saved"]>limit:break
            a.feed(x)
    return a

def simulate(a,h,rule,policy,at,archive):
    """Run the one-position book. No balance is released on a failed measurement."""
    fail_unless(h in HORIZONS and policy in POLICIES and rule in RULES,"policy")
    origin=a.origin
    opening=base(origin,origin)if origin else None
    book=opening
    rows=[]
    declines=Counter()
    pending=[]
    closed=[]
    nominations=passed=0
    for key,t in sorted(a.tickets.items(),key=lambda p:p[1]["saved"]):
        if t["saved"]>at:continue
        decision=t["analysis"]["rules"][rule]
        passed+=decision["quorum"]
        if rule not in t["selected"]:continue
        nominations+=1
        if pending:declines["unresolved"]+=1;continue
        if not t["watch"]:declines["no planned measurement"]+=1;continue
        r=t["row"]
        sent=t["pair"]["buy"]["sent"]
        if sent<book.at:declines["overlap"]+=1;continue
        temp=replace(book,sol_usd=D(str(t["rate"]["sol"])))
        q=pair_quote(t["pair"],r,t["decimals"])
        fail_unless(q and q.principal_raw==t["principal"],"quantity")
        try:
            bought,x,setup=assess(temp,r,q.principal_raw,t["at"],policy,q)
        except (ValueError,ArithmeticError)as e:
            declines[str(e)]+=1
            continue
        lot=bought.lot(r["mint"])
        fail_unless(lot.basis_usd==x.basis_usd and x.basis_usd+setup<=CAP,"purchase")
        e=dict(coin=r["label"],mint=r["mint"],at=sent,cycle=r["cycle"],
            quantity=q.buy_min_raw,principal=q.principal_raw,yes=decision["count"],
            first=float(x.basis_usd+setup),paid_setup=float(setup),
            locked=float((bought.tied_lamports-temp.tied_lamports)*temp.sol_usd/model.LAMPORTS),
            fees=float((bought.fees_lamports-temp.fees_lamports)*temp.sol_usd/model.LAMPORTS),
            block=isolated_block(sent,sent+h*60+45),net=None,stress=None)
        rows.append(e)
        result=a.sales.get((*key,h))
        after,why=price_sale(result,t,bought,r,at,archive,h)
        e["status"]=why
        if after is None:
            pending.append(e)
            book=bought
            continue
        gross=D(result["measurement"]["minimum"])/model.MICRO
        net=after.realized_usd-book.realized_usd
        fee=after.sol_usd*model.FEE_CAP/model.LAMPORTS
        fail_unless(not after.lots and abs(net-(gross-x.basis_usd-setup-fee))<D("1e-12"),"cash mismatch")
        e.update(net=float(net),stress=float(net-gross/100),proceeds=float(gross),fees=e["fees"]+float(fee))
        closed.append(e)
        book=after
    # A comparable control must be measured on exactly these same priced observations.
    # Final verification is paired in pair_controls() after the control ledger is available.
    report=lead(closed,pending,dict(comparable=bool(a.complete=="finished"and a.strict)),"8.00",h,rule)
    report["main"]=rule==MAIN and h==15 and policy=="shared"
    report["lead"]=False
    mark=None
    if book:
        fail_unless(opening.lamports-book.lamports==book.tied_lamports+book.fees_lamports,
                    "lamport mismatch")
        if not pending:
            mark=float(book.cash_equity_usd-opening.cash_equity_usd-book.realized_usd)
    return dict(approach=rule,policy=policy,horizon=h,quorums=passed,nominated=nominations,
         bought=len(rows),unresolved=len(pending),fees=sum(x["fees"]for x in rows),
         locked=sum(x["locked"]for x in rows),entries=rows,declines=dict(declines),
         sol_change=mark,**report)

def pair_controls(a,books):
    """A within-sample control only, never a claim of complete live coverage."""
    clean=bool(a.strict and a.complete=="finished"and not a.pending and not a.errors
               and a.tickets and set(a.candidates)==a.finished)
    for row in books:
        def same(name,mode):
            return next(b for b in books if b["approach"]==name and b["policy"]==mode
                        and b["horizon"]==row["horizon"])
        baseline=same("pip",row["policy"])
        control=bool(clean and baseline["unresolved"]==0 and baseline["closed"]==baseline["bought"])
        p=baseline["net"]or 0.
        outcome=row["net"]or 0.
        row["control_net"]=p if control else None
        row["criteria"].update(verified_control=control,beats_control=control and outcome>p)
        row["lead"]=all(row["criteria"].values())
    return books

def summary(a=None,at=None):
    by=time.time()if at is None else at
    a=capture(by)if a is None else a
    data=Archive()
    books=[simulate(a,h,k,p,by,data)for h in HORIZONS for k in RULES for p in POLICIES]
    pair_controls(a,books)
    funds={p:sum(x["policies"][p]["accepted"]for x in a.features.values())for p in POLICIES}
    available={p:sum(x["policies"][p]["accepted"]for x in a.tickets.values())for p in POLICIES}
    return dict(start=OPEN,end=CLOSE,first=a.start,last=a.last,complete=a.complete,
      reviews=sum(a.screens.values()),cycles=len(a.cycles),screen=dict(a.screens),excluded=dict(a.excluded),
      errors=dict(a.errors),misses=dict(a.skips),samples=len(a.samples),prices=len(a.features),
      pairs=len(a.tickets),quorums=sum(any(y["quorum"]for y in x["analysis"]["rules"].values())for x in a.tickets.values()),
      watched=sum(x["watch"]for x in a.tickets.values()),sales=len(a.sales),pending=len(a.pending),
      baseline=a.origin,headroom=funds,affordable=available,books=books,
      protocol=checksum(ROOT/"eight-frozen.json")if a.strict else None)
