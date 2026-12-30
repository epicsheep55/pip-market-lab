"""PIP-485. Many-to-one diagnostic labels in a closed study. No transport or dispatch."""
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace


BASE = Path(__file__).resolve().parents[3]/"operator"
PINS = {
    "study/release.py":"4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
    "study/one/Observations.json":"fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3",
    "study/one/Detail.json":"a409dfc27a460d6098d73dc199f7bf66770ffb05c2e71d6f91f67dc5c8b4270f",
    "trial02/data/entry_quotes.py":"08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107",
    "trial02/data/market_checks.py":"3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76",
}


def pinned(name):
    data = (BASE/name).read_bytes()
    assert sha256(data).hexdigest()==PINS[name]
    return data


def recorded():
    primary = json.loads(pinned("study/one/Observations.json"))
    detail = json.loads(pinned("study/one/Detail.json"))
    counter = Counter()
    for cycle in primary["cycles"]:
        for row in cycle["rows"]:
            attempt = row["attempt"]
            if attempt is None:
                continue
            assert set(attempt)=={"amount","bps","event","method","reason"}
            assert attempt["event"]=="entry_refused"
            counter[attempt["method"]+"."+attempt["reason"]] += 1
    assert counter == {"order.entry_wrong_pool":1,"order.entry_response":1,
                       "order.entry_route_refused":1,"order.entry_impact":1,"build.entry_impact":1}
    assert detail["statuses"]["entry_200"]==counter.total()==5
    assert sum(r["dispatches"] for r in detail["details"])==5
    assert all(r["measures"] is None for r in detail["details"])
    return dict(counter)


def nonobject(module):
    # Select just the post-JSON object-type guard. No request code is evaluated.
    root = ast.parse(pinned("trial02/data/market_checks.py"))
    fn, = [n for n in root.body if getattr(n,"name",None)=="_request"]
    guard, = [n for n in ast.walk(fn) if isinstance(n,ast.If) and
              ast.unparse(n.test)=="not isinstance(data, dict)"]
    assert len(guard.body)==1 and isinstance(guard.body[0],ast.Raise)
    assert ast.unparse(guard.body[0])=="raise Unavailable('invalid response')"
    data = json.loads("[]")
    assert eval(compile(ast.Expression(guard.test),"<object check>","eval"),
                {"__builtins__":{},"isinstance":isinstance,"dict":dict},{"data":data})
    return module["explain"]("entry "+guard.body[0].exc.args[0].value,[])


def check(module):
    pinned("study/release.py")
    pinned("trial02/data/entry_quotes.py")
    observations = recorded()
    assert module["PINS"]["route"]=="0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9"
    parse = module["route"]._order_measure
    unavailable = module["checks"].Unavailable
    unit,bridge = module["USDC"],module["WSOL"]
    asset,pool,other,via,first,second = ("1"*31+str(i) for i in range(2,8))
    assert all(module["checks"].mint_address(s) for s in (asset,pool,other,via,first,second))
    c = SimpleNamespace(mint=asset,pair=pool,dex_id="pumpswap",quote_mint=bridge)
    def hop(src,dst,key,label,amount=500000,out=500000,bps=10000):
        return dict(bps=bps,swapInfo=dict(inputMint=src,outputMint=dst,ammKey=key,
                    label=label,inAmount=str(amount),outAmount=str(out)))
    def audited(key=pool,label="Pump.fun Amm",size=500000,bps=10000):
        return hop(bridge,asset,key,label,size,size,bps)
    lead = hop(unit,bridge,first,"Raydium")
    base = [lead,audited()]
    def explain(steps,**delta):
        req = dict(inputMint=unit,outputMint=asset,inAmount="500000",outAmount="500000",
                   otherAmountThreshold="496300",slippageBps=74,priceImpact=0,
                   swapMode="ExactIn",router="metis",routePlan=steps)
        req.update(delta)
        module["envelope"](req,False)
        assert [module["valid_units"](req[k]) for k in
                ("inAmount","outAmount","otherAmountThreshold")]==[500000,500000,496300]
        with module["capture_split"]() as codes:
            try:
                measured = parse(c,req,unit,asset,500000)
            except unavailable as exc:
                reason = str(exc)
            else:
                assert measured==(496300,0)
                return "control"
        return module["explain"]("entry "+reason,codes)

    assert explain(base)=="control"
    # The second audited portion uses the right key, correct label and conserved totals.
    same = audited(size=250000,bps=5000)
    cases = {
        "changed_pool":explain([lead,audited(key=other)]),
        "same_pool_other_label":explain([lead,audited(label="Raydium")]),
        "same_pool_twice":explain([lead,same,same.copy()]),
        "detour_shape":explain([hop(unit,via,first,"Raydium"),hop(via,asset,pool,"Pump.fun Amm")]),
        "conserved_detour":explain([hop(unit,via,first,"Raydium CLMM"),
                                     hop(via,bridge,second,"Raydium CLMM"),audited()]),
        "nonobject_json":nonobject(module),
        "missing_plan":explain([]),
        "unsupported_router":explain(base,router="other"),
        "input_short":explain([lead,audited(size=499999)]),
    }
    assert list(cases.values()) == (["entry_wrong_pool"]*3+["entry_response"]*3+
                                    ["entry_route_refused"]*3)
    split = audited() | {"candidateSwaps":[{}]}
    assert explain([lead,split])=="entry_candidate_alternatives_other"
    return dict(recorded=observations,synthetic_causes=cases,controls=2,
                raw_measurements_retained=False,network_calls=0,route_requests=0,
                limit="Distinct causes can share each code. None identifies the cause of an individual event.")
