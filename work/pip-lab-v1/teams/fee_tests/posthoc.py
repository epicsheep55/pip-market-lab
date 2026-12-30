"""Separate reference provided by the lead after the design. It never changes the sealed cases."""
import json
from decimal import Decimal as D, localcontext, ROUND_FLOOR
from maths import *
from freeze import HERE
from replay import save
import sys

S="60.2400174493093"
R="0.9997215805857298"
SLOT=486746230


def independent(n,principal):
    with localcontext() as context:
        context.prec=60
        unit=D(S)/1000
        lock=D(754475+(767350 if n==170 else 754475))*unit
        charge=unit*50000
        target=D(".85")*(principal+lock+charge)+charge
        best=D(".97")*principal*D(R)
        flat=(D(principal)*D(".9680325452380952")).to_integral_value(rounding=ROUND_FLOOR)*D(R)
        return F((best-target)/1_000_000), F((flat-target)/1_000_000)


def calculate():
    summary=dict(scope="Post-hoc reference only. RPC storage and prices were about 12 seconds apart. No route, transaction or account proof.",
                 slot=SLOT,sol_usd=S,usdc_usd=R,rents=LAMPORTS,shapes={})
    for n in (165,170):
        held=LAMPORTS[165]+LAMPORTS[n]
        cap=800000
        rate=F(R)
        sol=F(S)
        high=max(F(1),rate)
        top=size(8*M,cap,n,sol,rate)[1]
        need(top==floor((cap-(held+NETWORK)*sol/1000)/high),"cap")
        proposed={"fixed_620000":P,"middle":size(8*M,600000,n,sol,rate)[1],
                  "target_usd_062":size(8*M,P,n,sol,rate)[1],"entry_ceiling":top,
                  "including_sale_fee":floor((cap-(held+2*NETWORK)*sol/1000)/high)}
        cases={}
        for key,amount in proposed.items():
            x=calc(amount,held,sol,rate)
            other=independent(n,amount)
            need(all(abs(F(x[k])-v)<=F("1e-24") for k,v in zip(("margin_usd","flat_margin_usd"),other)),"independent")
            cases[key]=x
        summary["shapes"]["165+"+str(n)]=cases
    return summary


if __name__=="__main__":
    z=calculate()
    h=save("posthoc.json",(json.dumps(z,indent=2,allow_nan=False)+"\n").encode(),"--write" in sys.argv)
    print("Verified all ten post-hoc margins by two arithmetic methods.",h)
