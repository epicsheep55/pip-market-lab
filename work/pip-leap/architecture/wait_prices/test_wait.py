import unittest
from dataclasses import replace
from read_block import *
def sample(sec=3600,mark=100,c=2,**kw):
    x=Event(sec,sec,c,'A',('A','market','usdc','p','classic'),F(mark),True,False,'aligned',620000,142857,'possible')
    return replace(x,**({'size':500000}|kw))
class Cases(unittest.TestCase):
    def test_clocks(self):
        self.assertEqual(window(1),(1798398000,1798407600))
        self.assertEqual(window(6),(1798452000,1798461600))
        for n in (0,7,True,1.2):self.assertRaises(ValueError,window,n)
    def test_compare(self):
        self.assertEqual(gate(500000,481200,F('1'),F(1)),'possible')
        self.assertEqual(gate(500000,481199,F('1'),F(1)),'cost')
        self.assertEqual(gate(500000,499900,F('1.0001'),F(1)),'impact')
        self.assertEqual(gate(500000,481200,F('.7'),F('.9999')),'cost')
        self.assertEqual(gate(500000,481200,F('.7'),F('1.0001')),'cost')
        for rate in (F('.99'),F('1.01')):self.assertRaises(ValueError,gate,500000,495000,F('0.1'),rate)
    def test_original(self):
        a=sample();b=sample(3900,99,4,tokens=a.tokens+25);c=sample(4500,110,8)
        out=evidence(a,b,c)
        self.assertEqual(out['primary'],'kept')
        self.assertEqual(out['lot_change'],1)
        self.assertEqual(out['initial']['gross'],'10')
        self.assertGreater(out['delayed']['net'],out['initial']['net'])
        self.assertEqual(describe([out])['dual']['n'],1)
    def test_gaps(self):
        a=sample()
        for d,ok in ((299,False),(300,True),(599.999,True),(600,False)):
            self.assertEqual(follows(a,[sample(a.stamp+d,c=4)],300)is not None,ok)
            self.assertEqual(follows(a,[sample(a.stamp+d+600,c=4)],900)is not None,ok)
        for z in (sample(3900,c=2),sample(3900,c=3,market=('other',)),sample(3900,c=3,mint='B'),
                  sample(3910,c=3,observed=3899),sample(3910,c=3,observed=None)):
            self.assertIsNone(follows(a,[z],300))
    def test_entries(self):
        a=sample()
        seq=[sample(3599,c=1),a,sample(3740,c=3),sample(3799,c=4,group='weaker'),sample(5399,c=5),
             sample(5400,c=6),sample(8399,c=7,mint='F'),sample(8400,c=8,mint='G')]
        self.assertEqual(Counter(x['group']for x in starts(seq,0)),{'aligned':3,'weaker':1})
        self.assertRaises(ValueError,list,starts(list(reversed(seq)),0))
    def test_skip(self):
        a=sample()
        for key in (dict(valid=False),dict(size=750000),dict(group=None),dict(group='weaker'),dict(quote='impact')):
            first=sample(3900,c=4,**key)
            second=sample(3930,c=5)
            x=list(starts([a,first,second,sample(4500,c=8)],0))[0]
            self.assertEqual(x['primary'],'lost')
        x=evidence(a,None,sample(4500,c=10))
        self.assertEqual(x['waiting'],'absent')
        self.assertEqual(x['primary'],'lost')
        self.assertIsNone(x['initial'])
        self.assertIsNone(x['delayed'])
    def test_rerating(self):
        a=sample(quote='impact')
        self.assertEqual(evidence(a,sample(3999,c=6),None)['primary'],'recovered')
        self.assertEqual(evidence(a,sample(3999,c=6,size=750000),None)['primary'],'neither')
        self.assertEqual(evidence(a,sample(3999,c=6,group='weaker'),None)['primary'],'neither')
    def test_raw_numbers(self):
        x=change(sample(),sample())
        self.assertEqual(x['net'],724451*9680325452380952//10**16-724451-6129)
        self.assertEqual(x['gross'],'0')
        self.assertRaises(ValueError,change,sample(),sample(valid=False))
    def test_equal_opportunities(self):
        a=sample();b=sample(3900,95,4);c=sample(4500,110,7)
        rows=[evidence(a,b,c)for _ in range(5)]+[evidence(replace(a,quote='cost'),b,c)]
        parts=[dict(block=i+1,complete=True,examples=rows)for i in range(6)]
        self.assertTrue(study(parts)['passed'])
        self.assertFalse(study(parts[:5])['passed'])
        parts[-1]['complete']=False
        self.assertFalse(study(parts)['passed'])
        parts[-1]['complete']=True
        self.assertFalse(study([p|{'examples':rows[:5]}for p in parts])['passed'])
        self.assertRaises(ValueError,study,parts[1:])
        parts[-1]['examples']=[evidence(a,b,sample(4500,40,6))for _ in range(30)]
        self.assertFalse(study(parts)['tests']['late'])
    def test_omit(self):
        a=sample();b=sample(3900,111,4)
        y=paired([evidence(a,b,sample(4500,113,7)),evidence(a,b,sample(4500,139,7))])
        self.assertLess(F(y['delayed_without_best']),0)
        self.assertLess(F(y['advantage_without_best']),0)
        self.assertIsNone(paired([])['initial']['mean_pct'])
    def test_coverage(self):
        a=[sample(t,c=t+1,group=None) for t in range(120,9600,120)]
        self.assertTrue(summary(a,0,9600,{})['complete'])
        self.assertFalse(summary(a,0,9600,{'file_issues':1})['complete'])
        self.assertFalse(summary(a,0,9600,{'other':1})['complete'])
        self.assertFalse(summary(a[:3]+a[4:],0,9600,{})['complete'])
        self.assertFalse(summary(a[1:],0,9600,{})['complete'])
        self.assertFalse(summary(a[:-1],0,9600,{})['complete'])
        self.assertFalse(summary([],0,9600,{})['complete'])
    def test_unusable_openings(self):
        for a in (sample(valid=False),sample(size=None),sample(size=750000)):
            x=evidence(a,sample(3900,c=4),sample(4500,c=7))
            self.assertFalse(x['matched_price'])
            self.assertNotEqual(x['primary'],'recovered')
        y=evidence(sample(quote='unsupported'),sample(3900,c=4),sample(4500,c=7))
        self.assertEqual(y['primary'],'recovered')
        self.assertEqual(describe([y])['recovery_reasons'],{'unsupported':1})
    def test_primary_quality(self):
        a=sample()
        c=sample(4500,c=7)
        rows=[evidence(a,sample(3900,c=4,quote='impact'),c),evidence(a,None,c),
              evidence(a,sample(3900,c=4,size=820000),c),evidence(a,sample(3900,c=4,valid=False),c)]
        v=describe(rows)
        self.assertEqual(v['loss_reasons'],{'impact':1,'absent':1,'size changed':1,'invalid mark':1})
        self.assertEqual(v['matched_sizes'],{'500000':1})
        self.assertEqual(v['marked']['n'],2)
        self.assertEqual(v['dual']['n'],0)
    def test_strict_clock(self):
        seq=[sample(t,c=t+1,group=None)for t in range(120,9600,120)]
        self.assertTrue(summary(seq,0,9600,{'candidate_records':len(seq)})['complete'])
        for err in ('candidate_records','checksum','ballot','duplicate','identity','state'):
            self.assertFalse(summary(seq,0,9600,{err:1})['complete'])
    def test_tied_mark(self):
        a=sample()
        r=list(starts([a,sample(3900,c=4,valid=False),sample(3900,c=5),sample(4500,c=7)],0))
        self.assertEqual(r[0]['waiting'],'invalid mark')
        self.assertIsNone(r[0]['delayed'])
    def test_half_means(self):
        a=sample()
        b=sample(3900,90,4)
        good=[evidence(a,b,sample(4500,96,7))for _ in range(5)]
        bad=[evidence(a,b,sample(4500,80,7))for _ in range(5)]
        parts=[dict(block=i+1,complete=True,examples=good if i<3 else bad)for i in range(6)]
        d=study(parts)
        self.assertTrue(d['tests']['early'])
        self.assertFalse(d['tests']['late'])
        self.assertEqual(d['groups']['aligned'][0]['dual']['n'],30)
    def test_empty(self):
        d=study([dict(block=1,complete=True,examples=[])])
        self.assertFalse(d['passed'])
        self.assertEqual(d['groups']['aligned'][0]['dual']['n'],0)
if __name__=='__main__':unittest.main()
