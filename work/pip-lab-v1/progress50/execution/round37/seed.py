"""Invented public order responses. No prices, clocks or accounts from outside."""
from decimal import Decimal

U="EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
W="So11111111111111111111111111111111111111112"
T,P,B,C=["1"*31+x for x in "2345"]


def hop(src,dst,raw,out,pool,label,bps=10000):
    return dict(swapInfo=dict(inputMint=src,outputMint=dst,inAmount=str(raw),outAmount=str(out),
                              ammKey=pool,label=label),bps=bps,
                percent=bps//100 if bps%100==0 else Decimal(bps)/100)


def leg(quantity,buy,direct=False,split=False):
    src,dst=(U,T) if buy else (T,U)
    out=1000000 if buy else 900000
    if direct:
        parts=[hop(src,dst,quantity,out,P,"Pump.fun Amm")]
    else:
        a,b,raw,result=(U,W,quantity,800000) if buy else (W,U,800000,out)
        if split:
            bridge=[hop(a,b,raw//2,result//2,B,"Raydium",5000),
                    hop(a,b,raw-raw//2,result-result//2,C,"Raydium CLMM",5000)]
        else:
            bridge=[hop(a,b,raw,result,B,"Raydium")]
        parts=(bridge+[hop(W,T,800000,out,P,"Pump.fun Amm")] if buy else
               [hop(T,W,quantity,800000,P,"Pump.fun Amm")]+bridge)
    return dict(inputMint=src,outputMint=dst,inAmount=str(quantity),outAmount=str(out),
                otherAmountThreshold=str(out*9926//10000),slippageBps=74,
                router="metis",swapMode="ExactIn",priceImpact=Decimal("0.25"),routePlan=parts)


def seed(id,expect,kind,reason,*,quantity=500000,direct=False,split=False):
    buy=leg(quantity,True,direct,split)
    sale=leg(int(buy["otherAmountThreshold"]),False,direct,split)
    return dict(id=id,expect=expect,kind=kind,reason=reason,quantity=quantity,
                candidate=dict(mint=T,pair=P,quote_mint=U if direct else W,dex_id="pumpswap"),
                buy=buy,sale=sale,prior_buy=None,prior_sale=None)
