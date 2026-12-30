"""Synthetic last-trade audit. Isolated public source definitions only.
No network, market records, order handling or app state. Use Python -I -B.
"""
from pathlib import Path
from types import ModuleType
from fractions import Fraction as F
from decimal import Decimal as D
import ast, json, math, re, sys, unittest

ROOT = Path(__file__).resolve().parents[2] / "pip-marks"

def local_definitions(name, relative, defs, constants):
    """Load the named mathematical helpers without the transport or scanner."""
    path = ROOT / relative
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    keep = []
    for n in tree.body:
        if isinstance(n, ast.ImportFrom) and n.module in ("__future__","decimal","dataclasses"):
            keep.append(n)
        elif isinstance(n, ast.Import) and all(x.name in {"math","re"} for x in n.names):
            keep.append(n)
        elif isinstance(n, (ast.FunctionDef,ast.ClassDef)) and n.name in defs:
            keep.append(n)
        elif isinstance(n, ast.Assign) and len(n.targets)==1 and getattr(n.targets[0],"id",None) in constants:
            keep.append(n)
    mod = ModuleType(name)
    sys.modules[name] = mod
    exec(compile(ast.Module(body=keep, type_ignores=[]),str(path),"exec"),vars(mod))
    if not all(hasattr(mod,n) for n in defs | constants):
        raise RuntimeError("Public helper definitions changed")
    return mod

feed = local_definitions("_audit_public","data/spot_public.py",
    {"Spot","_json_decimal","_distinct_fields","_number","_quote_amount","_minimum","_markets","_spot"},
    {"_BASE","_DECIMAL","_Market"})
panel = local_definitions("_audit_panel","agents/spot_panel.py",
    {"_Rules","_number","_problem","_changes","_vote","_reading","_market","_liquidity","_tally","evaluate"},
    {"_RULES","AGENTS","VETOES","MAX_AGE","MAX_GAP","_WINDOWS"})

def rawnum(x):
    """Raw exact positive quantities for this test, including tick values."""
    if isinstance(x,str):
        if not re.fullmatch(r"[0-9]{1,32}(?:\.[0-9]{1,32})?",x):
            raise ValueError("invalid fixed-point token")
        n = D(x)
    elif type(x) is int or isinstance(x,D):
        n = D(x)
    else:
        raise ValueError("missing, inexact or wrong type")
    if not n.is_finite() or len(n.as_tuple().digits)>64 or not D("1e-32")<=n<=D("1e32"):
        raise ValueError("invalid magnitude")
    return F(n)

def decode(s):
    def numeric(x):
        if len(x)>96:
            raise ValueError("numeric token too long")
        return D(x)
    def constant(x):
        raise ValueError("non-finite token")
    return json.loads(s,parse_float=numeric,parse_int=numeric,parse_constant=constant,
                      object_pairs_hook=feed._distinct_fields)

def tick(last, step, direction, floor=None, cap=None):
    p, t = rawnum(last), rawnum(step)
    m = None if floor is None else rawnum(floor)
    M = None if cap is None else rawnum(cap)
    if direction not in (-1,0,1) or p%t:
        raise ValueError("off-grid price or invalid direction")
    moved = p + direction*t
    for x in (p,moved):
        if x<=0 or (m is not None and x<m) or (M is not None and x>M):
            raise ValueError("out of price bounds")
    return moved

def quant(x, places, half_up):
    """Exact rational reference. These two rounding rules are hypothetical."""
    scale = 10**places
    whole,rem = divmod(abs(x.numerator)*scale,x.denominator)
    up = 2*rem>x.denominator or (2*rem==x.denominator and (half_up or whole%2==1))
    return F((1 if x>=0 else -1)*(whole+int(up)),scale)

def replace_trade(Q,B,p,q,step):
    """Fixed timestamp and count, unchanged base quantity. Exact, no rounding."""
    if min(Q,B,p,q,p+step)<=0 or q>B:
        raise ValueError("invalid trade")
    quote = Q + q*step
    if quote<=0:
        raise ValueError("invalid turnover")
    return quote, quote/B

def ticker(base="ETH",**changes):
    row = dict(symbol=base+"USDT",lastPrice="100",highPrice="103",lowPrice="96",
               weightedAvgPrice="99",bidPrice="99.98",askPrice="100.02",
               bidQty="100",askQty="100",count=60000,quoteVolume="30000000",
               priceChangePercent="2.000")
    row.update(changes)
    return feed._spot(row,(base,"USDT",None),10000)

def ballot(s, btc=None):
    reference = btc if btc is not None else ticker("BTC",priceChangePercent="-4.000")
    history = tuple((s.at-a,s.price*(1-a/100000)) for a in range(900,0,-100))
    return {v["agent"]:v["vote"] for v in panel.evaluate(s,"majors",reference,history,s.at)["votes"]}

class Audit(unittest.TestCase):
    def test_raw_tokens(self):
        for raw in ('1e-8','"0.00000001"'):
            self.assertEqual(rawnum(decode(raw)),F(1,10**8))
        for raw in ('"1e-8"','true','null','NaN','"0"','1e-400','1'*97,'{"p":1,"p":2}'):
            with self.assertRaises(ValueError,msg=raw[:12]):
                rawnum(decode(raw))
        with self.assertRaises(ValueError):
            rawnum(.01)

    def test_omitted_fields(self):
        a=ticker(openPrice="98",lastQty="1",volume="200")
        b=ticker(openPrice="99",lastQty="2",volume="300")
        self.assertEqual(a,b)
        for key in ("openPrice","lastQty","volumeBase","tickSize"):
            self.assertFalse(hasattr(a,key))
        self.assertEqual(a.volume,30000000)

    def test_tick_metadata(self):
        args = dict(floor="0.10",cap="2.00")
        self.assertEqual(tick("1.15","0.05000000",-1,**args),F("1.10"))
        self.assertEqual(tick("1.15","0.05",1,**args),F("1.20"))
        self.assertEqual(tick("1.16","0.01",1,**args),F("1.17"))
        for p,d in (("1.16",1),("1.16",-1),("0.10",-1),("2.00",1)):
            with self.assertRaises(ValueError):
                tick(p,"0.05",d,**args)
        def entry(t):
            return dict(symbol="ETHUSDT",status="TRADING",isSpotTradingAllowed=True,
                baseAsset="ETH",quoteAsset="USDT",filters=[dict(filterType="PRICE_FILTER",tickSize=t)])
        normalized=feed._markets({"symbols":[entry("0.05"),entry("0.01")]})
        self.assertEqual(normalized,{"ETHUSDT":("ETH","USDT",None)})
        # Deliberately incompatible raw definitions cannot be recovered from that tuple.
        self.assertEqual(len({rawnum(x["filters"][0]["tickSize"]) for x in (entry("0.05"),entry("0.01"))}),2)

    def test_daily_percent_precision(self):
        O,P,t=F(10000),F("10000.04"),F("0.01")
        raw=[100*(x/O-1) for x in (P,P+t,P-t)]
        self.assertEqual(raw,[F("0.0004"),F("0.0005"),F("0.0003")])
        self.assertEqual([quant(x,3,True) for x in raw],[0,F("0.001"),0])
        self.assertEqual([quant(x,3,False) for x in raw],[0,0,0])
        self.assertEqual(ballot(ticker(priceChangePercent="0.000"))["DIRECTION"],"NO")
        self.assertEqual(ballot(ticker(priceChangePercent="0.0004"))["DIRECTION"],"YES")
        self.assertEqual(raw[2]-raw[0],F("-0.0001"))

    def test_zero_shock_parity_and_naive_reversal(self):
        # Six VWAP decimals and three percentage decimals are hypothetical here.
        O=F(100)
        P=F("100.000004")
        B,Q=F(200000),F("20000000.72")
        raw_w=Q/B
        raw_pct=100*(P-O)/O
        self.assertEqual(raw_w,F("100.0000036"))
        self.assertEqual(raw_pct,F("0.000004"))
        self.assertEqual(quant(raw_w,6,True),P)
        self.assertEqual(quant(raw_pct,3,True),0)
        # Feasible aggregate tape with opening price 100 and unit last quantity.
        # A positive base quantity at 100 can be split to reach 60000 trades.
        tape=[(O,F(199993)),(F(96),F(1)),(F(103),F(1)),
              (F("100.43"),F(3)),(F("100.429996"),F(1)),(P,F(1))]
        self.assertEqual(sum(q for p,q in tape),B)
        self.assertEqual(sum(p*q for p,q in tape),Q)
        baseline=dict(lastPrice="100.000004",weightedAvgPrice="100.000004",
                      priceChangePercent="0.000",quoteVolume="20000000.72")
        base=ticker(**baseline)
        shifted=ticker(**(baseline | dict(weightedAvgPrice="100.0000036",priceChangePercent="0.000004")))
        self.assertEqual(replace_trade(Q,B,P,F(1),0),(Q,raw_w))
        self.assertEqual(ballot(base),ballot(ticker(**dict(baseline))))
        old,new=ballot(base),ballot(shifted)
        self.assertEqual({a for a in old if old[a]!=new[a]},{"DIRECTION","VWAP"})
        self.assertEqual((sum(x=="YES" for x in old.values()),sum(x=="YES" for x in new.values())),(9,11))
        def verdict(s):
            history=tuple((s.at-a,s.price*(1-a/100000)) for a in range(900,0,-100))
            return panel.evaluate(s,"majors",ticker("BTC",priceChangePercent="-4.000"),history,s.at)["passed"]
        self.assertFalse(verdict(base))
        self.assertTrue(verdict(shifted))


    def test_vwap_rounding(self):
        B,q,t=F(10000),F(1),F("0.000001")
        W=F("100.0000000049")
        _,out=replace_trade(B*W,B,F(100),q,t)
        self.assertEqual(out,F("100.0000000050"))
        self.assertEqual(quant(out,8,True),F("100.00000001"))
        self.assertEqual(quant(out,8,False),F(100))
        self.assertEqual(quant(quant(W,8,True)+q*t/B,8,True),F(100))

    def test_turnover_replacement(self):
        Q,W=replace_trade(F(5000000),F(50000),F(100),F("0.01"),F("-0.01"))
        self.assertEqual(Q,F("4999999.9999"))
        self.assertEqual(W,F("99.999999998"))
        self.assertEqual(quant(W,8,True),100)
        for vol,expected in (("5000000","YES"),("4999999.9999","NO")):
            result=ballot(ticker(quoteVolume=vol))
            self.assertEqual(result["LIQUIDITY_DATA"],expected)
            self.assertEqual(result["TURNOVER"],"NO")

    def test_turnover_nextafter(self):
        q="4999999.9999999999"
        self.assertEqual(float(q),5000000)
        self.assertEqual(feed._quote_amount(q),math.nextafter(5000000,-math.inf))
        self.assertEqual(panel._reading(feed._quote_amount(q),5000000,",.0f"),"<5,000,000")

    def test_same_aggregates_different_extreme(self):
        a,b=[100,98,100,102,102],[100,98,101,101,102]
        def stats(s):return (s[0],max(s),min(s),s[-1],len(s),sum(s))
        self.assertEqual(stats(a),stats(b))
        a[-1]=b[-1]=101
        self.assertEqual((max(a),max(b),sum(a),sum(b)),(102,101,501,501))

    def test_impossible_residual(self):
        # Both naive average prices lie inside 10..20 but only Q=160 is feasible.
        self.assertTrue(10<=F(150,10)<=20)
        self.assertEqual(F(150-20*6,10-6),F("7.5"))
        self.assertLess(150-20*6,10*(10-6))
        self.assertEqual(160-20*6,10*(10-6))

    def test_replacement_is_not_append(self):
        Q,B,last,qty=map(F,(500,5,100,1))
        self.assertEqual(replace_trade(Q,B,last,qty,1),(501,F("100.2")))
        self.assertEqual((Q+101)/(B+1),F(601,6))

    def test_btc_propagation(self):
        for change,out in (("-4.000","YES"),("-4.010","NO")):
            btc=ticker("BTC",priceChangePercent=change)
            self.assertEqual(ballot(btc,btc)["MARKET_RISK"],out)
            self.assertEqual(ballot(btc,btc)["DIRECTION"],"NO")
        self.assertEqual(ballot(ticker(priceChangePercent="-4.010"))["MARKET_RISK"],"YES")

    def test_distance_decimal_disagreement(self):
        s=ticker(lastPrice="100.15")
        self.assertEqual((F("100.15")-100)*10000/100,15)
        self.assertGreater((s.price-100)*10000/100,15)
        self.assertEqual(ballot(s)["LIQUIDITY_DATA"],"NO")
        self.assertEqual(ballot(ticker(lastPrice="100.14"))["LIQUIDITY_DATA"],"YES")

    def test_range_decimal_disagreement(self):
        s=ticker(lastPrice="0.1055",lowPrice="0.1000",highPrice="0.1100",
                 weightedAvgPrice="0.104",bidPrice="0.10549",askPrice="0.10551")
        self.assertEqual(100*(F("0.1055")-F("0.1")),55*(F("0.11")-F("0.1")))
        self.assertLess(100*(s.price-s.low)/(s.high-s.low),55)
        self.assertEqual(ballot(s)["RANGE_POSITION"],"NO")

    def test_vwap_alias(self):
        for p,expected in (("100.000000000000001","NO"),("100.00000000000001","YES")):
            self.assertGreater(F(p),100)
            self.assertEqual(ballot(ticker(lastPrice=p,weightedAvgPrice="100"))["VWAP"],expected)

    def test_primary_precision(self):
        t="150000000.00000001"
        self.assertGreater(F(t),150000000)
        self.assertEqual(feed._quote_amount(t),150000000)
        self.assertGreater(feed._quote_amount("150000000.00000010"),150000000)

    def test_tally_is_not_gate(self):
        def mark(misses):
            return panel._tally([panel._vote(a,a not in misses,a,100) for a in panel.AGENTS],0)
        a,b=mark({"TURNOVER","ACTIVITY"}),mark({"MARKET_RISK","ACTIVITY"})
        self.assertEqual((a["yes"],b["yes"]),(10,10))
        self.assertTrue(a["passed"])
        self.assertFalse(b["passed"])

    def test_synthetic_slot_conservation(self):
        # Deliberately assigned statuses for denominator arithmetic only.
        rows=[("unsupported","stable")]+[("stable","unsupported")]*2
        rows+=[("flip","stable")]*5+[("flip","flip")]*2+[("stable","stable")]*22
        self.assertEqual(2+1+1+len(rows),36)
        both=[r for r in rows if "unsupported" not in r]
        self.assertEqual(len(both),29)
        self.assertEqual(sum("flip" in r for r in both),7)
        self.assertEqual(sum(r.count("flip") for r in both),9)
        self.assertEqual(sum(r.count("stable")==2 for r in both),22)

if __name__=="__main__":
    unittest.main(verbosity=2)

