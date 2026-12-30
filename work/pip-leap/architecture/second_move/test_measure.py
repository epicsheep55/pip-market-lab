import unittest,sys
from fractions import Fraction as Q
from measure import *
from one import allow,restore,emit,parse
def quote(mid,t,spread=2):
    return dict(at=t,bid=mid-spread/2,ask=mid+spread/2)
def sr(s,x,team='defi',denom='USDT',space=2):
    return dict(symbol=s+denom,base=s,team=team,quote=denom,minimum=5,
                 previous=quote(10000,100000),start=quote(x,100000+DAY,space))
def sample():
    top='BTC ETH BNB UNI ENA TAO BEAMX ZEC'.split()
    picks=[sr(t,10000)for t in top]
    large=picks+[sr('P'+str(i),10100 if i%2 else 10000)for i in range(318)]
    return dict(screen=dict(opening=100000+DAY,rows=large),pilot=dict(opening=100000+DAY,rows=picks))
class Arithmetic(unittest.TestCase):
    def test_edge(self):
        self.assertTrue(high(sr('BTC',10070)))
        self.assertFalse(high(sr('BTC',10069.999999)))
        self.assertEqual(movement(sr('BTC',10070)),Q(7,10))
    def test_cost(self):
        a=quote(99,1);b=quote(101,2)
        self.assertEqual(result(a,b),-Q(1,5))
        self.assertEqual(result(a,b,0),0)
        self.assertEqual(result(a,b,50),-Q(1,2))
        self.assertRaises(ValueError,result,a,b,100)
    def test_ordering(self):
        y=[sr('D',10000),sr('C',10000),sr('B',10400),sr('A',10200)]
        self.assertEqual(matching(y),{'AUSDT':'CUSDT','BUSDT':'DUSDT'})
        self.assertEqual(matching(y[::-1]),matching(y))
    def test_no_reuse(self):
        z=[sr('E',10100),sr('F',10300),sr('X',10000,'ai'),sr('Z',10000,'defi','USDC'),sr('A',9900)]
        self.assertEqual(matching(z),{'EUSDT':'AUSDT'})
    def test_spread(self):
        self.assertEqual(matching([sr('L',10500),sr('B',10000),sr('A',9500,space=4)]),{'LUSDT':'BUSDT'})
        self.assertRaises(ValueError,matching,[sr('A',10100),sr('A',9600)])
    def test_truth(self):
        self.assertFalse(valid(quote(10000,True)))
        self.assertFalse(valid(quote(10000,1,0)))
        self.assertFalse(valid(quote(float('inf'),1)))
        self.assertFalse(valid(quote(10000,1,-1)))
        self.assertFalse(valid(quote(-1,2)))
    def test_clock(self):
        self.assertTrue(valid_exit(quote(5,100),100,220))
        self.assertTrue(valid_exit(quote(5,280),100,280))
        self.assertFalse(valid_exit(quote(5,281),100,281))
        self.assertFalse(valid_exit(quote(5,99),100,102))
        self.assertFalse(valid_exit(quote(5,123),100,121))
        self.assertFalse(valid_exit(quote(5,100),100,221))
    def test_filter(self):
        self.assertFalse(allow(15,14,False,True))
        self.assertFalse(allow(15,155,False,False))
        self.assertFalse(allow(15,155,True,True))
        self.assertFalse(allow(15,194,False,True))
        self.assertTrue(allow(15,193,False,True))
    def test_ranking(self):
        z=stats([Q(-1),Q(2),Q(10),Q(-1)])
        self.assertEqual((z['mean'],z['median'],z['trim']),('5/2','1/2','0'))
        self.assertIsNone(stats([Q(1)])['trim'])
        self.assertIsNone(stats([])['mean'])
    def test_missing(self):
        b=sample()
        a=report(b,{'screen':{},'pilot':{}})
        self.assertEqual((a['paired'],a['priced'],a['holding']['hold']['n']),(0,0,0))
        self.assertIsNone(a['rates'][0]['delta']['mean'])
    def test_no_replacement(self):
        b=sample();links=matching(b['screen']['rows'])
        i,j=next(iter(links.items()))
        end={i:quote(11000,100000+2*DAY)}
        z=report(b,{'screen':end,'pilot':{}})
        self.assertEqual(z['paired'],0)
        end[j]=quote(9900,100000+2*DAY)
        z=report(b,{'screen':end,'pilot':{}})
        self.assertEqual(z['paired'],1)
        self.assertEqual(z['rates'][0]['delta']['positive'],1)
    def test_full(self):
        b=sample()
        z=report(b,{k:{a['symbol']:quote(10100,100000+2*DAY)for a in v['rows']}for k,v in b.items()})
        self.assertEqual((z['higher'],z['paired'],z['holding']['first']['n'],z['holding']['fresh']['n']),(159,159,8,8))
        p=z['pilot'][0]['values']
        self.assertEqual(Q(p['change']),Q(p['hold'])-Q(p['first']))
        self.assertNotEqual(Q(p['change']),Q(p['fresh']))
    def test_reject_extra(self):
        b=sample()
        self.assertRaises(ValueError,report,b,{'screen':{'OTHER':quote(50,100000+2*DAY)},'pilot':{}})
        b['screen']['rows'][10]['minimum']=.4
        self.assertRaises(ValueError,validate,b)
    def test_corruption(self):
        self.assertRaises(ValueError,parse,b'{"value":2,"value":5}')
        self.assertRaises(ValueError,parse,b'{"value":NaN}')
    def test_receipt(self):
        b=sample();t=100000+2*DAY
        p=dict(status='received',group='screen',plan='abc',ticks={'BTCUSDT':quote(10000,t+25)},request=t+30,receipt=t+31)
        self.assertEqual(restore(b,'screen','abc',emit(p)),p['ticks'])
        for change in ({'plan':'changed'},{'group':'pilot'},{'status':'late'},{'receipt':t+181},{'request':t-5},
                       {'retry':t+300},{'ticks':{'BTCUSDT':quote(5,t-1)}}):
            self.assertRaises(ValueError,restore,b,'screen','abc',emit(p|change))
        skip=dict(group='screen',plan='abc',status='no reading')
        self.assertEqual(restore(b,'screen','abc',emit(skip)),{})
if __name__=='__main__':unittest.main()
