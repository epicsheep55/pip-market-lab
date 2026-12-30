"""Hash the review calculations only after synthetic checks pass. Does not open market CSVs."""
from challenge import compare, coverage, exposure
from datetime import datetime, UTC
from edges import Boundaries, go, sample, scores
from reconstruct import HERE, at, CAPITAL, RATES, ensure
import hashlib
import json
import sys
import unittest

class ChallengeCases(unittest.TestCase):
    def test_exposure_open_and_sale(self):
        s=sample()
        s['A'][0][265]=160.
        s['A'][0][275]=220.
        s['A'][0][295]=220.
        s['A'][0][361]=140.
        r,rows,_,_ = go(s)
        x=exposure(s,rows,r,'standard',168,402)[0]
        self.assertEqual((x['peak_open_time'],x['peak_open_value'],x['sale_value']),
                         (at(275),1364000,868000))
        self.assertEqual((x['priced_opens'],x['above_10_open'],x['above_10_sale']),(193,1,1))
        self.assertEqual(r['terminal_cash'],CAPITAL+r['net'])
        self.assertEqual(r['skipped_reviews'],0)

    def test_exposure_exact_threshold(self):
        s = sample()
        # Construct an exact 10% mark with 900,000 idle cash and a 100,000 raw mark.
        from challenge import marks
        s['A'][0][169]=100.
        s['A'][0][170]=20.
        r={'unpriced_at':None}
        row=dict(symbol='A',entry=at(169),exit=at(170),paid=7100000,received=0,cash=900000,
                 stake=500000,reason='stop')
        m=list(marks(s,[row],r,'standard'))
        self.assertEqual(m[-1][3]*9,m[-1][4])
        self.assertFalse(m[-1][3]*9>m[-1][4])

    def test_missing_position_exposure(self):
        s = sample()
        s['A'][0][265]=0.
        r,rows,_,_ = go(s)
        x=exposure(s,rows,r,'standard',168,402)[0]
        self.assertEqual((x['last_known'],x['priced_opens'],x['sale_value']),(at(264),96,None))
        self.assertIsNone(r['terminal_cash'])
        self.assertEqual((r['open_paid'],r['total_paid'],r['paid']),(623100,623100,0))
        self.assertEqual(r['skipped_reviews'],22)

    def test_full_coverage_thresholds(self):
        s = sample()
        f = scores()
        self.assertTrue(coverage(s,f,168,288)['adequate'])
        f[168] = {'A':1,'B':1,'C':1}
        self.assertTrue(coverage(s,f,168,288)['adequate'])
        f[174] = {'A':1,'B':1,'C':1}
        self.assertFalse(coverage(s,f,168,288)['adequate'])
        f = scores()
        s['D'][0][168:288] = [0.]*120
        self.assertTrue(coverage(s,f,168,288)['adequate'])
        s['C'][0][280] = 0.
        self.assertFalse(coverage(s,f,168,288)['adequate'])
        s=sample()
        for record in f.values(): del record['D']
        self.assertTrue(coverage(s,f,168,288)['adequate'])
        del f[168]['A']
        self.assertFalse(coverage(s,f,168,288)['adequate'])

    def test_qualification(self):
        paths,holds={},{}
        for k in RATES:
            for mode,omits in [('fixed',['']),('renew',['',*list('ABCDEFG')])]:
                for omit in omits:
                    p = dict(net=40,sales=100,extensions=1,extended_sales=1,raw=45,friction=5,
                             without_sale=1,without_asset=1,without_month=1,extension_delta=12)
                    if mode=='fixed':
                        p.update(sales=101,net=10,friction=10,raw=20)
                    paths[mode,k,omit]=p
            holds[k,'btc']={'net':0}
            holds[k,'first']={'net':39}
        def ok(w='full'):
            return compare(paths,holds,{'adequate':True},w)['passes']
        self.assertTrue(ok())
        paths['renew','standard','']['sales']=99
        self.assertFalse(ok())
        self.assertTrue(ok('early'))
        holds['lower','first']['net']=None
        self.assertFalse(ok('early'))
        holds['lower','first']['net']=2
        holds['standard','first']['net']=40
        self.assertFalse(ok('early'))
        holds['standard','first']['net']=1
        paths['renew','standard','A']['net']=0
        self.assertFalse(ok('early'))

def digest(p):
    with p.open('rb') as fp:
        return hashlib.file_digest(fp,'sha256').hexdigest()

def seal(create=False):
    ensure(sys.version_info[:2]==(3,12),'Python 3.12 required')
    suites = [unittest.defaultTestLoader.loadTestsFromTestCase(k) for k in (Boundaries,ChallengeCases)]
    suite = unittest.TestSuite(suites)
    labels = sorted(test._testMethodName for child in suite for test in child)
    outcome = unittest.TextTestRunner(verbosity=1).run(suite)
    ensure(outcome.wasSuccessful() and len(labels)==outcome.testsRun,'synthetic preflight failed')
    names = ('reconstruct.py','challenge.py','edges.py','preflight.py','Design.md')
    proof = dict(tests=labels,files={n:digest(HERE/n) for n in names},
                 plan=digest(HERE.parent/'Protocol.md'),prior=digest(HERE.parents[1]/'hold_extension'/'Protocol.md'))
    dest = HERE/'seal.json'
    if create and not dest.exists():
        with dest.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),details=proof),fp,sort_keys=True,indent=2)
            fp.write('\n')
    ensure(json.loads(dest.read_bytes())['details']==proof,'reconstruction seal mismatch')
    return digest(dest)

if __name__=='__main__':
    print(seal('--seal' in sys.argv))

