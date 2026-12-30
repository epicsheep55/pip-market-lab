import unittest
from sample import *
class Public(unittest.TestCase):
    def setUp(self):
        self.rows=[]
        for i in range(168):
            t=(START-(168-i)*3600)*1000
            self.rows.append([t,'2','3','1','2','50',t+3599999,'100',42,'10','20','0'])
    def test_week(self):
        self.assertEqual(parse_bars(self.rows,START)[0],0.)
        self.assertRaises(ValueError,parse_bars,self.rows[:-1],START)
        self.assertRaises(ValueError,parse_bars,self.rows,START-3600)
    def test_invalid(self):
        for k,z in [(6,START*1000),(0,START*1000),(8,0),(8,True),(5,'0'),(10,'110'),(1,'0'),(5,'NaN'),(7,'95e0')]:
            rows=[v[:]for v in self.rows];rows[-1][k]=z
            self.assertRaises(ValueError,parse_bars,rows,START)
    def test_zero(self):
        self.assertEqual(sum(x is not None for v in select({},START).values()for x in v),0)
    def test_no_duplicate(self):
        for s in (b'{"t":3,"t":4}',b'{"t":NaN}'):self.assertRaises(ValueError,clean,s)
        self.assertRaises(ValueError,unique_rows,[{'symbol':'BTCUSDT'}]*2)
        self.assertRaises(ValueError,unique_rows,[{'symbol':'BTCUSDC'}])
    def test_gate(self):
        g=dict(symbol='SOLUSDC',baseAsset='SOL',quoteAsset='USDC',orderTypes=['LIMIT'],status='TRADING',
            isSpotTradingAllowed=True,filters=[dict(filterType='NOTIONAL',minNotional='5.00')])
        self.assertEqual(min_order(g),'5.00')
        for v in (dict(baseAsset='WSOL'),dict(status='BREAK'),dict(filters=[]),dict(filters=g['filters']*2)):
            self.assertRaises(ValueError,min_order,g|v)
    def test_quote(self):
        q=dict(closeTime=100000,bidPrice='2',askPrice='3',bidQty='1',askQty='1')
        self.assertEqual(parse_quote(q,102),[100000,'2','3','1','1'])
        for v in (dict(closeTime=0),dict(closeTime=104000),dict(bidPrice='4'),dict(bidQty='0')):
            self.assertRaises(ValueError,parse_quote,q|v,102)
    def test_timing(self):
        for i in (0,1):
            self.assertLess(OFFSETS['ab'[i]][1],OFFSETS[str(i)][0])
            self.assertEqual(OFFSETS[str(i+2)][1]-OFFSETS[str(i)][1],43200)
    def test_freeze(self):
        s=spec()
        self.assertEqual(s['parent'],STUDY)
        self.assertEqual(len(s['symbols']),14)
if __name__=='__main__':unittest.main()
