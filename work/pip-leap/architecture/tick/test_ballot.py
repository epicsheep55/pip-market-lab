"""Synthetic cases only. No external input."""
import unittest
from unittest.mock import patch
from ballot_tick import *
T=START+2
META=dict(market=['ETH','USDT',5.0],grid={'tickSize':'0.01','minPrice':'0.01','maxPrice':'100000.00'})
ROW=dict(symbol='ETHUSDT',count=60000,lastPrice='100.01',openPrice='100.00',priceChange='0.01',
         priceChangePercent='0.010',highPrice='100.46',lowPrice='99.45',weightedAvgPrice='100.00000000',
         bidPrice='100.00',askPrice='100.02',bidQty='80',askQty='80',quoteVolume='25000000.00000000',
         volume='250000.00000000',lastQty='10.00000000',closeTime=1000*(T-1))
def fake(t=T,later=True):
    ds={'ETHUSDT':META,'BTCUSDT':dict(META,market=['BTC','USDT',5.0])}
    source=[ROW,dict(ROW,symbol='BTCUSDT')]
    both,pri,stats=table({'data':{'rows':ds}},{'data':{'rows':source},'received':t})
    h={(k,'majors'):[(t-a,t-a-1,100.,99.98,100.02)for a in range(960,0,-60)]for k in pri}
    if later:
        for k in pri:h[k,'majors'].append((t+940,t+930,100.5,100.5,100.6))
    return both,pri,stats,h
def one(row=ROW,m=META):
    both,pri,stats,h=fake()
    v=baseline(row,m,T)
    both['ETHUSDT']=(v,row,m)
    return ballot(1,['ETHUSDT'],both,h,T)[0]
class TickTests(unittest.TestCase):
    def test_cross(self):
        x=one();self.assertTrue(x['eligible'])
        self.assertEqual(x['yes'],12)
        self.assertEqual(x['case']['linked']['down'],[7])
        self.assertEqual(x['case']['daily']['down'],[7])
        self.assertEqual(x['case']['last']['down'],[8])
        self.assertIn('VWAP',x['case']['daily']['changed'])
        self.assertNotIn('VWAP',x['case']['linked']['changed'])
        self.assertIn('TURNOVER',x['case']['linked']['changed'])
        self.assertNotIn('TURNOVER',x['case']['daily']['changed'])
        self.assertEqual(x['case']['linked']['min_flips'],1)
        self.assertEqual(x['case']['linked']['flip'],'always')
        self.assertEqual(x['case']['linked']['changes_max'],5)
        self.assertAlmostEqual(x['later']['net'],100*(100.50*.998/100.02-1))
    def test_both_legs(self):
        q,p,stats,h=fake()
        self.assertEqual(p,['BTCUSDT','ETHUSDT'])
        v=ballot(0,p,q,h,T)
        self.assertEqual([z['yes']for z in v],[12,12])
        self.assertEqual([z['case']['linked']['down']for z in v],[[7],[7]])
    def test_missing(self):
        q,p,stats,h=fake();del q['BTCUSDT']
        self.assertEqual(ballot(1,['ETHUSDT'],q,h,T)[0]['excluded'],'missing_btc')
    def test_illiquid(self):
        row=one(dict(ROW,bidQty='0.1'))
        self.assertIn('LIQUIDITY_DATA',row['vetoes'])
        self.assertFalse(row['passed'])
    def test_book_width(self):
        b=one(dict(ROW,askPrice='100.01'))['case']
        self.assertEqual(b['in_book'],1)
        self.assertTrue(b['one_tick_spread'])
        self.assertEqual(one(dict(ROW,askPrice='100.00',bidPrice='99.99'))['case']['in_book'],0)
    def test_precision(self):
        self.assertEqual(one(dict(ROW,priceChangePercent='0.02'))['excluded'],'percent_precision')
        self.assertEqual(one(dict(ROW,weightedAvgPrice='100.1000'))['excluded'],'vwap_precision')
        self.assertEqual(one(dict(ROW,priceChange='0'))['excluded'],'original_change')
        self.assertEqual(one(dict(ROW,quoteVolume='26000000'))['excluded'],'residual')
        self.assertEqual(one(dict(ROW,lastQty='250000'))['excluded'],'quantity')
    def test_modes(self):
        v=D('0.0005')
        self.assertEqual(set(compatible(v,D('0.000'))),{ROUND_HALF_EVEN,ROUND_DOWN})
        self.assertEqual(set(compatible(v,D('0.001'))),{ROUND_HALF_UP})
        self.assertEqual(len(compatible(D('0.01'),D('0.010'))),3)
    def test_tie(self):
        a=Pattern('1'*12,12,True,());b=Pattern('1'*9+'0'*3,9,False,())
        m=assess(a,{1:b,2:a},{1:a,2:a})
        self.assertEqual(m['flip'],'ambiguous');self.assertEqual(m['changes_max'],3)
        mm=assess(a,{1:b,2:a},{1:a,2:b})
        self.assertEqual((mm['flip'],mm['max_flips'],mm['min_flips']),('always',1,1))
    def test_grid(self):
        for d,label in (({'tickSize':'.01'},'no_grid'),({'tickSize':'0'},'no_grid'),({'maxPrice':'100.01'},'limits'),({'tickSize':'0.02'},'off_grid')):
            self.assertEqual(one(ROW,dict(META,grid=META['grid']|d))['excluded'],label)
        self.assertEqual(one(ROW,dict(META,grid=None))['excluded'],'no_grid')
        self.assertEqual(one(dict(ROW,highPrice='100.01'))['excluded'],'extrema')
    def test_secondary(self):
        q,p,stats,h=fake(later=False)
        a=ballot(0,p,q,h,T)
        self.assertTrue(all(z['later']is None for z in a))
        s=q['ETHUSDT'][0]
        for a,b in [(899,950),(1081,1090),(901,1121),(908,907)]:
            self.assertIsNone(observed([(T+b,T+a,100.,99.,101.)],s,T))
        self.assertEqual(observed([(T+1120,T+1080,100.,99.,101.)],s,T)['bid'],99.)
    def test_anchors(self):
        q,p,stats,h=fake()
        x=h['ETHUSDT','majors'];s=q['ETHUSDT'][0]
        a,same=anchors(x,s,T)
        self.assertEqual(len(a),16);self.assertFalse(same)
        self.assertEqual(anchors(x[:1]+x,s,T)[0],a)
        with self.assertRaises(Unsupported):anchors(x[3:6]+x,s,T)
        b=x+[(T-.1,s.at,s.price,100.,100.02)]
        self.assertTrue(anchors(b,s,T)[1])
        h['ETHUSDT','majors']=b
        self.assertEqual(ballot(0,['ETHUSDT'],q,h,T)[0]['excluded'],'already_observed')
    def test_wait(self):
        q,p,stats,h=fake()
        for k in h:h[k]=h[k][-3:]
        self.assertTrue(all(x['excluded']=='incomplete'for x in ballot(0,p,q,h,T)))
    def test_tied_quote_and_duplicates(self):
        info={'data':{'rows':{'ETHUSDT':META,'ETHUSDC':dict(META,market=['ETH','USDC',5.0])}}}
        ticks={'received':T,'data':{'rows':[ROW,dict(ROW,symbol='ETHUSDC')]}}
        q,p,c=table(info,ticks)
        self.assertEqual(p,['ETHUSDC']);self.assertEqual(c['suppressed_quote'],1)
        ticks['data']['rows'].append(dict(ROW,symbol='ETHUSDC'))
        q,p,c=table(info,ticks)
        self.assertEqual(p,['ETHUSDT']);self.assertEqual(c['duplicate'],2)
    def test_no_volatile_selector(self):
        q,p,c,h=fake()
        old=J([ROW,META,h['ETHUSDT','majors']])
        self.assertEqual(ballot(1,p,q,h,T),ballot(1,p,q,h,T))
        self.assertEqual(old,J([ROW,META,h['ETHUSDT','majors']]))
    def test_stale(self):
        for lag in [-.1,120.001]:
            with self.assertRaises(Unsupported):baseline(dict(ROW,closeTime=round((T-lag)*1000)),META,T)
    def test_future(self):
        with patch('ballot_tick.confirm',return_value='stub'),patch('ballot_tick.time.time',return_value=START+35*FREQ+1175):
            with self.assertRaisesRegex(ValueError,'not closed'):snapshot(36)
        with patch('ballot_tick.confirm',return_value='stub'):
            for n in (0,37,False,0.1):
                with self.assertRaises(ValueError):snapshot(n)
if __name__=='__main__':unittest.main()
