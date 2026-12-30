"""Fixed synthetic routing controls. No request scheduling or asynchronous execution."""
from collections import Counter
from copy import deepcopy
from itertools import product
import json

RAY = ("Raydium","Raydium CLMM","Raydium CP")
POOLS = tuple("1"*30+"z"+c for c in "ABC")


def bridge(quote,buy):
    return quote["routePlan"][0 if buy else -1]


def split(quote,buy,weight,delta=0):
    """Preserve total input, total output and the original candidate hop."""
    original = bridge(quote,buy)
    left,right = deepcopy(original),deepcopy(original)
    for step,bps,key in ((left,weight,POOLS[0]),(right,10000-weight,POOLS[1])):
        step["bps"] = bps
        step["percent"] = bps/100
        step["swapInfo"]["ammKey"] = key
    for field in ("inAmount","outAmount"):
        total = int(original["swapInfo"][field])
        first = total*weight//10000 + (delta if field=="inAmount" else 0)
        assert 0 < first < total
        left["swapInfo"][field] = str(first)
        right["swapInfo"][field] = str(total-first)
    idx = 0 if buy else len(quote["routePlan"])-1
    quote["routePlan"][idx:idx+1] = [left,right]
    return left,right


def examples(buy,sale):
    """Expected retention is evaluated on an already completed pair."""
    for shared,first,last in product((True,False),RAY,RAY):
        a,b = deepcopy(buy),deepcopy(sale)
        bridge(a,True)["swapInfo"].update(ammKey=POOLS[0],label=first)
        bridge(b,False)["swapInfo"].update(ammKey=POOLS[0 if shared else 1],label=last)
        yield ("same_pool" if shared else "distinct_pools"),a,b, not shared or first==last
    for on_buy in (False,True):
        for label in ("absent","null","integer_float","one_basis_off","boolean","string"):
            a,b = deepcopy(buy),deepcopy(sale)
            hop=bridge(a if on_buy else b,on_buy)
            if label=="absent":
                hop.pop("percent",None)
            else:
                hop["percent"]={"null":None,"integer_float":100.0,"one_basis_off":99.99,
                                "boolean":True,"string":"100"}[label]
            yield label,a,b,label in ("absent","null","integer_float")
        for label in ("exact","rounded","conserved_conflict","same_pool_collision","same_pool_agreement"):
            a,b = deepcopy(buy),deepcopy(sale)
            left,right=split(a if on_buy else b,on_buy,3333)
            right["swapInfo"]["label"]="Raydium CLMM"
            if label=="rounded":
                left["percent"],right["percent"]=33,67
            if label=="conserved_conflict":
                left["percent"],right["percent"]=33.34,66.66
            if label.startswith("same_pool"):
                right["swapInfo"]["ammKey"] = left["swapInfo"]["ammKey"]
                if label=="same_pool_agreement":
                    right["swapInfo"]["label"]=left["swapInfo"]["label"]
            yield label,a,b,label in ("exact","same_pool_agreement")
        for delta in (-2,-1,1,2):
            a,b=deepcopy(buy),deepcopy(sale)
            split(a if on_buy else b,on_buy,1250,delta)
            yield "atom_shift_"+str(abs(delta)),a,b,abs(delta)==1
        a,b=deepcopy(buy),deepcopy(sale)
        target=a["routePlan"][-1] if on_buy else b["routePlan"][0]
        target["swapInfo"]["ammKey"]=POOLS[2]
        yield "wrong_target",a,b,False


def check(fixture,seal,review):
    reference=fixture()
    buy,sale=[json.loads(e["body"]) for e in reference["events"][:2]]
    assert all(bridge(q,first)["swapInfo"]["label"]=="Raydium"
               for q,first in ((buy,True),(sale,False)))
    assert not set(POOLS).intersection(step["swapInfo"]["ammKey"] for q in (buy,sale)
                                       for step in q["routePlan"])
    accepted,held=Counter(),Counter()
    for index,(kind,a,b,keep) in enumerate(examples(buy,sale)):
        trace=deepcopy(reference)
        for event,body in zip(trace["events"][:2],(a,b)):
            event["body"]=json.dumps(body,separators=(",",":")).encode("ascii")
        unchanged=deepcopy(trace)
        result=review(trace,seal(trace))
        assert trace==unchanged
        assert result["calls"]==result["delay_ms"]==0
        assert result["kept"]==(["A","B","C"] if keep else ["B","C"]), (index,kind,result)
        assert set(result["held"])==(set() if keep else {"A"}), (index,kind,result)
        (accepted if keep else held)[kind]+=1
    assert accepted.total()==26 and held.total()==24
    assert accepted["distinct_pools"]==9 and accepted["same_pool"]==3 and held["same_pool"]==6
    return dict(traces=50,kept_edited=accepted.total(),held_edited=held.total(),
                unaffected_pairs=100,accepted=dict(accepted),held=dict(held),calls=0,delay_ms=0)
