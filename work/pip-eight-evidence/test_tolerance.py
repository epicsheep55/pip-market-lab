import unittest,copy
from unittest.mock import Mock,patch,MagicMock
import tolerance as t
from indicative import USDC,SOL
def raw(bps=75):
    return dict(inAmount='700000',inputMint=USDC,outputMint=SOL,slippageBps=bps,outAmount='12000000',
         otherAmountThreshold=str(12000000*(10000-bps)//10000),priceImpact=-.09,transaction=None)
def trial(at=0,bps=75):
    def leg(q,s,p):return dict(raw=q,at=at+p,received=at+p+.25,bps=bps,amount=s,minimum=s*(10000-bps)//10000,impact=.01)
    a=leg(700000,12000000,0)
    return dict(bps=bps,buy=a,expected=leg(a['amount'],700000,8),floor=leg(a['minimum'],a['minimum']*700000//12000000,4))
class QuoteFields(unittest.TestCase):
    def test_exact(self):
        z=t.safe(raw(),USDC,SOL,700000,75)
        self.assertEqual(z['minimum'],11910000);self.assertEqual(z['impact'],.09)
        self.assertEqual(set(z),{'amount','minimum','bps','raw','impact'})
        v=t.analyze(trial(),75,0,15)
        self.assertEqual(v['expected']['net'],-.006129)
        self.assertGreater(v['worst']['needed'],v['expected']['needed'])
    def test_refusals(self):
        for field,value in [('priceImpact',None),('priceImpact',True),('priceImpact',-1.001),('priceImpact','inf'),
                            ('inputMint',SOL),('outputMint',USDC),('taker','invalid'),('transaction','invalid'),
                            ('errorCode',1),('inAmount','700001'),('otherAmountThreshold','11910003'),
                            ('slippageBps',15),('outAmount','10e10'),('otherAmountThreshold',True),('swapMode','ExactOut')]:
            z=raw();z[field]=value
            with self.assertRaises(ValueError):t.safe(z,USDC,SOL,700000,75)
    def test_return_inputs(self):
        z=trial();z['expected']['raw']=z['floor']['raw']
        with self.assertRaises(ValueError):t.analyze(z,75,0,16)
        z=trial();z['floor']['raw']+=1
        with self.assertRaises(ValueError):t.analyze(z,75,0,16)
        z=trial();z['floor']['at']=2.9
        with self.assertRaises(ValueError):t.analyze(z,75,0,16)
    def test_clocks(self):
        d=t.CLOCK[0];z=dict(at=d,i=0,trials=[trial(d+1),trial(d+30,15)])
        self.assertTrue(t.summary(z,0)['complete'])
        z['trials'][1]=trial(d+220,15)
        with self.assertRaises(ValueError):t.summary(z,0)
        z['trials']=z['trials'][:1]
        self.assertFalse(t.summary(z,0)['complete'])
    def test_no_calls_when_disarmed_window_not_available(self):
        client=Mock()
        with patch('tolerance.quiet',return_value=False):
            with self.assertRaises(ValueError):t.fetch(client,True,700000,75,t.CLOCK[2],8)
        client.stream.assert_not_called()
    def test_wrong_size(self):
        client=Mock()
        with self.assertRaises(ValueError):t.fetch(client,True,700001,75,t.CLOCK[3],8)
        client.stream.assert_not_called()
    def test_parameters(self):
        net=MagicMock();reply=net.stream.return_value.__enter__.return_value
        reply.iter_bytes.return_value=[t.json.dumps(raw()).encode()]
        reply.headers={'date':'Fri, 25 Dec 2026 16:15:01 GMT'}
        with patch('tolerance.time.time',return_value=t.CLOCK[0]+1),patch('tolerance.quiet',return_value=True):
            t.fetch(net,True,700000,75,t.CLOCK[0]+45,16)
        net.stream.assert_called_once_with('GET','https://api.jup.ag/swap/v2/order',
                       params={'inputMint':USDC,'outputMint':SOL,'amount':'700000','slippageBps':'75'})
if __name__=='__main__':unittest.main()

