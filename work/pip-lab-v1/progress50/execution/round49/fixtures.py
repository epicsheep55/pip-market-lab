"""Fixed invented public receipts. No transport client, clock, queue runner or real observations."""
from copy import deepcopy
import json

U = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
W = "So11111111111111111111111111111111111111112"
PUMP = "Pump.fun Amm"


def wire(d):
    return json.dumps(d, separators=(",",":"), allow_nan=False).encode("ascii")


def _hop(src, dst, a, b, pool, label):
    return dict(bps=10000, percent=100, swapInfo=dict(inputMint=src, outputMint=dst,
        inAmount=str(a), outAmount=str(b), ammKey=pool, label=label))


def _event(seq, who, phase, hops):
    start = seq * 2100
    a, b = hops[0]["swapInfo"], hops[-1]["swapInfo"]
    minimum = (int(b["outAmount"])*9926+9999)//10000
    q = dict(inputMint=a["inputMint"], outputMint=b["outputMint"], inAmount=a["inAmount"],
             outAmount=b["outAmount"], otherAmountThreshold=str(minimum), slippageBps=74,
             router="metis", swapMode="ExactIn", priceImpact=0.25, routePlan=hops)
    return dict(seq=seq, candidate=who, phase=phase, start_ms=start, end_ms=start+100, code=200,
                src=q["inputMint"], dst=q["outputMint"], raw=int(q["inAmount"]), slip_bps=74, body=wire(q))


def fixture():
    events, candidates = [], []
    for i, (who, keys) in enumerate(zip("ABC", ("2345","6789","ABCD"))):
        mint, pool, r1, r2 = ("1"*31+k for k in keys)
        buy = [_hop(U,W,500000,8000000,r1,"Raydium"), _hop(W,mint,8000000,1000000,pool,PUMP)]
        sale = [_hop(mint,W,992600,7950000,pool,PUMP), _hop(W,U,7950000,490000,r2,"Raydium")]
        events.extend((_event(i*2, who, "buy", buy), _event(i*2+1, who, "sale", sale)))
        candidates.append(dict(id=who, mint=mint, pool=pool, principal=500000, tokens=992600,
                               back=486374, buy=i*2, sale=i*2+1, complete=True))
    return dict(batch="batch-1", candidates=candidates, events=events)


def change(e, edit):
    data = json.loads(e["body"])
    edit(data)
    e["body"] = wire(data)


def detour(event, *, conflict=False):
    result = deepcopy(event)
    def patch(q):
        hop = q["routePlan"][0 if event["phase"] == "buy" else 1]
        hop["swapInfo"].update(ammKey="1"*31+"F", label=PUMP)
        if conflict:
            hop["percent"] = 99.99
    change(result, patch)
    return result


def alt(event):
    result = deepcopy(event)
    result["phase"] += "_retry"
    def patch(q):
        hop = q["routePlan"][0 if event["phase"] == "buy" else 1]
        hop["swapInfo"]["label"] = "Raydium CP"
    change(result, patch)
    return result


def _batch(name, bodies, times, accepted):
    batch = fixture()
    batch["batch"] = name
    for i, (event, (start, end)) in enumerate(zip(bodies, times, strict=True)):
        event.update(seq=i, start_ms=start, end_ms=end)
    batch["events"] = bodies
    for c in batch["candidates"]:
        positions = accepted.get(c["id"])
        if positions:
            c.update(buy=positions[0], sale=positions[1])
        else:
            c.update(complete=False, tokens=None, back=None, buy=None, sale=None)
    return batch


def examples():
    yield "clean", fixture(), "ABC"
    t = fixture()
    t["batch"] = "bad-percentage"
    change(t["events"][1], lambda q:q["routePlan"][1].update(percent=99.99))
    yield "bad_percentage", t, "BC"
    # The times are supplied constants. These are newly invented bodies,
    # never represented as recovered bodies for the earlier timing exercises.
    a, x, b, y, c, z = fixture()["events"]
    failed = alt(a)
    change(failed, lambda q:q.update(priceImpact=1.02))
    cold = _batch("cold", [detour(a, conflict=True),failed,detour(b),c,z],
                  [(0,3000),(3000,3100),(5100,5200),(7200,11000),(11000,14800)], {"C":(3,4)})
    yield "cold", cold, "C"
    high = deepcopy(cold)
    high["batch"] = "cold-higher"
    def raise_return(q):
        q["routePlan"][1]["swapInfo"]["outAmount"] = "520000"
        q.update(outAmount="520000", otherAmountThreshold="516152")
    change(high["events"][-1], raise_return)
    high["candidates"][-1]["back"] = 516152
    yield "cold_higher", high, "C"
    a, x, b, y, c, z = fixture()["events"]
    a["body"] = a["body"][:-1] + b',"unused":NaN}'
    warm = _batch("warm", [a,x,detour(b),detour(c),alt(c),z],
                  [(0,100),(2100,2200),(4200,4300),(6300,6400),(8400,8500),(10500,10600)],
                  {"A":(0,1),"C":(4,5)})
    yield "warm_nonfinite", warm, "C"
    a, x, b, y, c, z = fixture()["events"]
    # Same sale lot on both attempts. A fresh valid replacement cannot
    # be manufactured if it was absent from the original collection.
    raise_return_body = deepcopy(z)
    change(raise_return_body, raise_return)
    prior = _batch("prior", [a,x,b,y,c,detour(raise_return_body),alt(raise_return_body)],
                   [(2500*i,2500*(i+1)) for i in range(7)], {"A":(0,1),"B":(2,3),"C":(4,6)})
    prior["candidates"][2]["back"] = 516152
    yield "original_sale_retry", prior, "ABC"
    t = fixture()
    t["batch"] = "timed-out"
    for i, e in enumerate(t["events"]):
        e.update(start_ms=3500*i, end_ms=3500*(i+1))
    t["events"][-1].update(body=None, end_ms=None, code=None)
    t["candidates"][-1].update(complete=False, tokens=None, back=None, buy=None, sale=None)
    yield "timeout", t, "AB"
    a = fixture()["events"][0]
    a.update(code=429, body=None)
    yield "rate_limited", _batch("429", [a], [(0,50)], {}), ""
