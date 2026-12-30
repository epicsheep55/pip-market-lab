"""No file or network data. Synthetic acquisition packets and adversarial checks."""
import unittest
from copy import deepcopy
from study_tick import *
T=99000
def basic(slot=0):
    row=dict(symbol='ETHUSDT',count=60000,lastPrice='100.01',openPrice='99.95',priceChange='0.06',
             priceChangePercent='0.060',highPrice='100.50',lowPrice='99.00',weightedAvgPrice='100.00000000',
             bidPrice='100',askPrice='100.02',bidQty='30',askQty='30',quoteVolume='50000000',
             volume='500000',lastQty='10',closeTime=(T-1)*1000)
    tick=dict(n=slot,received=T,status='ready',data=dict(rows=[row,dict(row,symbol='BTCUSDT')]))
    meta=dict(n=slot//3,received=T-120,status='ready',data=dict(rows={}))
    for a in ('ETH','BTC'):
        meta['data']['rows'][a+'USDT']=dict(market=[a,'USDT',5.0],
                  grid=dict(tickSize='0.01',minPrice='0.01',maxPrice='20000.0'))
    local=[]
    for step in range(900,0,-60):
        local.append(dict(received=T-step,status='ready',data=dict(
            rows=[['ETHUSDT','majors',T-step-1,99.9,99.8,99.92]])))
    local.append(dict(received=T+910,status='ready',data=dict(rows=[['ETHUSDT','majors',T+900,101,100.9,101.1]])))
    return tick,meta,local
def eth(packet):
    return next(z for z in frame(*packet)['rows'] if z['base']=='ETH')

class TickTest(unittest.TestCase):
    def test_simultaneous_votes_and_book_support(self):
        # Independent rendering of the signals team's aggregate boundary.
        packet=basic()
        r=packet[0]['data']['rows'][0]
        r.update(lowPrice='92.37',highPrice='106.38',lastPrice='100.08',openPrice='100.07',
                 priceChange='0.01',priceChangePercent='0.010',quoteVolume='25000000',
                 volume='249821.45260782',lastQty='24982.14526078',weightedAvgPrice='100.07147',
                 bidPrice='100.22',askPrice='100.24',bidQty='80',askQty='80')
        for d in packet[2][:-1]:d['data']['rows'][0][3]=100.07
        result=eth(packet)
        self.assertEqual((result['yes'],result['inbook']),(11,0))
        self.assertEqual([result['results'][m]['max_changed']for m in SCENARIOS],[5,6,8])
        self.assertEqual(result['results']['full']['votes'][0][0].count('1'),3)
        r.update(bidPrice='100.07',askPrice='100.09')
        alternate=eth(packet)
        self.assertEqual((alternate['yes'],alternate['inbook']),(11,2))
        self.assertEqual(alternate['results']['full']['votes'][0][0].count('1'),4)
        self.assertEqual(alternate['results']['full']['max_changed'],7)
    def test_zero_shift(self):
        raw=basic()[0]['data']['rows'][0]
        raw.update(openPrice='100',lastPrice='100.000004',priceChange='0.000004',
                   weightedAvgPrice='100.000004',priceChangePercent='0.000',quoteVolume='50000001.95')
        market=['ETH','USDT',5.0]
        self.assertGreater(same_at_zero(raw,market,T),0)
        naive=dict(raw,weightedAvgPrice='100.0000039',priceChangePercent='0.000004')
        h=lookback([(T-i,T-i,99.9)for i in range(900,0,-60)],T,T)
        b=parser._spot(dict(raw,symbol='BTCUSDT'),['BTC','USDT',5.0],T)
        old=ballot(parser._spot(raw,market,T),'majors',b,h,T)
        new=ballot(parser._spot(naive,market,T),'majors',b,h,T)
        self.assertEqual(change(old,new),{'DIRECTION','VWAP'})
    def test_exact_vs_executed_cutoff(self):
        raw=basic()[0]['data']['rows'][0]
        raw.update(lastPrice='100.15',bidPrice='99.99',askPrice='100.01')
        s=parser._spot(raw,['ETH','USDT',5.0],T)
        self.assertEqual(abs(F(raw['lastPrice'])-100)*100,15)
        self.assertGreater(abs(s.price-100)*100,15)
        self.assertFalse(spot._liquidity(s,2,spot._RULES['majors'],100)['vote']=='YES')
    def test_baseline(self):
        a=basic()
        x=deepcopy(a)
        v=eth(x)
        self.assertEqual(a,x)
        self.assertEqual((v['yes'],v['cohort'],v['inbook']),(10,'flag',2))
        self.assertEqual([state(v,m)for m in SCENARIOS],['down','down','neither'])
        self.assertEqual(v['mark']['stamp'],T+900)
    def test_ties_signed(self):
        for sign in (1,-1):
            x=sign*F(1,2000)
            self.assertEqual([F(fmt(x,3,m))for m in MODES],[0,sign*F(1,1000),0])
            self.assertEqual(F(fmt(3*x,3,'even')),sign*F(2,1000))
    def test_ambiguity(self):
        a=basic()
        a[0]['data']['rows'][0].update(openPrice='10000',lastPrice='10000.04',priceChange='0.04',
               priceChangePercent='0.000',highPrice='10100',lowPrice='9800',
               weightedAvgPrice='9999.00000000',quoteVolume='4999500000',bidPrice='10000.03',
               askPrice='10000.05',bidQty='0.30',askQty='0.30')
        for item in a[2][:-1]:item['data']['rows'][0][3]=9998
        r=eth(a)
        self.assertEqual((r['yes'],state(r,'full')),(9,'ambiguous'))
    def test_coupled(self):
        a=basic()
        a[0]['data']['rows'][0].update(quoteVolume='25000000',volume='250000',bidQty='80',askQty='80',
                          lowPrice='99.45',highPrice='100.46',openPrice='100',priceChange='0.01',priceChangePercent='0.010')
        for item in a[2][:-1]:item['data']['rows'][0][3]=100
        r=eth(a)
        self.assertEqual(r['yes'],12)
        self.assertEqual(state(r,'full'),'down')
        self.assertEqual(r['results']['full']['max_changed'],5)
        self.assertIn('TURNOVER',r['results']['full']['moved'])
    def test_bad_meta(self):
        alterations=[None,dict(tickSize='0',minPrice='0.01',maxPrice='20000'),dict(tickSize='0.03',minPrice='0',maxPrice='0')]
        for bad in alterations:
            a=basic()
            a[1]['data']['rows']['ETHUSDT']['grid']=bad
            v=eth(a)
            self.assertEqual(v['cohort'],'flag')
            self.assertEqual(state(v,'full'),'unsupported')
    def test_prefer_quote_even_when_unsupported(self):
        a=basic()
        r=a[0]['data']['rows'][0]
        a[0]['data']['rows'].append(dict(r,symbol='ETHUSDC'))
        a[1]['data']['rows']['ETHUSDC']=dict(market=['ETH','USDC',5],grid=None)
        v=eth(a)
        self.assertEqual((v['symbol'],v['cohort']),('ETHUSDC','unready'))
    def test_duplicate_ticker(self):
        a=basic()
        a[0]['data']['rows'].append(a[0]['data']['rows'][0])
        v=frame(*a)
        self.assertEqual(v['discarded']['duplicate'],2)
        self.assertEqual([r['base']for r in v['rows']],['BTC'])
    def test_timely_btc(self):
        a=basic()
        b=a[0]['data']['rows'][1]
        b['closeTime']=(T-120)*1000
        self.assertEqual(eth(a)['cohort'],'flag')
        b['closeTime']-=1
        self.assertEqual(eth(a)['cohort'],'unready')
        b['closeTime']=T*1000+1
        self.assertEqual(eth(a)['cohort'],'unready')
    def test_btc_own(self):
        a=basic()
        for d in a[2]:d['data']['rows'][0][0]='BTCUSDT'
        r=next(r for r in frame(*a)['rows']if r['base']=='BTC')
        self.assertEqual(r['yes'],10)
    def test_history(self):
        h=[(1,1,5),(2,1,5),(4,4,5),(5,5,7),(6,4,8)]
        self.assertEqual(lookback(h,5,5),((1,5),(4,5)))
        with self.assertRaises(ValueError):lookback(h+[(4,2,5)],5,5)
        with self.assertRaises(ValueError):lookback(h+[(4,4,6)],5,5)
        self.assertEqual(len(lookback([(i,i,7)for i in range(100)],101,101)),43)
    def test_gap(self):
        a=basic()
        a[2][3:6]=[]
        self.assertEqual(eth(a)['cohort'],'unready')
    def test_book(self):
        a=basic()
        r=a[0]['data']['rows'][0]
        r.update(askPrice='100.01')
        self.assertEqual(eth(a)['inbook'],1)
        r.update(askPrice='100.00',bidPrice='99.99')
        self.assertEqual(eth(a)['inbook'],0)
    def test_impossible_replacement(self):
        for k,x in [('lastQty','499999'),('lastQty','0'),('priceChange','0.03'),
                    ('priceChangePercent','0.080'),('weightedAvgPrice','100.123'),
                    ('highPrice','100.01'),('count',1)]:
            a=basic()
            a[0]['data']['rows'][0][k]=x
            self.assertEqual(state(eth(a),'full'),'unsupported')
    def test_first_future_bid(self):
        r=eth(basic())
        def get(recv,stamp,b=88,t='majors',name='ETHUSDT'):
            return (T+recv,T+stamp,name,t,b)
        early=get(905,899)
        wrong=get(916,915,t='networks')
        mismatch=get(917,916,name='ETHUSDC')
        end=get(1120,1080)
        self.assertEqual(outcome(r,[early,wrong,mismatch,end])['stamp'],T+1080)
        self.assertIsNone(outcome(r,[early,wrong,mismatch,get(1121,1080),get(1120,1081)]))
        self.assertEqual(outcome(r,[get(920,901,99),get(922,902,111)])['bid'],99)
    def test_empty_slot(self):
        v=aggregate([frame(dict(n=0,status='late'),None,None)])
        self.assertEqual(v['selected'],0)
        self.assertIsNone(v['cohorts']['flags']['full']['fraction'])
        with self.assertRaises(ValueError):aggregate([dict(slot=0,rows=[])]*2)
    def test_bounds(self):
        x=eth(basic())
        a=dict(x,base='A')
        q=deepcopy(x)
        q['results']['full']['state']='up'
        b=dict(q,base='B')
        c=dict(q,base='B',slot=1)
        d=dict(x,base='D',slot=1,reason='invalid')
        del d['results']
        e=dict(q,base='E')
        h=aggregate([dict(slot=0,rows=[a,b,e]),dict(slot=1,rows=[c,d])])
        w=h['cohorts']['flags']['full']
        self.assertEqual((w['resolved'],w['total'],w['changed']),(4,5,3))
        self.assertEqual((w['lower'],w['upper']),(.6,.8))
        self.assertAlmostEqual(w['equal_time'],5/6)
    def test_modal_disagreement(self):
        yes=(True,)*12
        no=(True,)*11+(False,)
        changed=measure(yes,[(yes,yes),(no,yes)])
        self.assertFalse(changed['passes_disagree'])
        self.assertTrue(changed['ballots_disagree'])
        self.assertEqual(changed['state'],'neither')
if __name__=='__main__':unittest.main()
