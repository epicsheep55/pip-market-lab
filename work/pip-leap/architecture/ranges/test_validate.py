"""Layout and second-reader tests. These are constructed public message fixtures only."""
from copy import deepcopy
import unittest
from test_arrays import wrap,actual,blank,put,ADDR,PROGRAM
from arrays import *
import observe,wire,validate

def simulated():
    meta=wire.body(wire.DIR/'public-identities.json',wire.MARKETS)
    original=wire.body(wire.DIR/'capture-lock.json',wire.CAPTURE)
    historic=prior.normalized('3a')
    packet=wire.body(wire.DIR/'records'/'3a-market.raw')
    noted=prior.read('3a',prior.PIN)['jobs']['market']['end']
    sel,bank,_,q=prior.catalog()
    src,request=observe.select(sel,bank,q,[('3a',historic)])
    num,items=old.decode(prior.safe(prior.RANGE/'3a-market.raw'),q)
    books={}
    for name,ref in sorted(src.items()):
        addr=ref['pool']
        state=historic['pools'][name]
        s=ref['spacing']
        raw=old.account(items[addr],PROGRAM,1544)
        for part in ref['slots']:
            start=part['start']
            idx=start//(s*60)+512
            fake=None
            if (int.from_bytes(raw[904:1032],'little')>>idx)&1:
                data=actual(start,0)
                data[8:40]=bytes(old.Pubkey.from_string(addr))
                put(data,44+124,74,8)
                fake=wrap(data)
            items[part['address']]=fake
            packet['result']['value'].append(fake)
        if state['ok']:books[name]=book(addr,state,ref['slots'],items)
        else:books[name]=dict(label='unavailable',why='test')
    return meta,original,dict(sources=src,request=request),packet,historic|dict(books=books),noted

class Second(unittest.TestCase):
    def test_matches(self):
        self.assertEqual(validate.verify_bank(*simulated()),dict(pools=6,fields=66,arrays=18))
    def test_inconsistent(self):
        args=simulated()
        for variant in range(5):
            case=deepcopy(args)
            sel=case[2]['sources']['JUP-USDC']
            if variant==0:sel['slots'][0]['start']+=1
            elif variant==1:case[3]['result']['value'][30]=None
            elif variant==2:case[4]['books']['JUP-USDC']['levels'][0]['net']+=1
            elif variant==3:case[4]['pools']['JUP-USDC']['tick']+=1
            else:case[3]['result']['context']['slot']+=1
            with self.subTest(check=variant):
                with self.assertRaises(ValueError):validate.verify_bank(*case)
    def test_all_offsets(self):
        for k in range(1024):
            buf=(1<<k).to_bytes(128,'little')
            self.assertTrue(validate.offset_value(buf,k))
            self.assertFalse(validate.offset_value(buf,(k+1)%1024))
        for pos in (-1,1024):
            with self.assertRaises(ValueError):validate.offset_value(bytes(128),pos)
    def test_lock(self):
        self.assertTrue(len(observe.governing())>=13)
if __name__=='__main__':unittest.main()
