from unittest import TestCase
import wallet_votes as w
def example(n,cycle=8):
    y=(sorted(w.p.REQUIRED)+sorted(set(w.p.AGENTS)-w.p.REQUIRED))[:n]
    return dict(t=w.COHORT+3,cycle=cycle,tag='unit',market=True,watch=False,good=True,approved=n>=10,
        y=y,guards=w.p.VETOES<=set(y),required=w.p.REQUIRED<=set(y),ten=n>=10,eligible=True,clean=True,lead=n>=10,reason='clear')
class TestWallet(TestCase):
    def test_actual(self):
        d=w.summarize([example(7),example(10,9),example(11,10)])
        self.assertEqual([d[k] for k in ('n','assets','approved','high','peaks')],[3,1,2,11,1])
        self.assertEqual(sum(v['yes']for v in d['votes']),28)
        self.assertEqual(sum(v['top_missing']for v in d['votes']),1)
        self.assertEqual(sum(v['veto']for v in d['votes']),2)
    def test_skip(self):
        d=w.summarize([dict(example(10),market=False),dict(example(9,10),good=False)])
        self.assertIsNone(d['high'])
        self.assertEqual((d['n'],d['other'],d['approved']),(0,2,0))
    def test_watch(self):
        with self.assertRaises(ValueError):w.summarize([dict(example(6),watch=True)])
    def test_bad(self):
        t=example(8)
        with self.assertRaises(ValueError):w.summarize([t,t])
        with self.assertRaises(ValueError):w.summarize([dict(t,approved=True)])

