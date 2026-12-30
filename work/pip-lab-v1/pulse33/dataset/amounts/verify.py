"""PIP-607. Read only pinned anonymous research files. No application imports."""
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import ast
import json

LAB = Path(__file__).resolve().parents[3]
REPORT = LAB / "pulse33/operator/later"
FIXED = LAB / "live33/fixed/operator"
ARCHIVE = FIXED / "study/one"
STEPS = LAB / "progress50"
EXPECTED = {
    (1,2): ("order",74,750000,600000,"entry_route_refused"),
    (1,3): ("order",74,750000,600000,"entry_wrong_pool"),
    (4,3): ("order",74,500000,400000,"entry_response"),
    (7,2): ("order",74,750000,600000,"entry_impact"),
    (10,3): ("build",75,500000,400000,"entry_impact"),
}

def require(value, msg):
    if not value:
        raise ValueError(msg)

def pinned(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest()==expected, path.name)
    return raw

def same(a,b):
    return json.dumps(a,sort_keys=True)==json.dumps(b,sort_keys=True)

def key(row):
    return row["position"],row["slot"]

def inspect_archive():
    obs = json.loads(pinned(ARCHIVE/"Observations.json","fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3"))
    data = json.loads(pinned(ARCHIVE/"Detail.json","a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f"))
    initial = "b3d42a179cbcfc0a405af8da6d061b0c1b8bafde73db5a1c835e2e8682c3314c"
    research = json.loads(pinned(ARCHIVE/"Research.json",initial))
    require(research["profile"]["reference_only"] and not research["profile"]["funded"],"reference")
    require(research["synthetic_sizing"]["equity"]==8 and research["synthetic_sizing"]["cash"]==7.4,"synthetic")
    cycles, requests = [], []
    previous = initial
    for n in (1,2,3):
        raw = (ARCHIVE/f"Round{n}.json").read_bytes()
        r = json.loads(raw)
        require(r["previous"]==previous and len(r["cycles"])==4,"chain")
        previous = sha256(raw).hexdigest()
        cycles.extend(r["cycles"])
        requests.extend(r["requests"])
    require(previous=="1630197367454ea60c47322aa4aeb8ff17d1aa1e90fff33715637c48a27aea05","final chain")
    require(same(cycles,obs["cycles"]) and same(requests,data["requests"]),"round agreement")
    slots = list(product(range(1,13),range(1,4)))
    require([(x["position"],r["slot"]) for x in cycles for r in x["rows"]]==slots,"chronology")
    for field in ("details","diagnostics"):
        require(list(map(key,data[field]))==slots,"row identity")
    entries = [r for r in requests if r["kind"]=="entry"]
    require(Counter(r["kind"] for r in requests)=={"price":4,"entry":5},"no reverse")
    require(list(map(key,entries))==list(EXPECTED) and data["statuses"]["entry_200"]==5,"dispatch")
    calls = {key(x):x for x in entries}
    results = []
    for point,row,meta,detail in zip(slots,(y for x in cycles for y in x["rows"]),
                                      data["diagnostics"],data["details"],strict=True):
        votes = meta["votes"]
        require(len(votes)==12 and all(type(v) is bool for v in votes.values()) and
                sum(votes.values())==meta["yes"] and not votes["MACRO_CHIEF"],"ballot")
        require(detail["measures"] is None and detail["dispatches"]==int(point in EXPECTED),"dispatch count")
        require((row["attempt"] is not None)==(point in EXPECTED)==(meta["reason"]=="assigned"),"attempt")
        if point not in EXPECTED:
            continue
        method,bps,raw,size,reason = EXPECTED[point]
        require(row["amount"]==raw and meta["target_8"]==size and row["preflight"] and row["selected"],"amount")
        require(detail["begin_ns"]<=calls[point]["ns"]<=detail["finish_ns"]<=detail["review_ns"],"order")
        require(same(row["attempt"],dict(method=method,bps=bps,amount=raw,event="entry_refused",reason=reason)),"event")
        require({k for k,v in votes.items() if v}=={"MIGRATION","RUG_GUARD"},"yes")
        results.append(dict(position=point[0],slot=point[1],method=method,requested_bps=bps,
                            quoted_request=raw,example_eight=size,event="entry_refused",
                            votes={k:votes[k] for k in ("MIGRATION","RUG_GUARD","MACRO_CHIEF")}))
    return results

def synthetic():
    # Read the generator's declared axes without importing it. Compute cents independently.
    script = pinned(REPORT/"sizes.py","3ea1f6691a9cffc8d7211ca07ff11062f5337c99ecbdee43f1f1eecc8756d062")
    call, = [node for node in ast.walk(ast.parse(script)) if isinstance(node,ast.Call)
             and isinstance(node.func,ast.Name) and node.func.id=="product"]
    axes = tuple(map(ast.literal_eval,call.args))
    require(axes==((25000,49999,50000,99999,100000),(None,2,3),(0,12,13)),"axes")
    pinned(FIXED/"trial04/agents/trade.py","c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e")
    pinned(FIXED/"trial04/core/limits.py","17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb")
    counts = Counter()
    for liquidity,large,volatility in product(*axes):
        # Unit of 1/40 of equity, assuming zero BTC/SOL changes on both profiles.
        units = 2
        if volatility<=12:
            units += int(liquidity>=50000)
            units += int(liquidity>=100000 and (large or 0)>=3)
        amounts = tuple(min(cash,total//10,max(total//20,units*total//40))
                        for cash,total in ((740,800),(1000,1000)))
        counts[amounts]+=1
    require(counts=={(40,50):27,(60,75):16,(80,100):2},"tiers")
    return [dict(native_cents=n,reference_cents=r,controls=count) for (n,r),count in sorted(counts.items())]

def scope():
    pinned(STEPS/"steps/sample/Plan.md","6dbead99aa0e0df5f9c16a7c7f7ac54eafaf6a28fa264e61bc4ee2e31d697135")
    gate = pinned(STEPS/"evidence/round35/gate.py","3e0abedbdac9b2461859f3b84b563435ba97c65ba4cee5823727a136f2ec19a6")
    groups, = [ast.literal_eval(n.value) for n in ast.parse(gate).body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name) and t.id=="_GROUPS" for t in n.targets)]
    coverage = {key:[k for k in (2,3,4) if any(key in g for g in groups[:k-1])]
                for key in ("migration","rug_guard","macro_chief","exact_500000","complete_expenses")}
    require(all(coverage[name]==[2,3,4] for name in ("migration","rug_guard","macro_chief"))
            and coverage["exact_500000"]==[3,4] and coverage["complete_expenses"]==[4],"scope")
    return coverage

if __name__=="__main__":
    published = json.loads(pinned(REPORT/"Sizes.json","b2c2a40eb44fff189baa19e949d28d94810978aca2c00d30da71228504d2875d"))
    expected = dict(attempts=inspect_archive(),tiers=synthetic(),coverage=scope(),controls=45,
                    orders=0,paper_sales=0,gate_change=0,active_wallet_evidence=False)
    require(same(expected,published),"changed research summary")
    print("PASS 36 rows, 5 refused entries, 0 sales, 45 artificial controls. No additional credit.")
