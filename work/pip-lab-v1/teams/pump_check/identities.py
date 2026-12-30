"""Descriptive, post-receipt cross-tabs. Do not infer a fee schedule."""
from pathlib import Path
import sys,json
from collections import Counter,defaultdict
from datetime import datetime,UTC
sys.path.insert(0,str(Path(__file__).resolve().parent))
from crosscheck import records, preflight
from audit import FOLDER,START,END,WSOL_BASE,PROJECTION,INPUT,check,localhash,memory
from columns import sha,encode,fetch

def pins():
    check(preflight()==json.loads((FOLDER/"Follow-up-seal.json").read_bytes())["checks"],"preceding check")
    src=localhash(FOLDER/"Follow-up.json")
    check(src=="5d5fcbfe8b93be4b7c85f9ddbd43f712471feeac75cd92126063b9cccfe0a5ed","prior receipt")
    return dict(parent=src,code=localhash(Path(__file__)))

def run():
    check(pins()==json.loads((FOLDER/"Identities-seal.json").read_bytes())["pins"],"preflight")
    d=records("d","slot idx seq instruction token_amount_exact quote_amount_exact lp_fee_bps lp_fee protocol_fee_bps protocol_fee creator_fee_bps creator_fee cashback_bps cashback quote_with_lp_fee user_quote_amount".split())
    current=next(d)
    panel=defaultdict(Counter)
    other=Counter()
    flags=Counter()
    pools=set()
    for t in records("t","ts slot idx seq venue failed migration_pool mint pool pool_base_mint pool_quote_mint side multi_hop".split()):
        ts,slot,idx,seq,venue,failed,migrated,coin,pool,mb,mq,side,hops=t
        if not(START<=ts<END) or venue!="pumpswap" or failed:continue
        while current[:3]<(slot,idx,seq):current=next(d)
        check(current[:3]==(slot,idx,seq),"ordered join")
        method,a,q,lr,l,pr,p,cr,c,kr,k,w,u=current[3:]
        coin_is_quote=mb==WSOL_BASE
        check(coin==(mq if coin_is_quote else mb),"side")
        group="migrated" if migrated else "other_wsol_quote" if mq==WSOL_BASE else "wsol_base" if coin_is_quote else "neither_wsol"
        tab=panel[group]
        tab["events"]+=1
        tab["routed"]+=int(hops)
        tab["instruction_named_swap"]+=int(method=="multi_hop_swap")
        tab["zero_token"]+=int(not a)
        tab["zero_quote"]+=int(not q)
        tab["amount_above_53_bits"]+=int(max(a,q)>2**53)
        instruction_buy=method!="sell"
        tab["instruction_opposite_coin_side"]+=int(instruction_buy!=(side=="buy"))
        tab["unexplained_side"]+=int(instruction_buy!=((side=="buy")!=coin_is_quote))
        if not migrated:continue
        exact=method in ("buy_exact_quote_in","buy_exact_quote_in_v2","multi_hop_swap")
        gross=u if exact else q
        three=10000+lr+pr+cr
        four=three+kr
        alt=q*10000//four if exact else gross
        def different(b):
            return any((b*r+9999)//10000!=v for r,v in ((lr,l),(pr,p),(cr,c),(kr,k)))
        positive_zero=cr>0 and c==0 and gross>0
        wrong=different(gross)
        wrong_alt=different(alt)
        flags["any_direct_error"]+=int(wrong)
        flags["direct_error_with_normal_creator"]+=int(wrong and not positive_zero)
        flags["direct_error_with_zero_creator"]+=int(wrong and positive_zero)
        flags["alternative_error"]+=int(wrong_alt)
        flags["alternative_error_if_and_only_if_positive_rate_zero_charge_violated"]+=int(wrong_alt!=positive_zero)
        if positive_zero:pools.add(pool)
        if not exact:continue
        residual=q-u-l-p-c-k
        other["events"]+=1
        other["residual_one_with_cashback"]+=int(residual==1 and k>0)
        other["cashback"]+=int(k>0)
        for name,denom in (("three_rates",three),("including_cashback",four)):
            signed=u-q*10000//denom
            actual_num=u*denom-q*10000
            for basis,exceeds in (("floor",abs(signed)>2),("rational",abs(actual_num)>2*denom)):
                label=name+"_"+basis
                other[label+"_outside_two"]+=int(exceeds)
                other[label+"_outside_two_with_cashback"]+=int(exceeds and k>0)
                other[label+"_outside_two_with_zero_creator"]+=int(exceeds and positive_zero)
            other[name+"_max_abs_floor_difference"]=max(other[name+"_max_abs_floor_difference"],abs(signed))
    check(sum(z["events"] for z in panel.values())==554202 and panel["migrated"]["events"]==343964,"coverage")
    check(sha(encode(fetch(PROJECTION,online=False)))==INPUT,"pinned inputs")
    r=encode(dict(seal=localhash(FOLDER/"Identities-seal.json"),orientation=panel,rate_checks=flags,exact_inputs=other,
                  distinct_pools_positive_creator_rate_with_zero_creator_fee_and_positive_gross=len(pools)))
    p=FOLDER/"Identities.json"
    if not p.exists():
        with p.open("xb") as f:f.write(r)
    check(p.read_bytes()==r,"identities")
    print(sha(r),memory())

if __name__=="__main__":
    if sys.argv[1:]==["seal"]:
        with (FOLDER/"Identities-seal.json").open("xb") as f:f.write(encode(dict(utc=datetime.now(UTC).isoformat(),pins=pins())))
    elif sys.argv[1:]==["run"]:run()
    else:raise ValueError("seal or run")
