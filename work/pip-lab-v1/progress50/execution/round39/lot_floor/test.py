"""Fresh synthetic weights only. No corpus, installed modules or external inputs."""
import ast, json, math, runpy
from collections import Counter
from decimal import Decimal as D, localcontext
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

here = Path(__file__).resolve().parent
kit = here.parents[1]/"round37"
screen = here.parents[2]/"steps/screen"


def pinned(path, digest):
    assert sha256(path.read_bytes()).hexdigest() == digest
    return path


lab = runpy.run_path(str(pinned(kit/"check.py","af7a0bcd881293bd40d8e565a6aa30c8dc54adcfba8040f1b3ff3713c78a0bd8")))
seed = runpy.run_path(str(pinned(kit/"seed.py","64d599e1f2ca822f0b2b7fd54342d7c6840aed5b9ef0617f44b0cfee92a661cd")))["seed"]
old = lab["isolate"](screen/"before/data/entry_quotes.py",lab["ORIGINAL"])
new = lab["isolate"](screen/"revision/data/entry_quotes.py","f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035")
parser = pinned(screen/"revision/data/market_checks.py","7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107")
assert any(isinstance(n,ast.keyword) and n.arg=="parse_float" and
           ast.unparse(n.value)=="Decimal if url == QUOTE else float"
           for n in ast.walk(ast.parse(parser.read_bytes())))
assert "_screen_metadata" not in old


def pair(k):
    row = seed("weights","keep","consistent","synthetic",direct=k==10000,split=k<10000)
    for side in ("buy","sale"):
        legs = row[side]["routePlan"]
        bridge = legs[:2] if side=="buy" else legs[-2:]
        for field in ("inAmount","outAmount"):
            total = sum(int(s["swapInfo"][field]) for s in bridge)
            for s,b in zip(bridge,(k,10000-k)):
                amount, rem = divmod(total*b,10000)
                assert amount>0 and rem==0
                s["swapInfo"][field] = str(amount)
        for s,b in zip(bridge,(k,10000-k)):
            s["bps"] = b
            s["percent"] = b/100 if side=="buy" else json.loads(f"{b}e-2",parse_float=D)
    return row


totals = Counter()
examples = {}
def probe(name, value):
    # Compare the supplied decimal spelling independently via rational arithmetic.
    expect = Fraction(str(value)) == Fraction(k,100)
    first["percent"] = value
    try:
        new["_screen_metadata"](quote,quote["inputMint"],quote["outputMint"],
                                 int(quote["inAmount"]),int(quote["outAmount"]),{})
        ok = True
    except lab["Unavailable"] as exc:
        assert str(exc) == "conflicting route percentage"
        ok = False
    assert ok == expect, (name,k,value)
    totals[name,ok] += 1
    if not ok:
        examples.setdefault(name,(k,str(value)))


with localcontext() as ctx:
    ctx.prec = 64
    for k in range(1,10001):
        row = pair(k)
        for version in (old,new):
            assert lab["verdict"](version,row) == ("keep","both"), k
        quote = row["buy"]
        first = quote["routePlan"][0]
        exact = D(k)/100
        probe("JSON decimal",json.loads(format(exact,".32f"),parse_float=D))
        probe("JSON exponent",json.loads(f"{k}e-2",parse_float=D))
        probe("direct division",k/100)
        if k%100==0:
            probe("integer",k//100)
        for sign in (-1,1):
            probe("adjacent float", math.nextafter(k/100,sign*math.inf))
            probe("decimal tail",json.loads(str(exact+sign*D("1e-30")),parse_float=D))
            probe("one bp",exact+sign*D(".01"))
        probe("rounded integer",round(exact))
        probe("rounded tenth",round(exact,1))
        probe("float multiplication",k*.01)
        probe("float complement",100-(10000-k)/100)
        # An original total-weight failure must survive the optional metadata check.
        first.update(bps=k-1,percent=(k-1)/100)
        for version in (old,new):
            assert lab["verdict"](version,row)==("hold","buy"), k

print("10,000 valid pairs and 10,000 invalid totals matched both versions")
print("single-value probes",totals.total())
for name in sorted({n for n,_ in totals}):
    print(name, "keep",totals[name,True],"hold",totals[name,False],examples.get(name,""))
