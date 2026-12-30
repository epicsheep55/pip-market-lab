import unittest,copy
from replicate import *
from base64 import b64encode,b64decode
def changed(record,start,qty,raw=None):
    out=copy.deepcopy(record)
    b=bytearray(b64decode(out['data'][0]))
    if raw is None:raw=bytes(z^1 for z in b[start:start+qty])
    b[start:start+qty]=raw
    out['data'][0]=b64encode(bytes(b)).decode()
    return out
class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.states=compare()
        early,late=strict(prior(BANK/'bank-note.json'))['jobs']
        cls.earlier=decode(prior(BANK/'first.json'),early['request'])[1]
        cls.later=decode(prior(BANK/'final.json'),late['request'])[1]
        cls.time=cls.states['clock']
        cls.checked=[d for d in cls.states['records'] if d['matched']]
    def test_provider(self):
        self.assertEqual(external_check(self.states),124)
    def test_counts(self):
        info=self.states
        self.assertEqual(info['count'],149)
        self.assertEqual(sum(info['reasons'].values()),130)
        self.assertEqual(len(self.checked),17)
        sample=[p for p in info['records'] if 'supplement'in p]
        self.assertEqual(len(sample),16)
        self.assertEqual(sum(r['matched']for r in sample),15)
        self.assertEqual(sum(not x['supplement']['distribution']for x in sample),16)
        self.assertEqual(sum(x['supplement']['lock']is True for x in sample),0)
        self.assertEqual(sum(x['listed_depth']for x in sample),6)
        self.assertEqual(sum(x['listed_depth']and x['matched']for x in sample),5)
    def test_selection(self):
        vals=strict(prior(BLOB/'JUP-USDC.json'))['data']['data'][:1]
        r=vals[0];p='JUP-USDC'
        later=dict(r,id=KEYS['RAY'])
        chosen=screen([(p,r),(p,later)])['selected']
        self.assertEqual(chosen[0]['public_id'],min(r['id'],later['id']))
        dup=screen([(p,r),(p,dict(r,tvl=5))]);self.assertFalse(dup['selected'])
        with self.assertRaisesRegex(ValueError,'asset'):
            pair(prior(BLOB/'JUP-USDC.json'),'RAY','USDC')
    def test_unverified(self):
        q=[d for d in self.states['records'] if not d['matched']]
        self.assertEqual({u['label']for u in q},{'RAY-USDC','WSOL-USDC'})
        self.assertTrue(all(u['reason']=='Association pending'for u in q))
    def test_changed_pool(self):
        for u in self.checked:
            p=u['public_id'];k=u['kind'];v=self.later[p]
            for x in [v|dict(owner=SPL),v|dict(executable=1),v|dict(executable=True),v|dict(lamports=0),v|dict(space=0),v|dict(data=['xxx','base64'])]:
                with self.subTest(pool=k,tag='headers'),self.assertRaises(ValueError):
                    bind(u,self.earlier,self.later|{p:x},self.time)
            offsets={'standard':[0,72,104,168,200,232,264,328,331,332],
                     'concentrated':[0,8,9,73,105,137,169,233,234,391],
                     'classic':[8,32,40,336,368,400,432,528]}[k]
            for off in offsets:
                with self.subTest(pool=k,byte=off),self.assertRaises(ValueError):
                    bind(u,self.earlier,self.later|{p:changed(v,off,1)},self.time)
    def test_pause(self):
        for u in self.checked:
            p=u['public_id'];v=self.later[p];k=u['kind']
            off,mask,open_at={'standard':(329,4,373),'concentrated':(389,16,1080),'classic':(0,2,224)}[k]
            future=(self.time+11).to_bytes(8,'little')
            temp=self.later|{p:changed(v,off,1,bytes([mask]))}
            with self.subTest(pool=k,tag='pause'):
                self.assertFalse(bind(u,self.earlier,temp,self.time)['swaps'])
                self.assertFalse(bind(u,self.earlier,self.later|{p:changed(v,open_at,8,future)},self.time)['open_time_met'])
    def test_bad_vault(self):
        for d in self.checked:
            s=structure(d,self.later[d['public_id']])
            for v,m in zip(s['vaults'],s['mints']):
                r=self.later[v]
                for off in (0,32,72,108,109,121,129):
                    with self.subTest(mint=NAMES[m],offset=off),self.assertRaises(ValueError):
                        bind(d,self.earlier,self.later|{v:changed(r,off,1)},self.time)
                if m!=NATIVE:
                    zero=self.later|{v:changed(r,64,8,bytes(8))}
                    self.assertFalse(bind(d,self.earlier,zero,self.time)['positive_balances'])
    def test_bad_mint(self):
        for m in KEYS.values():
            x=self.later[m]
            for off in [3,45,48]:
                with self.subTest(mint=NAMES[m]),self.assertRaises(ValueError):
                    mint_meta(m,changed(x,off,1))
    def test_slots(self):
        meta=strict(prior(BANK/'bank-note.json'))['jobs'][-1]
        blob=prior(BANK/'final.json')
        with self.assertRaises(ValueError):clock(self.later,meta['slot']+1)
        req=query(meta['request']['params'][0],meta['slot']+1)
        with self.assertRaises(ValueError):decode(blob,req)
        with self.assertRaises(ValueError):decode(blob,query([CLOCK]))
        with self.assertRaises(ValueError):query([CLOCK,CLOCK])
        with self.assertRaises(ValueError):strict('{"id":2,"id":7}')
    def test_signature(self):
        self.assertEqual(sha(prior(BANK/'bank-note.json')),SEAL)
        self.assertEqual(sha(prior(BLOB/'index.json')),INDEX)
        self.assertEqual(sha(prior(RISK/'index.json')),INDEX_RISK)
if __name__=='__main__':unittest.main()
