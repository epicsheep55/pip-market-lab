"""PIP-408. Only synthetic in-memory observation linkage tests."""
from collections import Counter
from copy import deepcopy


def check(fixture,classify):
    counts=Counter()
    states=Counter()
    def verify(p,group,ok=False):
        original=deepcopy(p)
        result=classify(p)
        assert p==original and result["admissible"] is ok,(group,counts[group])
        assert type(result["reasons"]) is list
        if ok:
            assert result["state"]=="admissible"
        else:
            assert result["state"]!="admissible" and result["reasons"]
        assert result["live_authority"] is False
        assert result["official_credit"]==result["verified_trades"]==0
        counts[group]+=1
        states[result["state"]]+=1

    def identity(p,key,value):
        for part in (p,p["buy"],p["sale"]):
            part[key]=value

    verify(fixture(),"valid",True)
    other=fixture()
    for key,value in (("observation",11),("asset",13),("pool",17)):
        identity(other,key,value)
    verify(other,"valid",True)
    # Cross-record splices can preserve all price and time fields.
    for leg in ("buy","sale"):
        p=fixture()
        p[leg]=deepcopy(other[leg])
        verify(p,"splice")
    p=fixture()
    p.update(buy=deepcopy(other["buy"]),sale=deepcopy(other["sale"]))
    verify(p,"splice")

    for key in ("observation","asset","pool"):
        for section in ("top","buy","sale"):
            for op in ("missing","null","different","float","text","boolean"):
                p=fixture()
                part=p if section=="top" else p[section]
                n=part[key]
                if op=="missing":
                    del part[key]
                else:
                    part[key]={"null":None,"different":n+10,"float":float(n),
                               "text":str(n),"boolean":True}[op]
                verify(p,"identity")
        for val in (None,False,0,-1,1.0,"1"):
            p=fixture()
            identity(p,key,val)
            verify(p,"coherent_bad_type_or_range")

    p=fixture()
    identity(p,"pool",p["asset"])
    verify(p,"same_asset_pool")
    for leg,opposite in (("buy","sale"),("sale","buy")):
        for op in ("omitted","null","wrong","uppercase","copy"):
            p=fixture()
            if op=="omitted":
                del p[leg]["side"]
            elif op=="copy":
                p[leg]=deepcopy(p[opposite])
            else:
                p[leg]["side"]={"null":None,"wrong":opposite,"uppercase":leg.upper()}[op]
            verify(p,"side")
    p=fixture()
    p["buy"],p["sale"]=p["sale"],p["buy"]
    verify(p,"side")
    p=fixture()
    p["buy"]["side"],p["sale"]["side"]="sale","buy"
    verify(p,"side")

    for key in ("market_ok","migration","rug","route_ok"):
        for section in (("buy","sale") if key=="route_ok" else ("top",)):
            for value in (False,None,1,"true","omit"):
                p=fixture()
                part=p if section=="top" else p[section]
                if value=="omit":
                    del part[key]
                else:
                    part[key]=value
                verify(p,"eligibility")
    for key in ("market_ms","migration_ms","review_ms"):
        for value in (None,True,"omit","1000000",1000000.0):
            p=fixture()
            if value=="omit":
                del p[key]
            else:
                p[key]=value
            verify(p,"time_binding")
    for section in ("top","buy","sale"):
        p=fixture()
        part=p if section=="top" else p[section]
        part["alternate_pool"]=p["pool"]
        verify(p,"unknown_key")
    assert counts==dict(valid=2,splice=3,identity=54,coherent_bad_type_or_range=18,
                        same_asset_pool=1,side=12,eligibility=25,time_binding=15,unknown_key=3)
    return dict(tests=counts.total(),groups=dict(counts),states=dict(states),official_credit=0,
                verified_trades=0,live_authority=False,source_authenticated=False)
