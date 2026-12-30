"""Synthetic profile mutations. Read local public source constants without importing the app."""
import ast
from pathlib import Path
from runpy import run_path

here = Path(__file__).resolve().parent
code = run_path(str(here / "rule.py"))
check = code["check"]
cash, wrapped = code["USDC"], code["WSOL"]
mint, pool = "synthetic mint", "synthetic pool"
sources = here.parents[5] / "outputs/crypto_consensus/data"


def constant(file, name):
    tree = ast.parse((sources / file).read_bytes())
    node, = [n for n in tree.body if isinstance(n, ast.Assign)
             and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    return ast.literal_eval(node.value)


assert constant("market_checks.py", "QUOTE") == code["ORDER"]
assert constant("entry_quotes.py", "_SLIP") == 74
assert constant("entry_quotes.py", "_RAYDIUM") == code["BRIDGES"]


def leg(buy, bridges):
    quote = wrapped if bridges else cash
    edges = [(cash,wrapped,"bridge"+str(i),code["BRIDGES"][i%3],
              10000//bridges + (i < 10000%bridges)) for i in range(bridges)]
    edges.append((quote,mint,pool,"Pump.fun Amm",10000))
    if not buy:
        edges = [(b,a,p,label,w) for a,b,p,label,w in reversed(edges)]
    steps = [dict(input_mint=a,output_mint=b,pool=p,label=label,bps=w)
             for a,b,p,label,w in edges]
    return dict(input_mint=edges[0][0],output_mint=edges[-1][1],input_raw=500000 if buy else 987,
                mode="ExactIn",router="metis",steps=steps,slippage_bps=75)


def sample(bridges=0):
    screen = dict(profile="screen74",dex="pumpswap",mint=mint,pool=pool,
                  quote_mint=wrapped if bridges else cash)
    receipts = {}
    for i, side in enumerate(("buy","sale")):
        quote = screen[side] = leg(i == 0, bridges)
        receipts[side] = dict(side=side,source=code["ORDER"],venue="pumpswap",
                              mint=mint,pool=pool,requested_bps=74,error_free=True,public_only=True,
                              requested_at=10+i*2,received_at=11+i*2,
                              **{k:quote[k] for k in ("input_mint","output_mint","input_raw")})
    return dict(screen=screen,source=code["ORDER"],venue="pumpswap",
                receipts=receipts,missing=dict(buy=None,sale=None))


cases = 0
def verify(x, side=None):
    global cases
    errors = check(x)
    assert type(errors) is tuple
    if side is None:
        assert errors == ()
    elif side == "both":
        assert errors
    else:
        assert len(errors) == 1 and errors[0].startswith(side+"_public_")
    cases += 1


for n in (0,1,2,5):
    verify(sample(n))
for x in (None,{},dict(sample(),source=code["ORDER"]+"/"),dict(sample(),venue="raydium"),
          dict(sample(),receipts={}),sample(6)):
    verify(x,"both")
for key, bad in (("profile","rehearsal75"),("fee_status","resolved"),("dex","raydium"),
                 ("mint",None),("mint",cash),("pool",mint),("quote_mint","other")):
    x = sample()
    x["screen"][key] = bad
    verify(x,"both")
for side, other in (("buy","sale"),("sale","buy")):
    for key in sample()["receipts"][side]:
        x = sample()
        del x["receipts"][side][key]
        verify(x,side)
    for key,bad in (("source",code["ORDER"].replace("order","build")),("source",""),
                    ("venue","raydium"),("side",other),("requested_bps",75),
                    ("requested_bps",74.0),("requested_bps",True),("error_free",False),
                    ("error_free",1),("public_only",1),("public_only",False),
                    ("mint",pool),("pool",mint),("input_mint","other"),("output_mint","other"),
                    ("input_raw",False),("input_raw",123),("unexpected",True)):
        x = sample()
        x["receipts"][side][key] = bad
        verify(x,side)
    for field in ("receipts","screen"):
        x = sample()
        x[field][side] = dict(x[field][other])
        verify(x,side)
        x[field][side] = None
        verify(x,side)
    for key,bad in (("router","other"),("mode","ExactOut"),("steps",[]),
                    ("input_raw",False),("input_mint",[])):
        x = sample()
        x["screen"][side][key] = bad
        verify(x,side)
    for target,key,bad in ((True,"label","Raydium"),(True,"pool","replacement"),
                            (True,"bps",10000.0),(False,"label","Pump.fun Amm"),
                            (False,"pool",pool),(False,"output_mint","detour")):
        x = sample(2)
        index = -1 if target == (side == "buy") else 0
        x["screen"][side]["steps"][index][key] = bad
        verify(x,side)
print(cases,"synthetic public source and venue checks passed")
