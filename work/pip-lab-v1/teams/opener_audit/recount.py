"""Separate set-based reference and exact-input count. Save aggregates only."""
from collections import Counter,defaultdict
from datetime import datetime,UTC
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as src
from check import require,digest,safe,OWN,proj,memory,write_once

def precheck():
    require(src.pins()==json.loads(safe(OWN/"Seal.json"))["pins"],"sealed assumptions")
    return dict(first=digest(OWN/"Seal.json"),scope=digest(OWN/"Recount.md"),code=digest(Path(__file__)))

def unpack(k,fields):
    for table in proj.table.read(k):
        memory()
        for rows in table.select(fields.split()).to_batches(max_chunksize=5000):
            yield from zip(*(column.to_pylist() for column in rows.columns),strict=True)
        del table

def rounded(value,basis):
    quotient,tail=divmod(value*basis,10000)
    return quotient+bool(tail)

def decide(last,now):
    if last is None:return "no_predecessor"
    prior_key,_,prior_end,old_rates,old_good=last
    tx,initial,_,rates,good=now
    if prior_key==tx:return "same_transaction"
    if not good or not old_good:return "event_exception"
    if initial!=prior_end:return "reserve_change"
    return "priced" if rates==old_rates else "rate_change"

def recount():
    sealed=precheck()
    require(sealed==json.loads(safe(OWN/"Recount-seal.json"))["pins"],"recount seal")
    trades=unpack("o","ts slot idx seq venue failed migration_pool pool mint pool_base_mint pool_quote_mint token_2022 side multi_hop")
    details=unpack("d","slot idx seq venue instruction r1_exact r2_exact r3_exact token_amount_exact quote_amount_exact quote_with_lp_fee user_quote_amount lp_fee protocol_fee creator_fee cashback lp_fee_bps protocol_fee_bps creator_fee_bps cashback_bps")
    d=next(details)
    signals=defaultdict(set)
    slots=defaultdict(set)
    flags={}
    last={}
    references={"buy":{},"sell":{}}
    all_quality=Counter()
    overlap=Counter()
    early_quality=Counter()
    comparisons=Counter()
    paired=Counter()
    outcomes=defaultdict(Counter)
    pre_events=0
    pre_slot_count=pre_tx_count=0
    previous_key=()
    for t in trades:
        ts,slot,idx,seq,market,failed,migration,pool,mint,base,quote,new,side,route=t
        offset=ts-1792022400
        if offset<300 or offset>=3000 or market!="pumpswap" or failed or migration is not True:continue
        target=(slot,idx,seq)
        while d[:3]<target:d=next(details)
        require(d[:3]==target and d[3]=="pumpswap","detail key")
        method,x,y,v,a,q,w,u,lp,prot,creator,cash,lr,pr,cr,kr=d[4:]
        require(bool(mint and pool) and mint==base and quote==src.WSOL and min(x,y,y+v)>0,"migration universe")
        tx=target[:2]
        buy=side=="buy"
        exact=buy and method not in ("buy","buy_v2")
        paid=lp+prot+creator+cash
        observed=u if exact else q
        vector=(lr,pr,cr,kr)
        nominal=q*10000//(10000+lr+pr+cr+kr) if exact else q
        calc=tuple(rounded(rate,nominal) for rate in vector)
        amounts_match=calc==(lp,prot,creator,cash)
        provisional=nominal
        if exact:
            leftover=q-sum(calc)
            if leftover<provisional:provisional=leftover
        residual=q-u-paid if exact else u-q-paid if buy else u-q+paid
        require((residual==0 or (exact and residual==1)) and w==observed+(lp if buy else -lp),"amount identity")
        failure=(not amounts_match or provisional!=observed)
        zero=not a or not observed or not q
        tag="formula" if failure else "remainder" if residual else "multi" if route else "zero" if zero else "none"
        all_quality[tag]+=1
        if exact:
            comparisons["events"]+=1
            if amounts_match:
                require(provisional==min(u+residual,nominal),"gross and residual")
                comparisons["matching_components"]+=1
                comparisons["known_remainder_with_basis_cap"]+=int(residual and nominal<u+residual)
                comparisons["known_remainder_without_basis_cap"]+=int(residual and nominal>=u+residual)
                comparisons["matched_components_gross_change"]+=int(provisional!=observed)
                comparisons["matched_components_gross_change_without_remainder"]+=int(provisional!=observed and not residual)
            comparisons["residual"]+=int(bool(residual))
            comparisons["remainder_also_formula"]+=int(bool(residual and failure))
            comparisons["remainder_also_route"]+=int(bool(residual and route))
            combined=tuple(k for k,flag in [("fee_difference",not amounts_match),("gross_difference",provisional!=observed),("remainder",residual),("route",route),("zero",zero)] if flag)
            overlap["/".join(combined) or "none"]+=1
        if offset<600:
            slots[pool].add(slot)
            signals[pool].add(tx)
            flags[pool]=new
            early_quality[tag]+=1
            pre_events+=1
            if previous_key!=tx:
                pre_slot_count+=int(previous_key[:1]!=tx[:1])
                pre_tx_count+=1
                previous_key=tx
        following=(x-a if buy else x+a,y+v+(w if buy else -w))
        current=(tx,(x,y+v),following,vector,tag=="none")
        if pool in slots:
            key="buy" if 605<=offset<665 else "sell" if 1505<=offset<1565 else None
            if key and pool not in references[key]:
                references[key][pool]=decide(last.get(pool),current)
        last[pool]=current
    highest=max(len(s) for s in slots.values())
    contenders=[k for k,s in slots.items() if len(s)==highest]
    best=max(len(signals[k]) for k in contenders)
    top=[k for k in contenders if len(signals[k])==best]
    winner=min(top)
    for pool in slots:
        b=references["buy"].get(pool,"absent")
        s=references["sell"].get(pool,"absent")
        outcomes["buy"][b]+=1
        outcomes["sell"][s]+=1
        paired[b+"/"+s]+=1
    choice=dict(choices=len(slots),modern=sum(flags.values()),preselection_events=pre_events,
                pre_slots=sum(map(len,slots.values())),pre_transactions=sum(map(len,signals.values())),
                unique_active_slots=pre_slot_count,unique_transactions=pre_tx_count,lead_slots_ties=len(contenders),
                lead_joint_ties=len(top),lead=dict(slots=highest,transactions=best,modern=flags[winner],
                references={k:q.get(winner,"absent") for k,q in references.items()}))
    require(sealed==precheck(),"recount inputs")
    original=json.loads(safe(OWN/"Receipt.json"))
    select=original["selection"]
    require(all(select["ranking"][k]==v for k,v in choice.items()),"selection checks")
    require(early_quality==Counter(select["ranking"]["event_quality"]) and all_quality==Counter(original["groups"]),"tag disagreement")
    require(all(z==Counter(select["quotes"][k]) for k,z in outcomes.items()) and paired==Counter(select["paired_quality"]),"references")
    require(comparisons["matched_components_gross_change"]==original["amounts"]["input"]["correct_fees_wrong_gross"],"gross checks")
    return dict(seal=digest(OWN/"Recount-seal.json"),receipt=digest(OWN/"Receipt.json"),ranking=choice,
                all_quality=all_quality,pre_quality=early_quality,both_references=paired,exact_overlaps=overlap,exact_input=comparisons)

if __name__=="__main__":
    if sys.argv[1:]==["seal"]:write_once(OWN/"Recount-seal.json",dict(utc=datetime.now(UTC).isoformat(),pins=precheck()))
    elif sys.argv[1:]==["check"]:
        write_once(OWN/"Recount.json",recount())
        print("Working set peak",memory())
    else:raise ValueError("seal or check")
