"""Synthetic records only. Python 3.12 -B -I -S test.py."""
from collections import Counter
from fractions import Fraction
from pathlib import Path
import sys,json
assert __debug__ and sys.version_info[:2]==(3,12)
assert sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import diagnostic as api
sys.path.pop(0)

def point(text):
    return ('{"priceImpact":'+text+'}').encode("ascii")
def ratio(text):
    return json.dumps({"priceImpactPct":text},separators=(",",":")).encode("ascii")

totals=Counter()
outcomes=Counter()
seen=set()
failures=[]
def check(group,case,raw,want,*,side="buy",route="valid",threshold=True,kind="auto",exact=None):
    key=(group,case,side,route)
    assert key not in seen,key
    seen.add(key)
    try:
        row=api.leg(raw,side=side,route=route,threshold_ok=threshold)
        assert row==api.leg(raw,side=side,route=route,threshold_ok=threshold)
        assert row["approval_granted"] is False and row["retained_sign"] is None
        assert type(row["forward_trades"]) is int and row["forward_trades"]==0
        assert row["outcome"]==want, (row["outcome"],want)
        assert row["explicit_exit_skipped"] is (want=="buy_over_limit")
        if group in ("units","priority","invalid_selected","invalid_legacy"):
            assert row["source"] == ("priceImpact" if "priceImpact" in json.loads(raw) else "priceImpactPct")
        if want=="precision_over_limit":
            assert row["installed_reason"]=="precision_guard"
        if exact is not None:
            assert type(row["signed_pct"]) is str
            assert Fraction(row["signed_pct"])==exact,(row["signed_pct"],str(exact))
            expected="boundary" if abs(exact)==1 else "above" if abs(exact)>1 else "below"
            assert row["kind"]==expected
        elif kind!="auto":
            assert row["kind"]==kind,(row["kind"],kind)
            assert row["signed_pct"] is None
        totals[group]+=1
        outcomes[want]+=1
    except Exception as e:
        failures.append([*key,type(e).__name__,str(e)[:125]])

def run():
    for side in ("buy","sale"):
        high=side+"_over_limit"
        for sign in ("","-"):
            for mode,make,scale in (("numeric",point,1),("ratio",ratio,100)):
                for pct,frac in (("0","0"),("0.25","0.0025"),("0.99999999999999999","0.0099999999999999999"),
                                 ("1","0.01"),("1.00","1e-2"),("1.00000000000000001","0.0100000000000000001"),
                                 ("1.0000000000000002","0.010000000000000002"),("3.25","0.0325"),("100","1.0")):
                    token=sign+(pct if scale==1 else frac)
                    exact=Fraction(token)*scale
                    want="within_limit" if abs(exact)<=1 else "precision_over_limit" if abs(float(exact))<=1 else high
                    check("units",mode+token,make(token),want,side=side,exact=exact)
        for val,old in (("-0.5","0.09"),("0","0.1"),("1","-1.01"),("-2","0.002"),("2.15","garbage")):
            raw=point(val)[:-1]+b',"priceImpactPct":'+json.dumps(old).encode()+b'}'
            check("priority",val,raw,"within_limit" if abs(Fraction(val))<=1 else high,side=side,exact=Fraction(val))
        for invalid in ("null","false","true",'"0.5"',"[]","{}","100.01","-100.01"):
            raw=point(invalid)[:-1]+b',"priceImpactPct":"0.005"}'
            check("invalid_selected",invalid,raw,"invalid",side=side,kind="invalid")
        check("absence","empty object",b"{}","missing",side=side,kind="missing")
        for route in ("valid","wrong_pool","malformed","detour"):
            for val in ("0.4","-1","-1.01","1.01"):
                above=abs(Fraction(val))>1
                want=high if route=="valid" and above else "within_limit" if route=="valid" else (
                    "mixed_detour_impact" if route=="detour" and above else route)
                check("routes",val,point(val),want,side=side,route=route,exact=Fraction(val))
            check("precedence","invalid threshold",point("2"),"invalid_threshold",side=side,route=route,threshold=False)
            check("precedence","precision",point("-1.00000000000000001"),"precision_over_limit",
                  side=side,route=route,exact=Fraction("-1.00000000000000001"))
            check("precedence","missing",b"{}","missing",side=side,route=route,kind="missing")
    for tag,raw in (("utf8",b"\xff"),("invalid",b"{"),("trailing",point("2")+b"{}"),("NaN",point("NaN")),
                    ("duplicate",b'{"priceImpact":5,"priceImpact":0}'),
                    ("escaped duplicate",b'{"priceImpact":5,"price\\u0049mpact":0}')):
        check("wire",tag,raw,"invalid_json")

    for tag,raw in (("text",'{}'),("mutable",bytearray(b"{}")),("not object",b"[]")):
        check("wire",tag,raw,"invalid_json")
    for bad in (False,None,0.01,"","nan","- 0.009","0.1%","2", "1e-1000", "0."+"0"*39):
        check("invalid_legacy",repr(bad),ratio(bad),"invalid",kind="invalid")
    for s in (None,"","BUY","sell"):
        check("context","side",point("2"),"invalid_context",side=s)
    check("context","threshold type",point("2"),"invalid_context",threshold=1)
    check("context","route type",point("2"),"invalid_context",route="unsupported")
    for name,buy,first,sale,second,buy_route,sale_route in (
        ("no sale supplied",point("1"),"within_limit",None,None,"valid","valid"),
        ("sale field omitted",point("1"),"within_limit",b"{}","missing","valid","valid"),
        ("absent buy impact",b"{}","missing",point("0"),None,"valid","valid"),
        ("over buy",point("-1.1"),"buy_over_limit",point("0"),None,"valid","valid"),
        ("over sale",ratio("-0.01"),"within_limit",ratio("0.0101"),"sale_over_limit","valid","valid"),
        ("equal",point("-1"),"within_limit",ratio("0.01"),"within_limit","valid","valid"),
        ("wrong pool buy",point("2"),"wrong_pool",point("0"),None,"wrong_pool","valid"),
        ("wrong pool sale",point("0"),"within_limit",point("-2"),"wrong_pool","valid","wrong_pool"),
        ("detour buy",point("2"),"mixed_detour_impact",point("0"),None,"detour","valid"),
        ("detour sale",point("0"),"within_limit",point("-2"),"mixed_detour_impact","valid","detour"),
        ("precision buy",point("1.00000000000000001"),"precision_over_limit",point("0"),None,"valid","valid"),
        ("precision sale",point("0"),"within_limit",point("1.00000000000000001"),"precision_over_limit","valid","valid")):
        key=("pair",name)
        seen.add(key)
        try:
            item=api.pair(buy,sale,buy_route=buy_route,sale_route=sale_route)
            assert item["buy"]["outcome"]==first
            assert (item["sale"] is None) == (second is None)
            if second is not None:
                assert item["sale"]["outcome"]==second
                assert item["sale"]["explicit_exit_skipped"] is False
            assert item["buy"]["explicit_exit_skipped"] is (first=="buy_over_limit")
            assert item["impact_check_passed"] is (first==second=="within_limit")
            assert item["retained_side"] is item["retained_sign"] is None
            assert item["approval_granted"] is False and item["forward_trades"]==0
            totals["pair"]+=1
        except Exception as exc:
            failures.append([*key,type(exc).__name__,str(exc)[:125]])
    print(json.dumps(dict(total=len(seen),passed=sum(totals.values()),groups=totals,
                          leg_outcomes=outcomes,failures=failures,observations=0),indent=2))
    return int(bool(failures))

if __name__=="__main__":
    sys.exit(run())
