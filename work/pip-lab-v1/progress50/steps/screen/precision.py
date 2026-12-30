"""Refine the conflict guard without touching the original, discarded or staged versions."""
from pathlib import Path
import sys
F=Path(__file__).resolve().parent
sys.path.insert(0,str(F))
import stage as s
assert s.F==F and __debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
assert sys.argv[1:]in (['build'],['check'])
start=s.source('revision')
out=s.source('refined')
k='data/entry_quotes.py'
test='tests/test_order_consistency.py'
before=s.check('revision')
assert s.digest(s.json.dumps(before,sort_keys=True).encode())=='1d3a3f73c06135e4e8c3f233232109cfb1585f0685e4d71c289b7396028ec859'
b=s.blob(start/k).decode('utf-8').replace('\r\n','\n')
assert s.digest(s.blob(start/k))=='f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035'
begin=b.index('    value = data.get("priceImpact")')
end=b.index('    if type(value) is Decimal:',begin)
b=b[:begin]+'''    value = data.get("priceImpact")
    ratio = data.get("priceImpactPct")
    if "priceImpact" not in data or ratio is not None:
        if (type(ratio) is not str or not 0 < len(ratio) <= 40
                or not re.fullmatch(r"-?[0-9]+(?:\\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?", ratio)):
            raise Unavailable("missing price impact" if "priceImpact" not in data
                              else "invalid price impact")
        # Scaling by 100 adjusts the exponent without context-dependent
        # overflow, underflow, traps or precision loss.
        sign, digits, exponent = Decimal(ratio).as_tuple()
        legacy = Decimal((sign, digits, exponent + 2))
        if "priceImpact" not in data:
            value = legacy
        else:
            if type(value) not in (int, float, Decimal):
                raise Unavailable("invalid price impact")
            points = Decimal(str(value))
            cap = Decimal(str(MAX_SLIPPAGE_PCT))
            if (not points.is_finite() or points.copy_abs() > 100 or legacy.copy_abs() > 100
                    or (legacy.copy_abs() > cap) != (points.copy_abs() > cap)
                    or legacy < 0 < points or points < 0 < legacy):
                raise Unavailable("conflicting price impact")
            # Only the short, bounded legacy input participates in arithmetic.
            # Its grammar bounds the exponent to ±999 and length to 40.
            # Form exact agreement endpoints without rounding the new field.
            with localcontext(prec=1200, Emin=-2400, Emax=2400, clamp=0):
                tolerance = Decimal("0.000001")
                if not legacy - tolerance <= points <= legacy + tolerance:
                    raise Unavailable("conflicting price impact")
'''+b[end:]
b=b.replace('    if platform is not None and "amount" in platform:', '''    fee_asset = data.get("feeMint")
    if fee_asset is not None and (type(fee_asset) is not str or fee_asset not in (src, dst)):
        raise Unavailable("invalid platform fee denomination")
    if platform is not None and "amount" in platform:''')
b=b.replace('                or fee_out and data.get("feeMint") != dst):','''                or fee_out and data.get("feeMint") != dst
                or not fee_in and fee_asset == src and raw * data.get("feeBps", 0) // 10_000):''')
assert b.count('invalid platform fee denomination')==1 and b.count('and raw * data.get')==1
t=s.blob(start/test).decode().replace('\r\n','\n')
t+=r'''

class ContextTests(unittest.TestCase):
    def test_opposing_tiny_signs_independent_of_ambient_context(self):
        from decimal import localcontext, Inexact, Underflow
        with localcontext(prec=7, Emin=-95, Emax=96) as ctx:
            ctx.traps[Inexact] = True
            ctx.traps[Underflow] = True
            for points,old in (('1e-124','-1e-126'),('1e-6','1e+95'),
                               ('1.00000001','0.00999999999999'),('0.0000010001','0')):
                with self.assertRaises(q.Unavailable):
                    q._impact({'priceImpact':Decimal(points),'priceImpactPct':old})
            with self.assertRaises(q.Unavailable):
                q._impact({'priceImpactPct':'9.9e999'})
            self.assertGreater(q._impact({'priceImpactPct':'1e-126'}),0)
            self.assertEqual(q._impact({'priceImpact':Decimal('1e-6'),'priceImpactPct':'1e-999'}),1e-6)

    def test_valid_redundant_digits_remain_valid(self):
        self.assertEqual(q._impact({'priceImpact':Decimal('0.25'+'0'*90),'priceImpactPct':'0.0025'}),.25)
        with self.assertRaises(q.Unavailable):
            q._impact({'priceImpact':Decimal('0.250001'+'0'*90+'1'),'priceImpactPct':'0.0025'})

    def test_three_decimal_signals_in_agreement(self):
        for n in ('0','1','-1','0.0000001','0.203000123'):
            self.assertEqual(q._impact({'priceImpact':Decimal(n),'priceImpactPct':str(Decimal(n)/100)}),abs(float(n)))

    def test_zero_explicit_charge_not_proof_of_multiple_units(self):
        d=_response(dict(inputMint=USDC,outputMint=TOKEN,amount='500003'),False)
        leaf=d['routePlan'][0]['swapInfo']
        leaf.update(inAmount='500003',outAmount='270')
        d.update(outAmount='270',feeBps=37,feeMint=USDC,platformFee={'feeBps':37,'amount':0,'feeMint':USDC})
        with self.assertRaises(q.Unavailable):
            q._screen_metadata(d,USDC,TOKEN,500003,270,{})

    def test_malformed_fee_denomination_held_even_if_zero(self):
        for fee_asset in ([],{},False,0,'',WSOL):
            d=_response(dict(inputMint=USDC,outputMint=TOKEN,amount='500003'),False)
            d.update(feeBps=0,feeMint=fee_asset,platformFee={'feeBps':0,'amount':'0','feeMint':fee_asset})
            d['routePlan'][0]['swapInfo']['inAmount']='500003'
            with self.assertRaises(q.Unavailable):
                q._screen_metadata(d,USDC,TOKEN,500003,int(d['outAmount']),{})
'''
for name in before:
    v={k:b.encode(),test:t.encode()}.get(name)
    if v is None:v=s.blob(start/name)
    if sys.argv[1]=='build':s.write(out/name,v)
    else:assert s.blob(out/name)==v
s.check('refined')
print('patch',s.digest(b.encode()))
