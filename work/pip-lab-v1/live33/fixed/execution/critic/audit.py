"""Fixed Build trial. Pure threshold and impact checks on invented amount metadata."""
import ast
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[3]/"operator/trial02"
PINS = {
    "data/entry_quotes.py":"2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/route_preview.py":"efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "live/routes.py":"28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
}


def tree(name):
    data = (ROOT/name).read_bytes()
    assert sha256(data).hexdigest() == PINS[name]
    return ast.parse(data)


class Refusal(Exception):
    pass


class Over(Refusal):
    pass


def predicates():
    # Only the closed list literal and a scalar arithmetic comparison from the
    # published parser. No packet, address, instruction or transaction decoder.
    route = tree("live/routes.py")
    keys, = [ast.literal_eval(n.value.args[0]) for n in route.body
             if isinstance(n,ast.Assign) and ast.unparse(n.targets[0]) == "_BUILD_FIELDS"]
    assert "priceImpact" not in keys and "priceImpactPct" in keys
    assert "payload.keys() <= _BUILD_FIELDS" in ast.unparse(route)
    test, = [n for n in ast.walk(route) if isinstance(n,ast.Compare) and n.lineno==365]
    assert ast.unparse(test) == "minimum == (out * (10000 - slippage_bps) + 9999) // 10000"
    scalar = compile(ast.Expression(test),"<minimum comparison>","eval")
    def matches(out,minimum):
        return eval(scalar,{"__builtins__":{}},dict(out=out,minimum=minimum,slippage_bps=75))

    # Stop exactly where the parser would begin. Over-cap is a pre-decode hold.
    source = tree("data/route_preview.py")
    measure, = [n for n in source.body if getattr(n,"name","") == "measure"]
    split, = [i for i,n in enumerate(measure.body) if isinstance(n,ast.Try) and
              "decoded = parse_build(" in ast.unparse(n)]
    fn = ast.parse("def prefix(data,c,src,dst,raw):\n    return 'continue'").body[0]
    fn.body = measure.body[:split]+fn.body
    assert not any(isinstance(n,(ast.Import,ast.ImportFrom)) for n in ast.walk(fn))
    env = dict(USDC="stable",Decimal=Decimal,localcontext=localcontext,re=re,
               Unavailable=Refusal,ImpactLimit=Over,impact_text=lambda _:"over",MAX_SLIPPAGE_PCT=1)
    exec(compile(ast.Module([fn],[]),"<preview prefix>","exec"),env)
    scanner = tree("data/entry_quotes.py")
    leg, = [n for n in scanner.body if getattr(n,"name","")=="_leg"]
    text = ast.unparse(leg)
    assert text.index("_route(c, data, src, dst, raw,") < text.index("route_preview.measure(")
    return matches,env["prefix"]


def mixed_cases(run):
    """Drive one intentional refusal at a time. No extra call after either refusal."""
    for target,minimum in (("entry",496250),("exit",492529)):
        for key,bad in (("otherAmountThreshold",str(minimum-1)),
                        ("otherAmountThreshold",str(minimum+1)),
                        ("slippageBps",74),("priceImpact",1.01)):
            for over in (False,True):
                seen = []
                def change(side,data):
                    seen.append(side)
                    if side==target:
                        assert data["otherAmountThreshold"] == str(minimum)
                        data[key] = bad
                        data["priceImpactPct"] = "-0.01000000000000001" if over else "-0.01"
                response = run(edit=change)
                assert seen == (["entry"] if target=="entry" else ["entry","exit"])
                yield target,over,response


def check():
    matches,prefix = predicates()
    fractional = 0
    # 75/10000 reduces to 3/400. This is a complete residue period.
    for out in range(500000,500400):
        exact = out - (out*3//400)
        assert matches(out,exact)
        assert not matches(out,exact-1) and not matches(out,exact+1)
        floor = out*397//400
        assert matches(out,floor) == (out%400==0)
        fractional += int(floor!=exact)
    assert fractional==399 and matches(500000,496250) and matches(496250,492529)
    assert not matches(496250,492528)
    candidate = SimpleNamespace(mint="asset")
    outcomes = dict(prefix_identity_holds=0,mixed_over_first=0,decoder_needed=0)
    for src,dst,amount,out,minimum in (("stable","asset",500000,500000,496250),
                                       ("asset","stable",496250,496250,492529)):
        base=dict(inputMint=src,outputMint=dst,inAmount=str(amount),outAmount=str(out),
                  otherAmountThreshold=str(minimum),slippageBps=75,swapMode="ExactIn",
                  priceImpactPct="-0.01")
        def outcome(delta):
            try:
                return prefix(base|delta,candidate,src,dst,amount)
            except Over:
                return "over"
            except Refusal:
                return "refused"
        assert outcome({})=="continue"
        over = {"priceImpactPct":"-0.010000000000000000000001"}
        for bad in (dict(inAmount=str(amount+1)),dict(inAmount=amount),dict(inputMint=dst),
                    dict(outputMint=src),dict(swapMode="ExactOut")):
            assert outcome(bad|over)=="refused"
            outcomes["prefix_identity_holds"] += 1
        for bad in (dict(otherAmountThreshold=str(minimum-1)),dict(slippageBps=74),
                    dict(priceImpact=1.01)):
            assert outcome(bad)=="continue"
            outcomes["decoder_needed"] += 1
            assert outcome(bad|over)=="over"
            outcomes["mixed_over_first"] += 1
    return dict(residues=400,floor_rejected=fractional,buy_minimum=496250,
                sale_minimum=492529,**outcomes,current_impact_field_permitted=False,
                limit="A preliminary impact refusal cannot establish a validated minimum.",
                approval_granted=False)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
