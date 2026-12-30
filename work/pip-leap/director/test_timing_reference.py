"""All input packets are invented here. The only study read is the authorized method file."""
from timing_reference import *
import unittest
F=Flag('X','USDT','majors','111111111110','1000','100','99.98',-120000,'5',False)
A=Quote(F.symbol,F.team,60000,60500,62000,'99.58','100.40')
B=Quote(F.symbol,F.team,900000,900000,900000,'100.4','100.5')

def samples():
    x=[start(i,[F],[A,B]) for i in (1,2,3,19,22,25)]
    y=replace(F,base='Y',team='gaming',minimum='0.695606')
    cheap=replace(A,ask='99.2',bid='99.18')
    x.append(start(26,[y],[replace(q,symbol=y.symbol,team=y.team)for q in [cheap,B]]))
    x.append(start(27,[F],[replace(B,bid='94')]))
    x.append(start(28,[F],[cheap]))
    x.append(start(29,[replace(F,minimum=None)],[]))
    return sorted(x+[start(i,[]if i%2 else None,[])for i in range(1,37)if i not in {r['slot']for r in x}],key=lambda x:x['slot'])
class ReferenceTests(unittest.TestCase):
    def test_frozen(self):
        row=replace(F,base='A',team='gaming',turnover='999.99',minimum='.1',supported=True)
        r=start(1,[F,row],[replace(A,symbol=row.symbol,team=row.team),B])
        self.assertEqual((r['candidates'],r['symbol'],r['paired']),(['XUSDT','AUSDT'],'XUSDT',False))
        self.assertEqual(r['minimum'],'above')
        self.assertEqual(rank([F,replace(row,turnover='1000')])[0].base,'A')
        self.assertEqual(rank([F,replace(row,votes='111111111111')])[0].base,'A')
    def test_no_substitution(self):
        self.assertFalse(rank([replace(F,votes='001111111111'),replace(F,votes='11111111111?'),replace(F,team='stable')]))
        with self.assertRaises(AssertionError):rank([F,F])
    def test_ask_time(self):
        self.assertIs(select([A],F,60000)[0],A)
        for q in (replace(A,market_ms=59999),replace(A,market_ms=150001,observer_ms=150010,receipt_ms=160000),
                  replace(A,receipt_ms=180001),replace(A,observer_ms=59000),replace(A,observer_ms=63000),
                  replace(A,symbol='XUSDC'),replace(A,healthy=False),replace(A,team='other'),replace(A,bid='100.40')):
            self.assertIsNone(select([q],F,60000)[0])
    def test_receipt_order(self):
        early=replace(A,market_ms=70000,observer_ms=70000,receipt_ms=71000,ask='101')
        old=replace(A,receipt_ms=130000,bid='97.9',ask='98')
        r=start(1,[F],[old,early,B])
        self.assertEqual(r['later_ask']['ask'],'101')
        self.assertLess(r['difference'],0)
        self.assertEqual(r['ask_diag'][0],{'reversal':1})
    def test_dispute(self):
        bad=replace(A,ask='100.44')
        self.assertEqual(select([bad,A],F,60000)[2],'unresolved')
        later=replace(bad,receipt_ms=63000)
        self.assertEqual(select([later,A,A],F,60000),(A,{'conflict':1,'duplicates':1},'observed'))
    def test_both_holds(self):
        latest=replace(A,market_ms=150000,observer_ms=180000,receipt_ms=180000)
        last=replace(B,market_ms=990000,observer_ms=1000000,receipt_ms=1020000)
        r=start(1,[F],[latest,B])
        self.assertEqual((r['delayed_duration_ms'],r['ask_spacing_ms']),(750000,270000))
        self.assertEqual(start(1,[F],[A,last])['delayed_duration_ms'],930000)
        self.assertEqual(start(1,[F],[replace(A,receipt_ms=180000),B])['paired'],True)
        self.assertFalse(start(1,[F],[A,replace(last,receipt_ms=1020001)])['paired'])
    def test_equality(self):
        for z in ('99.7','99.8','99.9'):
            for y in ('99.7','99.8','99.9'):
                r=start(1,[replace(F,ask=z,bid='99.5')],[replace(A,ask=y,bid='99.5'),replace(B,bid='100')])
                self.assertEqual(r['transition'],signed(Q('99.8')-Q(z))+' to '+signed(Q('99.8')-Q(y)))
    def test_affordability(self):
        self.assertEqual(STRESSED,Q('0.695606'))
        for floor,expected in [('0.82',('within','above')),('0.820001',('above','above')),
                ('0.695606',('within','within')),('0.695607',('within','above')),(None,('unknown','unknown'))]:
            r=start(1,[replace(F,minimum=floor)],[A,B])
            self.assertEqual((r['minimum'],r['stress']),expected)
    def test_contribution(self):
        x=start(1,[F],[A,B])
        y=start(1,[F],[replace(A,bid='100.38'),B])
        self.assertEqual(x['difference'],Q('-.3992'))
        self.assertEqual(x['difference'],y['difference'])
        self.assertEqual(x['attribution']['midpoint'],y['attribution']['half_spread'])
        self.assertEqual(x['attribution']['midpoint'],0)
    def test_single(self):
        a=summarize([start(1,[F],[A,B])])
        self.assertIsNone(a['omit_asset']['X'])
        self.assertIsNone(a['omit_start'][1])
        self.assertIsNone(a['second']['difference'])
        self.assertIsNone(summarize([])['median'])
    def test_partial_and_matched(self):
        a=summarize(samples())
        self.assertEqual((a['records'],a['selected'],a['paired']['n']),(36,10,7))
        self.assertEqual((a['first']['n'],a['second']['n']),(3,4))
        self.assertEqual(a['median'],Q('-.3992'))
        self.assertEqual(a['original_win_bounds'],[7,9])
        self.assertEqual(a['delayed_win_bounds'],[1,4])
        self.assertEqual(a['transitions']['positive to negative'],6)
        self.assertEqual(len(a['transitions']),9)
        self.assertEqual(a['all_ask_direction']['positive'],2)
        self.assertEqual(a['matched_price_direction']['positive'],1)
        self.assertGreater(a['paired']['original']['mean'],0)
        self.assertLess(a['original_available']['mean'],0)
        self.assertLess(max(a['omit_start'].values()),0)
        self.assertGreater(a['omit_asset']['X'],0)
    def test_cheaper_but_still_negative(self):
        r=start(1,[F],[replace(A,ask='99',bid='98.99'),replace(B,bid='98')])
        self.assertEqual(r['transition'],'negative to negative')
        self.assertGreater(r['difference'],0)
    def test_identical_cash(self):
        r=start(1,[F],[replace(A,ask=F.ask),B])
        self.assertEqual(r['difference'],0)
        self.assertEqual(r['ask_spacing_ms'],180000)
        self.assertNotEqual(r['original']['net'],0)

def encode(x):
    if isinstance(x,Q):return str(x)
    raise ValueError('unexpected type')
if __name__=='__main__':
    rc=unittest.main(exit=False)
    if not rc.result.wasSuccessful():raise SystemExit(1)
    report=dict(protocol=IDENTITY,scope='Entirely synthetic, exact fractions in percentage points. Difference is delayed minus original.',example=summarize(samples()))
    path=ROOT/'timing-synthetic.json'
    data=(json.dumps(report,default=encode,indent=2)+'\n').encode()
    if path.exists():assert data==path.read_bytes()
    else:
        with path.open('xb')as output:output.write(data)
