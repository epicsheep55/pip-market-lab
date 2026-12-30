"""Supplementary aggregate cross-check on same projection, including zero-quote sells."""
import json
import sys
from pathlib import Path
from itertools import groupby
from collections import Counter,defaultdict
from datetime import datetime,UTC
sys.path.insert(0,str(Path(__file__).resolve().parent))
import audit as src
from columns import read,fetch,sha,encode
from audit import check,memory,FOLDER,localhash
FIRST="36bfa0135941ae1c11f87ad379655b8d116de329fcd013b754bd9e27554cd31b"
NOTE="0ae42d7d776b41e19c00fcf1969b60f5356435964c39a70b2f8046147ba136d8"


def records(tag,fields):
    for table in read(tag):
        memory()
        for b in table.select(fields).to_batches(max_chunksize=6000):
            yield from zip(*(c.to_pylist() for c in b.columns))
        del table


def preflight():
    check(localhash(FOLDER/"Audit.json")==FIRST and localhash(FOLDER/"Follow-up.md")==NOTE,"supplement source")
    check(src.preflight()==json.loads((FOLDER/"Seal.json").read_bytes())["scope"],"original pin")
    return dict(original=FIRST,scope=NOTE,program=localhash(Path(__file__)))


def arithmetic(t,d):
    _,_,_,venue,method,base,q,x,y,v,lr,lp,pr,prot,cr,creator,kr,cash,w,u=d
    ts,slot,idx,seq,market,failed,flag,mint,pool,mb,mq,side,fee,tip,route,mayhem,token=t
    check(venue=="pumpswap" and market==venue and not failed and min(x,y,y+v)>0,"eligibility")
    check(mb==mint and mq==src.WSOL_BASE and flag and pool,"orientation")
    is_buy=side=="buy"
    is_input=is_buy and method in ("buy_exact_quote_in","buy_exact_quote_in_v2","multi_hop_swap")
    sign=1 if is_buy else -1
    if is_buy and not is_input:check(method in ("buy","buy_v2"),"buy instruction")
    if not is_buy:check(method in ("sell","sell_v2","multi_hop_swap"),"sale instruction")
    g=u if is_input else q
    total=lp+prot+creator+cash
    surcharge=prot+creator+cash
    residual=q-(u+total) if is_input else 0
    basis=(q*10000)//(10000+lr+pr+cr+kr) if is_input else g
    check(x>base or not is_buy,"quantity")
    category="input" if is_input else "output" if is_buy else "sale"
    route_key=("flagged" if route else "plain")+"/"+method+"/"+side
    legs[route_key]+=1

    stats=a_checks[category]
    stats["events"]+=1
    stats["positive_quote"]+=int(q>0)
    stats["nonzero_token"]+=int(base>0)
    stats["lp_adjustment_errors"]+=int(w!=g+sign*lp)
    stats["no_cashback_sum_errors"]+=int(q!=(u+lp+prot+creator) if is_input else u!=w+sign*(prot+creator))
    stats["zero_user"]+=int(u==0)
    stats["zero_quote"]+=int(q==0)
    stats["zero_quote_zero_components"]+=int(q==0 and w==u==total==0)
    stats["negative_virtual"]+=int(v<0)
    stats["mayhem"]+=int(mayhem is True)
    stats["unknown_issuer_program"]+=int(token is None)
    stats["user_quote_total"]+=u
    stats["recorded_quote_total"]+=q
    stats["signed_virtual_used"]+=int(v!=0)
    stats["user_lamport_flow"]+=(q if is_input else u)*sign
    stats["venue_cost_sum"]+=total
    if is_input:
        stats["one_lamport_residual"]+=int(residual==1)
        stats["other_residual"]+=int(residual not in (0,1))
        stats["direct_floor_errors"]+=int((x*g)//(y+v+g)!=base)
        stats["one_less_errors"]+=int((x*(g-1))//(y+v+g-1)!=base)
        stats["one_less_ignoring_virtual_errors"]+=int((x*(g-1))//(y+g-1)!=base)
        stats["gross_vs_simple_bps_above_two"]+=int(abs(g-basis)>2)
    else:
        stats["user_amount_errors"]+=int(u!=w+sign*surcharge)
        requested=base*(y+v)
        divisor=x-sign*base
        expected=(requested+(divisor-1 if is_buy else 0))//divisor
        stats["quote_curve_errors"]+=int(expected!=q)
        ignore=(base*y+(divisor-1 if is_buy else 0))//divisor
        stats["ignoring_virtual_errors"]+=int(ignore!=q)
    mismatch=0
    diff_model=0
    for rate,money,name in ((lr,lp,"lp"),(pr,prot,"protocol"),(cr,creator,"creator"),(kr,cash,"cashback")):
        delta=money-(g*rate+9999)//10000
        alternate=money-(basis*rate+9999)//10000
        if delta:
            mismatch+=1
            money_check[name]["nonmatching"]+=1
            money_check[name]["max_absolute_difference"]=max(abs(delta),money_check[name]["max_absolute_difference"])
            money_check[name]["one_lamport_difference"]+=int(abs(delta)==1)
            money_check[name]["negative"]+=int(delta<0)
            money_check[name]["zero_amount_despite_rate"]+=int(rate>0 and money==0)
        if alternate:
            diff_model+=1
            money_check[name]["alternative_basis_nonmatching"]+=1
    schedules[lr,pr,cr,kr]+=1
    stats["any_stated_rate_mismatch"]+=int(mismatch>0)
    stats["mismatch_components"]+=mismatch
    stats["any_alternative_rate_mismatch"]+=int(diff_model>0)
    stats["rate_mismatch_creator_zero"]+=int(mismatch>0 and cr>0 and creator==0)
    stats["mismatch_cashback"]+=int(mismatch>0 and cash>0)
    stats["mismatch_route"]+=int(mismatch>0 and route)
    stats["mismatch_nonzero_residual"]+=int(mismatch>0 and residual!=0)
    prev=pool_state.get(pool)
    if prev:
        ps,pi,ex,ey,ev,pe,pk,pzero,proute=prev
        dx=x-ex
        dy=y-ey
        dv=v-ev
        summed=dy+dv
        category_time="different_slot" if ps!=slot else "same_slot_other_transaction" if pi!=idx else "same_transaction"
        for label in ("all",category_time,pk,"route_flag" if proute else "no_route_flag"):
            z=bridges[label]
            z["events"]+=1
            z["wrong_base"]+=int(dx!=0)
            z["wrong_real_quote"]+=int(dy!=0)
            z["wrong_virtual_quote"]+=int(dv!=0)
            z["any_component_exception"]+=int(dx!=0 or dy!=0 or dv!=0)
            z["offsetting_quote_components"]+=int(dy!=0 and dy==-dv)
            z["wrong_effective_quote"]+=int(summed!=0)
            z["wrong_effective_quote_if_residual_retained"]+=int(summed!=pe)
            z["base_or_effective_exception"]+=int(dx!=0 or summed!=0)
            z["base_and_effective_exception"]+=int(dx!=0 and summed!=0)
            z["zero_quote_previous"]+=int(pzero)
            z["zero_quote_previous_effective_error"]+=int(pzero and (dx!=0 or summed!=0))
        if dx or summed:unexplained.add(pool)
        if dx or dy or dv:changed.add(pool)
    pool_state[pool]=(slot,idx,x-sign*base,y+sign*w,v,residual,category,q==0,route)


def run():
    orig=preflight()
    check(orig==json.loads((FOLDER/"Follow-up-seal.json").read_bytes())["checks"],"supplement seal")
    old=json.loads((FOLDER/"Audit.json").read_bytes())
    global money_check,bridges,a_checks,legs,schedules,pool_state,unexplained,changed
    money_check=defaultdict(Counter)
    bridges=defaultdict(Counter)
    a_checks=defaultdict(Counter)
    legs=Counter()
    schedules=Counter()
    pool_state={}
    unexplained=set()
    changed=set()
    trades=records("t","ts slot idx seq venue failed migration_pool mint pool pool_base_mint pool_quote_mint side fee_lamports tip_lamports multi_hop mayhem token_2022".split())
    details=records("d",[name for name in src.Details._fields if name!="event_n"])
    current=next(details,None)
    counts=Counter()
    txstats=defaultdict(Counter)
    touch=defaultdict(Counter)
    seen=False
    for tx,group in groupby(trades,lambda r:r[1:3]):
        events=list(group)
        check(len(events)<1000,"bounded transaction")
        check(all(row[0]==events[0][0] for row in events),"block time")
        unique_venues={row[4] for row in events}
        unique_states={row[5] for row in events}
        in_slice=src.START<=events[0][0]<src.END
        check(len(unique_states)==1,"mixed outcome")
        tag="failed" if events[0][5] else "landed"
        venue=(events[0][4] if len(unique_venues)==1 else "mixed")+"_"+tag
        eligible_count=0
        positive_count=0
        for t in events:
            key=t[1:4]
            while current is not None and current[:3]<key:
                counts["detail_precedes_trade_projection" if not seen else "detail_inside_projection_no_key"]+=1
                current=next(details,None)
            seen=True
            d=None
            if current is not None and current[:3]==key:
                d=current
                current=next(details,None)
                check(not t[5] and t[4]==d[3],"detail join")
            if not in_slice:
                counts["earlier_matched_detail"]+=int(d is not None)
                continue
            check((d is None)==t[5],"failed detail")
            counts[t[4]+"_"+tag]+=1
            if not t[5] and t[4]=="pumpswap" and t[6]:
                arithmetic(t,d)
                eligible_count+=1
                positive_count+=int(d[6]>0)
        if not in_slice:continue
        fee,tip=events[0][12:14]
        check(all((r[12],r[13])==(fee,tip) for r in events),"charge mismatch")
        z=txstats[venue]
        z["transactions"]+=1
        z["rows"]+=len(events)
        z["fee"]+=fee
        z["known_tip"]+=tip or 0
        z["missing_tip"]+=int(tip is None)
        z["double_counted_fee"]+=fee*(len(events)-1)
        z["fee_charges"]+=int(fee!=0)
        if eligible_count:
            for label in ("any_eligible","mixed_eligible" if len(unique_venues)>1 else "pure_eligible"):
                z=touch[label]
                z["transactions"]+=1
                z["one_record"]+=int(len(events)==1)
                z["eligible_legs"]+=eligible_count
                z["fee"]+=fee
                z["known_tip"]+=tip or 0
                z["only_positive_events"]+=int(eligible_count==positive_count)
                z["any_positive_events"]+=int(positive_count>0)
    counts["detail_after_projection"]=int(current is not None)+sum(1 for d in details)
    for label,z in txstats.items():
        prior=old["transactions"][label]
        check((z["transactions"],z["fee"],z["known_tip"],z["double_counted_fee"])==
           tuple(prior[k] for k in ("transactions","network_once","tips_once_known","fee_excess")),"transaction disagreement")
    check(sum(v["transactions"] for v in txstats.values())==old["transactions"]["all"]["transactions"],"all transaction counts")
    check(counts["detail_precedes_trade_projection"]+counts["detail_inside_projection_no_key"]+counts["detail_after_projection"]==
          old["coverage"]["counts"]["detail_without_projected_trade"],"detail prefix")
    check(sum(schedules.values())==old["exclusions"]["eligible"] and len(pool_state)==old["pools"]["eligible_pools"],"same cohort")
    check(bridges["all"]["events"]==sum(schedules.values())-len(pool_state),"adjacency")
    check(sha(encode(fetch(src.PROJECTION,online=False)))==src.INPUT,"unchanged source")
    report=dict(seal=localhash(FOLDER/"Follow-up-seal.json"),counts=counts,transactions=txstats,
        eligible_transactions=touch,route_instruction=legs,balances=bridges,rate_differences=money_check,
        per_category=a_checks,pools=len(pool_state),pools_with_component_mismatch=len(changed),
        pools_with_base_or_effective_mismatch=len(unexplained),rate_sets=len(schedules))
    p=FOLDER/"Follow-up.json"
    data=encode(report)
    if not p.exists():
        with p.open("xb") as f:f.write(data)
    check(data==p.read_bytes(),"supplementary receipt")
    print("Independent checks",sha(data),"working-set peak",memory())


if __name__=="__main__":
    if sys.argv[1:]==["seal"]:
        p=FOLDER/"Follow-up-seal.json"
        with p.open("xb") as f:f.write(encode(dict(utc=datetime.now(UTC).isoformat(),checks=preflight())))
        print(localhash(p))
    elif sys.argv[1:]==["run"]:run()
    else:raise ValueError("seal or run")
