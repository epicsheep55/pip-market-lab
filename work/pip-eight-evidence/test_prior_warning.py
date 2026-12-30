import unittest
import prior_warning as p


def row(cycle,tag='a',**kwargs):
    return dict(dict(t=cycle*10.,cycle=cycle,tag=tag,eligible=True,approved=False,holder=False,
                     close=False,new=False),**kwargs)


class WarningTests(unittest.TestCase):
    def test_initial_warning_known(self):
        r,seen=p.measure([row(1),row(2),row(3,'b')],['a'],10.,50.)
        self.assertEqual((r['repeats'],r['blocked'],r['affected'],r['cycles'],seen),(2,1,2,3,['a']))

    def test_first_warning_is_never_retroactive(self):
        r,names=p.measure([row(1,holder=True),row(2,new=True),row(3,close=True)],[],10.,50.)
        self.assertEqual((r['repeats'],r['close'],r['conflicts'],names),(1,1,0,['a']))

    def test_watch_records_can_warn_but_never_become_wallet_votes(self):
        r,_=p.measure([row(1,eligible=False,new=True),row(2),row(2,'b'),row(3,eligible=False)],['b'],10.,50.)
        self.assertEqual((r['cycles'],r['affected'],r['reviews'],r['repeats'],r['blocked']),(1,1,2,2,2))

    def test_warmup_and_eligibility(self):
        r,_=p.measure([row(1,new=True),row(2,'b',approved=True),row(3)],[],20.,50.)
        self.assertEqual((r['reviews'],r['repeats'],r['approved'],r['conflicts']),(2,1,1,0))

    def test_no_unjustified_pass(self):
        enough=dict(cycles=100,affected=5,conflicts=0)
        self.assertIn('minimum in both',p.classify([enough,enough]))
        self.assertIn('not meet',p.classify([enough,dict(enough,affected=4)]))
        self.assertIn('Insufficient',p.classify([enough,dict(enough,cycles=0,affected=0)]))
        self.assertIn('Waiting',p.classify([enough]))
        for key in ('approved','holder'):
            r,_=p.measure([row(1,**{key:True})],['a'],10.,50.)
            self.assertIn('conflicting',p.classify([r]))

    def test_reject_duplicate_disordered_and_future_rows(self):
        for rows in ([row(1),row(1)],[row(2),row(1)],[row(2),row(3,t=15.)],[row(5)]):
            with self.assertRaises(ValueError):
                p.measure(rows,[],10.,50.)

    def test_no_wallet_session(self):
        r,_=p.measure([row(1,eligible=False)],['a'],10.,50.)
        self.assertEqual((r['reviews'],r['cycles'],r['affected']),(0,0,0))
