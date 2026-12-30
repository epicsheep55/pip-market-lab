"""Controlled cost-allocation replay. Numerical books only, never signed transactions."""
from __future__ import annotations
from collections import Counter
from decimal import Decimal as D
from dataclasses import replace
from statistics import median
from records import ROOT,load,utc,finite,GATES,SLOTS,VETOES
from participation import ballot,START,END,TIMES
from snapshot_rules import backtest,NAMES
from carry import History,projected_quote,guarded_envelope
from paths import path_test
from portfolio_study import new_size,initial,attempt,inputs,model
from portfolio_study import price_sale,lead
from archives import Archive
from hourly_study import reserve
from wallet_model import WSOL,pair_quote
from stream_records import fail_unless,valid_rate,isolated_block,audit
from strategy import bad,PRIMARY
from reference_evidence import capture as public
from smaller_evidence import capture as smaller
def sources(at):
    yield "wallet",audit()
    yield "public",public(at)
    yield "smaller",smaller(at)
from freeze import checksum

NAMES=dict(NAMES,early="Early trend",pullback="Pullback")
COSTS=("original","shared")
DOLLAR="8.00"

def nominate(raw,at,signals):
    b=ballot(raw,signals,at)
    out={name:arm for name,arm in signals["rules"].items()if name in NAMES}
    out.update(b["rules"])
    for key,arm in out.items():
        if arm["admission"]:
            fail_unless(10<=arm["count"]<=12 and arm["quorum"]and GATES<=set(raw["yes"])and
                    not bad(raw)and not signals["adverse"]and raw.get("route_valid")is True,"Unsupported signal")
    return out

def allocate(book,r,shared,at):
    """Proposed size. Return a trial book. Nothing committed until an accepted price."""
    if type(shared)is not bool or book.lots:raise ValueError("account state")
    cap=min(D(".80"),book.cash_equity_usd/10)
    approved,setup=reserve("shared8"if shared else DOLLAR,book,r)
    args=inputs(r,DOLLAR)
    # new_size accounts for native floor, fee and both potential accounts.
    maximum=new_size(r,DOLLAR,approved)
    probe=approved.size(r["mint"],D(".42"),at,**args)
    charge=probe.basis_usd-D(probe.principal_raw)/model.MICRO
    raw=min(maximum,int((cap-setup-charge)*model.MICRO))
    if raw<420000:raise ValueError("below minimum")
    plan=approved.size(r["mint"],D(raw)/model.MICRO,at,**args)
    if plan.principal_raw!=raw or plan.basis_usd+setup>cap:raise ValueError("total cap")
    if plan.best_stop_cushion_usd<=0:raise ValueError("stop margin")
    return approved,plan,setup,cap

def timed_quote(o,r,book,plan,stamp):
    key=r["cycle"],r["mint"],plan.principal_raw
    t=o.tickets.get(key)
    if not t:
        if any(k[:2]==key[:2]for k in o.tickets):raise ValueError("different quantity")
        raise ValueError("no price requested")
    if t["saved"]>stamp or t["status"]!="ok":raise ValueError("pair missing")
    fail_unless(t["row"]==r,"wrong opening review")
    q=pair_quote(t["pair"],r,t["decimals"])
    if q is None or q.principal_raw!=plan.principal_raw:raise ValueError("pair mismatch")
    sent=t["pair"]["buy"]["sent"]
    if not valid_rate(t["rate"],sent)or D(str(t["rate"]["sol"]))!=book.sol_usd:raise ValueError("conversion time")
    return q,t,sent,t["pair"]["reverse"]["received"]

def old_exit(data,book,r,q,h,envelope):
    lot=book.lot(r["mint"])
    rows=data.bars_for(r,h)
    entry=dict(at=r["at"],price=r["price"],room=True,expected=r["price"]*lot.raw/10**lot.decimals,
        debit=float(lot.basis_usd),sale_base=q.reverse_min_raw/1e6,
        locked=float(book.sol_usd*lot.token_rent/model.LAMPORTS),
        fee=float(book.sol_usd*model.FEE_CAP/model.LAMPORTS),
        principal=q.principal_raw/1e6)
    if envelope:e=guarded_envelope(entry,rows,data.envelope(r,h),h)
    else:e=path_test(entry,rows,h)
    if not e.get("known"):return None,e["status"],None,None
    when=e["when"]
    price=D(str(rows[when-60]["l"if e["status"]=="stop"else"c"]))
    raw=int(q.reverse_min_raw*price/D(str(r["price"])))
    try:
        settled=book.mark(r['mint'],price,when).sell(r['mint'],lot.raw,raw,when,horizon=e["status"]=="fixed",
            uses_wsol=r["quote_mint"]==WSOL)
    except (ValueError,ArithmeticError):
        return None,"sale check",None,None
    return settled,e["status"],raw,when

def new_exit(data,o,t,book,r,q,h,as_of):
    row=o.sales.get((r["cycle"],r["mint"],q.principal_raw,h))
    after,why=price_sale(row,t,book,r,as_of,data,h)
    if after is None:return None,why,None,None
    return after,why,row["measurement"]["minimum"],row["mark"]["received"]

def older_candidates(hist):
    rows=[]
    for x in backtest():
        v=hist.by[x["mint"],x["cycle"]]
        fail_unless(hist.decimals[v["mint"],v['token_program']]==6,"token units")
        rows.append(dict(row=v,sol=round(v["fee"]*20_000,6),at=v["at"],
                   arms=nominate(v,v["at"],x["trial"])))
    return sorted(rows,key=lambda c:(c["at"],c["row"]["mint"]))

def later_candidates(stream,now,h):
    rows=[]
    for k,t in stream.trials.items():
        if t["saved"]>now:continue
        v=stream.rows[k]
        if not START<=v["at"]<=t["at"]<END-h*60-45:continue
        rt=stream.scans[k[0]]["rates"]
        sol=rt["sol"]if rt and finite(rt.get("sol"))and 1<rt["sol"]<10_000 else None
        rows.append(dict(row=v,sol=sol,at=t["at"],arms=nominate(v,t["at"],t["analysis"])))
    return sorted(rows,key=lambda c:(c["at"],c["row"]["mint"]))

def terminal(book,rows):
    missing=dict(accounts=None,allowance=None,returned=None,flat_cash=None,flat_stress=None,returned_net=None,returned_stress=None)
    if not rows or book.lots or any(r.get("net")is None for r in rows):return missing
    n=len(book.token_accounts)+int(book.has_wsol)
    charge=model.FEE_CAP*n
    if n<1 or book.lamports-charge<model.GAS_RESERVE:return missing
    original=sum(v["deposit"]for v in rows)
    gross=float(D(book.tied_lamports)*book.sol_usd/model.LAMPORTS)
    fee=float(D(charge)*book.sol_usd/model.LAMPORTS)
    net=sum(v["net"]for v in rows)
    stressed=sum(v["stress"]for v in rows)
    return dict(accounts=n,allowance=fee,returned=gross,flat_cash=net+original-fee,flat_stress=stressed+original-fee,
               returned_net=net+gross-fee,returned_stress=stressed+gross-fee)

def simulate(name,tape,history,rule,cost,h,*,cut,stream=None,envelope=False):
    fail_unless(rule in NAMES and cost in COSTS and h in TIMES and (not envelope or stream is None),"Rules")
    pivot=next((r['sol']for r in tape if r['sol']is not None),None)
    opening=initial(DOLLAR,[],pivot or 60)
    book=opening
    used=set()
    cooldown={}
    declines=Counter()
    picks=[]
    entries=[]
    closed=[]
    pending=[]
    passed=met=0
    until=0
    for x in tape:
        v=x["row"]
        stamp=x["at"]
        test=x["arms"].get(rule)
        if not test:continue
        met+=test["quorum"]
        if not test["admission"]:continue
        passed+=1
        mint=v["mint"]
        key=mint,int(v["at"]//300)
        if key in used:continue
        used.add(key)
        if v["at"]<cooldown.get(mint,0):continue
        cooldown[mint]=v["at"]+900
        picks.append(v["cycle"])
        if pending:declines["unresolved holding"]+=1;continue
        if stamp<until:declines["occupied"]+=1;continue
        if x["sol"]is None:declines["missing SOL price"]+=1;continue
        before=replace(book,sol_usd=D(str(x["sol"])))
        try:
            proposed,plan,setup,cap=allocate(before,v,cost=="shared",stamp)
            if stream is None:
                q=projected_quote(v,plan.principal_raw,6)
                sent=opened=stamp
            else:
                q,t,sent,opened=timed_quote(stream,v,proposed,plan,cut)
                if not START<=sent<END-h*60-45:raise ValueError("outside window")
                if sent<until:raise ValueError("entry overlap")
            bought=attempt(proposed,v,DOLLAR,q,opened)
        except (ValueError,ArithmeticError)as e:
            declines[str(e)]+=1
            continue
        lot=bought.lot(mint)
        fail_unless(lot.basis_usd==plan.basis_usd and lot.basis_usd+setup<=cap,"debit")
        deposits=bought.tied_lamports-before.tied_lamports
        fees=bought.fees_lamports-before.fees_lamports
        unit=before.sol_usd/model.LAMPORTS
        event=dict(cycle=v["cycle"],mint=mint,coin=v["label"],at=stamp,yes=test["count"],
             account=cost,setup=float(setup),principal=q.principal_raw,minimum=q.buy_min_raw,
             basis=float(lot.basis_usd),all_in=float(lot.basis_usd+setup),
             cap=float(cap),deposit=float(unit*deposits),fees=float(unit*fees),
             block=isolated_block(sent,sent+h*60+45)if stream is not None else None,net=None,stress=None)
        entries.append(event)
        if stream is None:
            after,why,out,when=old_exit(history,bought,v,q,h,envelope)
        else:
            after,why,out,when=new_exit(history,stream,t,bought,v,q,h,cut)
        event["status"]=why
        if after is None:
            pending.append(event)
            book=bought
            continue
        net=after.realized_usd-book.realized_usd
        whole=D(out)/model.MICRO-lot.basis_usd-setup-after.sol_usd*model.FEE_CAP/model.LAMPORTS
        fail_unless(abs(net-whole)<D("1e-12")and not after.lots,"settlement")
        event.update(net=float(net),stress=float(net-D(out)/100_000_000),sale=out,at_exit=when,
              fees=event["fees"]+float(after.sol_usd*model.FEE_CAP/model.LAMPORTS))
        closed.append(event)
        until=when
        book=after
    flags=lead(closed,pending,dict(comparable=False),DOLLAR,h,rule)
    fail_unless(opening.lamports-book.lamports==book.fees_lamports+book.tied_lamports,"gas conservation")
    fail_unless(opening.usdc_raw-book.usdc_raw==sum(v['principal']-v.get('sale',0)for v in entries),"cash conservation")
    fail_unless(sum(e['setup']>0 for e in entries)<=1 and len(entries)==len(closed)+len(pending)
                and len(book.lots)==len(pending)<=1,"repeated setup")
    recon=sum(e["net"]for e in closed)-sum(e["setup"]for e in pending)
    fail_unless(abs(recon-float(book.realized_usd))<1e-8,"incorrect cash result")
    return dict(study=name,rule=rule,account=cost,minutes=h,path="bounded"if envelope else "strict",
        observations=len(tape),votes=met,admissions=passed,picks=picks,entered=len(entries),closed=len(closed),
        unresolved=len(pending),positive=flags["positive"],
        net=flags["net"]if not pending else None,stress=flags["stress"]if not pending else None,
        setup=sum(v["setup"]for v in entries),fees=sum(v["fees"]for v in entries),
        deposits=sum(v["deposit"]for v in entries),remaining=sum(e["principal"]for e in pending)/model.MICRO,
        no_recovery=(flags["net"]or 0)-sum(v["all_in"]for v in pending)if entries else None,
        begin=float(opening.cash_equity_usd),blocked=dict(declines),details=entries,
        lamports=book.lamports,usdc_raw=book.usdc_raw,lead=flags["lead"],release=terminal(book,entries))

def compare(d):
    at=d["generated"]
    market=Archive()
    hist=History(d["design"]["cases"],market)
    order=older_candidates(hist)
    runs=[]
    for h in TIMES:
        for envelope in [False,True]:
            for label in NAMES:
                for option in COSTS:
                    runs.append(simulate("Historical",order,hist,label,option,h,cut=at,envelope=envelope))
    if at>=START:
        for src,obs in sources(at):
            for h in TIMES:
                tape=later_candidates(obs,at,h)
                subset=tuple(NAMES)if src=="smaller"else ("pip",PRIMARY,"pool_continuity","early","pullback")
                for label in subset:
                    for option in COSTS:
                        runs.append(simulate(src,tape,market,label,option,h,cut=at,stream=obs))
    return dict(start=START,end=END,labels=NAMES,rows=runs)

def verified():
    doc=load(ROOT/"shared-frozen.json")
    fail_unless(doc["at"]<START and doc["end"]==END and doc["start"]==START and
        doc["files"]=={name:checksum(ROOT/name)for name in doc["files"]},"Shared account study changed")
    return checksum(ROOT/"shared-frozen.json")
