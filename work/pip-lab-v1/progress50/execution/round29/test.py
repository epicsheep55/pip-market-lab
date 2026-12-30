"""Compare the synthetic diagnostic to isolated numeric, route and risk helpers."""
from collections import Counter
from contextlib import redirect_stdout
from decimal import Decimal
from fractions import Fraction
import io
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE=Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site
sys.path.insert(0,str(HERE))
import diagnostic as d
sys.path.pop(0)
with redirect_stdout(io.StringIO()):
    route=runpy.run_path(str(HERE/"repeat_asset/test.py"))
    proof=runpy.run_path(str(HERE/"setup_cost/test.py"))


def route_case(side,shape):
    # Use invented identifiers and the exact reviewed source route function.
    u,w,t,p,ray,pump,hop=(route[k] for k in ("U","W","T","P","R","A","hop"))
    candidate=SimpleNamespace(pair=p,mint=t,quote_mint=w,dex_id="pumpswap")
    pool="b" if shape=="wrong_pool" else p
    bridge=pump if shape=="detour" else ray
    debit=8999 if shape=="malformed" else 9000
    if side=="buy":
        steps=[hop(u,w,10000,9000,"a",bridge),hop(w,t,debit,8000,pool,pump)]
        src,dst=u,t
    else:
        steps=[hop(t,w,10000,9000,pool,pump),hop(w,u,debit,8000,"a",bridge)]
        src,dst=t,u
    try:
        route["route"](candidate,dict(routePlan=steps),src,dst,10000,8000)
    except route["BridgeMismatch"]:
        return "detour"
    except route["Unavailable"] as error:
        return "wrong_pool" if str(error)==route["POOL"] else "malformed"
    return "valid"


def run():
    cases=Counter()
    # Each pair represents equal percentage points in the two different source units.
    values=[("0.1","0.001"),("0.9999999999999999","0.009999999999999999"),
            ("1","0.01"),("1.0000000000000001","0.010000000000000001"),
            ("1.01","0.0101"),("10","0.1")]
    for side in ("buy","sale"):
        for kind in ("valid","wrong_pool","malformed","detour"):
            actual=route_case(side,kind)
            assert actual==kind
            for points,ratio in values:
                assert Fraction(points)==100*Fraction(ratio)
                for sign in ("","-"):
                    raw=[('{"priceImpact":'+sign+points+'}').encode(),
                         ('{"priceImpactPct":"'+sign+ratio+'"}').encode()]
                    for payload in raw:
                        expected=Fraction(sign+points)
                        result=d.leg(payload,side,kind)
                        assert Fraction(result["signed_pct"])==expected
                        try:
                            magnitude=d.source["impact"](json.loads(payload,parse_float=Decimal))
                        except d.source["Unavailable"]:
                            assert abs(expected)>1 and float(abs(expected))==1
                            outcome="precision_over_limit"
                        else:
                            assert magnitude==float(abs(expected))
                            above=abs(expected)>1
                            assert bool(proof["result"](impact_pct=magnitude))==above
                            if kind=="valid":
                                outcome=side+"_over_limit" if above else "within_limit"
                            elif kind=="detour" and above:
                                outcome="mixed_detour_impact"
                            else:
                                outcome=kind
                        assert result["outcome"]==outcome,(side,kind,result,outcome)
                        assert result["explicit_exit_skipped"]==(outcome=="buy_over_limit")
                        assert result["retained_sign"] is None
                        assert not result["approval_granted"] and result["forward_trades"]==0
                        cases[outcome]+=1
    return dict(checked=cases.total(),outcomes=dict(cases),observations=0,forward_trades=0)


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
