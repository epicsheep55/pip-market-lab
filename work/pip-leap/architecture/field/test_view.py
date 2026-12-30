"""Exercise uncertainty and reject inconsistent financial summaries."""
import unittest,copy
from samples import fixture
from verify import check,load,dump
from display import view
from publish import surface

class Confirm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full=fixture('complete')
        cls.sparse=fixture('mixed')
        cls.none=fixture('blank')
    def bad(self,key,edit):
        p=dict(self.full)
        item=load(p[key])
        edit(item)
        p[key]=dump(item)
        with self.assertRaises(ValueError):check(p)
    def test_blank(self):
        m=view(check(self.none))
        self.assertFalse(m['wait']['passed'])
        self.assertIsNone(m['four']['rates']['20']['m']['long'])
        self.assertEqual(m['timing']['groups']['majors']['criteria'],'incomplete')
        self.assertTrue(all(q['later']['mean']is None for q in m['quotes']['scenarios']))
    def test_partial(self):
        z=view(check(self.sparse))
        self.assertEqual(z['quotes']['later'],9)
        self.assertFalse(z['wait']['passed'])
        self.assertFalse(z['timing']['groups']['majors']['criteria']=='met')
        self.assertEqual(z['four']['rates']['20']['n'],3)
    def test_conflict(self):
        self.bad('Wait.json',lambda x:x['study']['tests'].update(matches=False))
    def test_unseen_wait(self):
        self.bad('Wait-2.json',lambda x:x.update(complete=False))
    def test_quote_journal(self):
        self.bad('Quotes.json',lambda x:x['summary'].update(requests=12))
    def test_open(self):
        self.bad('Quotes.json',lambda x:x['rows'][0]['open']['impacts'].__setitem__(0,'2'))
    def test_order(self):
        self.bad('Quotes.json',lambda x:x['rows'].reverse())
    def test_pair(self):
        self.bad('Quotes.json',lambda x:x['rows'][0].update(last_end=99))
    def test_minimum(self):
        self.bad('Quotes.json',lambda x:x['rows'][0].update(first=999999999))
    def test_stop(self):
        self.bad('Quotes.json',lambda x:x['rows'][0]['scenarios'][0].update(stop=False))
    def test_spendable(self):
        self.bad('Quotes.json',lambda x:x['rows'][0]['scenarios'][1].update(later_cents='7'))
    def test_deposit(self):
        self.bad('Quotes.json',lambda x:x['summary']['cases'][0].update(locked='10'))
    def test_doublecount(self):
        self.bad('Quotes.json',lambda x:x['summary']['cases'][0]['later'].update(n=25))
    def test_decision(self):
        self.bad('Quotes.json',lambda x:x['rows'][0]['public']['decision'].update(yes=0))
    def test_unreleased(self):
        self.bad('Quotes.json',lambda x:x.update(public=None))
    def test_later_strength(self):
        self.bad('Timing.json',lambda x:x['study']['rows']['majors'][0].update(chosen='SOL'))
    def test_relative(self):
        self.bad('Timing.json',lambda x:x['study']['rows']['majors'][0]['cases']['20'].update(gap='9'))
    def test_no_joint_imputation(self):
        self.bad('Timing.json',lambda x:x['study'].update(joint=[1]))
    def test_preserve(self):
        self.bad('Period-1.json',lambda x:x['records'][0].update(status='empty'))
    def test_no_peer_extension(self):
        self.bad('Period-4.json',lambda x:x['records'][0]['rows'][0]['peers'][1].update(mark=None))
    def test_no_selection(self):
        self.bad('Period-4.json',lambda x:x['records'][3]['rows'][0]['choice'].update(yes=8))
    def test_best_removal(self):
        self.bad('Period-4.json',lambda x:x['summary']['results'][0].update(less_best='50'))
    def test_partial_no_public(self):
        v=fixture('mixed',3,1,1)
        self.assertEqual(check(v,False)['hours']['through'],1)
        with self.assertRaises(ValueError):check(v)
    def test_no_external_code(self):
        doc=surface(check(self.full),'example')
        self.assertNotIn(b'<script src',doc)
        self.assertIn(b"connect-src 'none'",doc)
        for marker in [b'__CSS__',b'__CODE__',b'__JSON__']:
            self.assertNotIn(marker,doc)
if __name__=='__main__':unittest.main()
