"""Isolated offline checks for the replacement monitoring snapshot."""
from market_snapshot import *
import unittest

def review(t=FIRST,cycle=CYCLE,pool="x",price=1,yes=()):
    return dict(t=t,stamp=t,pool=pool,token='one',symbol='A',cycle=cycle,price=price,yes=list(yes),
                approved=False,flags=False,route="safety_skip",quote="SOL",target=.62,
                costs=guess(TOKEN_PROGRAM,WSOL,.62,.0031))

class Sample(unittest.TestCase):
    def test_cannot_use_a_vote_as_a_fill(self):
        a=review(yes=AGENTS)
        self.assertIn('No scanner approvals',text_report([a]))
    def test_missing_verification(self):
        a=review(yes=AGENTS)
        a['yes'].remove('DEV_WATCHER')
        self.assertFalse(full(a))
        a['approved']=True
        with self.assertRaises(ValueError):verify(pack([a]))
    def test_both_vetoes(self):
        for name in VETOES:
            row=review(yes=set(AGENTS)-{name})
            self.assertFalse(clear(row))
            self.assertFalse(full(row))
    def test_triple_can_be_rejected(self):
        a=review(yes=NEW)
        self.assertTrue(triple(a))
        self.assertFalse(full(a))
    def test_missed_signals(self):
        self.assertEqual(len(group([review(FIRST+x) for x in (0,10,25,3599,3600,3602)])),2)
    def test_clock_ends(self):
        a=review()
        for diff in (900,1019,1020):
            hits=path([a,review(FIRST+diff,price=1.4),review(FIRST+1500)],[a],15)
            self.assertEqual(hits[0],1)
            self.assertEqual(hits[2],[True])
        for diff in (899,1021):
            self.assertEqual(path([a,review(FIRST+diff),review(FIRST+1100)],[a],15),(1,[],[]))
    def test_no_cross_pool(self):
        a=review()
        self.assertEqual(path([a,review(FIRST+940,pool='b'),review(FIRST+1600)],[a],15),(1,[],[]))
    def test_no_stale_observation(self):
        a=review()
        b=review(FIRST+1019)
        b['stamp']=FIRST+920
        self.assertEqual(path([a,b,review(FIRST+1600)],[a],15),(1,[],[]))
    def test_not_yet(self):
        a=review()
        self.assertEqual(path([a,review(FIRST+900)],[a],15),(0,[],[]))
    def test_not_best(self):
        a=review()
        x=path([a,review(FIRST+902,price=.96),review(FIRST+940,price=2),review(FIRST+1600)],[a],15)
        self.assertEqual(x[2],[False])
        self.assertAlmostEqual(x[1][0],-4)
    def test_changed_data(self):
        p=pack([review()])
        p['rows'][0]['target']=.82
        with self.assertRaises(ValueError):verify(p)
    def test_duplicate_review(self):
        with self.assertRaises(ValueError):verify(pack([review(),review()]))
    def test_unknown(self):
        self.assertIsNone(guess(TOKEN_PROGRAM,'',.62,.0031))
        self.assertIsNone(guess(TOKEN_PROGRAM,WSOL,.62,0))
        self.assertIsNone(guess(TOKEN_PROGRAM,WSOL,.62,float('nan')))
        self.assertIsNone(guess('bad',USDC,.62,.0031))
    def test_sizing(self):
        for p in (TOKEN_PROGRAM,TOKEN_2022):
            self.assertEqual(guess(p,WSOL,.42,.0031)[0],'tight')
            self.assertEqual(guess(p,WSOL,.62,.0031)[0],'tight')
            self.assertEqual(guess(p,WSOL,.82,.0031)[0],'room')
            self.assertEqual(guess(p,USDC,.62,.0031)[0],'room')
        self.assertAlmostEqual(guess(TOKEN_PROGRAM,WSOL,.42,.0031)[2],
           100*(2*754475+100000)*62/1e9/.42,places=4)
    def test_guard_output(self):
        self.assertEqual(safe_name('TOKEN_[]'),'Token')
        with self.assertRaises(ValueError):atomic(STATE/'do-not-write',b'')
    def test_no_history(self):
        with self.assertRaises(ValueError):text_report([])

if __name__=='__main__':unittest.main()
