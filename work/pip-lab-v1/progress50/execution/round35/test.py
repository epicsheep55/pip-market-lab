"""Paired synthetic exercise. No prices, votes or accounts."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import json, runpy

here=Path(__file__).resolve().parent
guard=runpy.run_path(str(here/"guard.py"))
audit,U,W=(guard[k] for k in ("audit","U","W"))
T,P,B,C=["1"*31+k for k in "2345"]


def hop(a,b,quantity,out,pool,label,bps=10000):
    return dict(swapInfo=dict(inputMint=a,outputMint=b,inAmount=str(quantity),outAmount=str(out),
                             label=label,ammKey=pool),bps=bps,percent=bps//100)


def leg(amount, buy, shape):
    fee=amount//100
    net=amount-fee
    out=1000000 if buy else 900000
    start,end=(U,T) if buy else (T,U)
    if shape=="direct":
        hops=[hop(start,end,net,out,P,"Pump.fun Amm")]
    else:
        inter=800000
        edge=(U,W,net,inter) if buy else (W,U,inter,out)
        if shape=="split":
            left,right,x,y=edge
            assert x%2==0 and y%2==0
            bridge=[hop(left,right,x//2,y//2,pool,label,5000)
                    for pool,label in [(B,"Raydium"),(C,"Raydium CLMM")]]
        else:
            bridge=[hop(*edge,B,shape)]
        hops=(bridge+[hop(W,T,inter,out,P,"Pump.fun Amm")] if buy else
              [hop(T,W,net,inter,P,"Pump.fun Amm")]+bridge)
    return dict(inputMint=start,outputMint=end,inAmount=str(amount),outAmount=str(out),
                otherAmountThreshold=str(out*9926//10000),slippageBps=74,
                router="metis",swapMode="ExactIn",priceImpact=Decimal("-0.2"),priceImpactPct="-0.002",
                feeBps=100,feeMint=start,
                platformFee=dict(feeBps=100,feeMint=start,amount=str(fee)),routePlan=hops)


def example(amount,shape):
    c=dict(mint=T,pair=P,quote_mint=U if shape=="direct" else W,dex_id="pumpswap")
    buy=leg(amount,True,shape)
    sale=leg(int(buy["otherAmountThreshold"]),False,shape)
    return c,buy,sale


def run():
    totals=Counter()
    reasons=Counter()
    def test(args,amount,kind,expect=None):
        result=audit(*args,amount)
        before,after=result["original_pair"],result["retained_pair"]
        assert before==(kind!="original_hold") and after==(kind=="consistent"),(args,result,kind)
        assert not after or before
        assert not result["approval_granted"] and result["forward_trades"]==0
        if expect:assert result["issues"]==[expect],(result,expect)
        totals[kind]+=1
        reasons.update(result["issues"])
    for amount in (500000,750000,820000):
        for shape in ("direct",*guard["RAY"],"split"):
            pair=example(amount,shape)
            test(pair,amount,"consistent")
            for index,side in ((1,"buy"),(2,"sale")):
                # The base parser permits a gross first hop and output reduction.
                # An explicit fee in another denomination is not corroboration.
                for input_named in (False,True):
                    args=list(deepcopy(pair))
                    q=args[index]
                    for h in q["routePlan"]:
                        if h["swapInfo"]["inputMint"]==q["inputMint"]:
                            h["swapInfo"]["inAmount"]=str(int(q["inAmount"])*h["bps"]//10000)
                    gross=int(q["outAmount"])
                    q["outAmount"]=str(gross-gross//100)
                    q["otherAmountThreshold"]=str(int(q["outAmount"])*9926//10000)
                    q["feeMint"]=q["inputMint"] if input_named else q["outputMint"]
                    q["platformFee"].update(amount=str(gross//100),feeMint=q["feeMint"])
                    if index==1:
                        args[2]=leg(int(q["otherAmountThreshold"]),False,shape)
                    test(args,amount,"extra_hold" if input_named else "consistent",
                         side+"_fee_units_unresolved" if input_named else None)
                for target in ("fee","weight","impact","impact_extra","impact_sign"):
                    args=deepcopy(pair)
                    q=args[index]
                    if target=="fee":
                        p=q["platformFee"]
                        p["amount"]=str(int(p["amount"])+1)
                        tag="explicit_fee_conflict"
                    elif target=="weight":
                        q["routePlan"][0]["percent"]-=1
                        tag="weight_unresolved"
                    else:
                        q["priceImpactPct"]={"impact":"-0.003","impact_sign":"0.002",
                                             "impact_extra":"-0.01000001"}[target]
                        tag="impact_conflict" if target!="impact_extra" else None
                    test(args,amount,"extra_hold",side+"_"+tag if tag else None)
                for target in ("paid","lot","limit","asset","bps","output","threshold","transaction"):
                    args=deepcopy(pair)
                    q=args[index]
                    if target=="paid":q["inAmount"]=str(int(q["inAmount"])+1)
                    if target=="lot":q["routePlan"][0]["swapInfo"]["inAmount"]="1"
                    if target=="limit":q["priceImpact"]=Decimal("-1.01")
                    if target=="asset":q["outputMint"]=W
                    if target=="bps":q["routePlan"][0]["bps"]-=1
                    if target=="output":q["outAmount"]="1"
                    if target=="threshold":q["otherAmountThreshold"]="1"
                    if target=="transaction":q["transaction"]="synthetic"
                    test(args,amount,"original_hold")
            if shape!="direct":
                args=deepcopy(pair)
                info=args[2]["routePlan"][1]["swapInfo"]
                info["label"]="Raydium CLMM" if info["label"]=="Raydium" else "Raydium"
                test(args,amount,"extra_hold","sale_pool_label_conflict")
            else:
                args=deepcopy(pair)
                args[0]["quote_mint"]=W
                test(args,amount,"original_hold")
    assert totals==dict(consistent=45,extra_hold=192,original_hold=243)
    return dict(tested=totals.total(),groups=totals,issues=reasons,synthetic=True,
                original_holds_promoted=0,forward_trades=0,eligible_votes=0)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
