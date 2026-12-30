import unittest
from dataclasses import replace

import rank_weeks as r
from native import S,T,U,L,stamp


def sample(a,b=None):
    return dict(score=a,base=a if b is None else b,stress=-a)


class RankPairs(unittest.TestCase):
    def test_higher_estimate_compared_to_actual_even_when_both_negative(self):
        self.assertEqual(r.pairs([sample(-1),sample(-3),sample(-2)]),dict(n=3,base=1.,stress=0.))
        self.assertEqual(r.pairs([sample(1,2),sample(2,2)])['base'],.5)
        self.assertEqual(r.pairs([sample(1,2),sample(1,3)])['base'],.5)
        self.assertIsNone(r.pairs([sample(1)]))

    def test_no_cross_month_pairs_or_weighting_by_busy_month(self):
        data=[]
        for m,nums in ((1,[1,2,3]),(2,[2,1]),(3,[1])):
            for i,b in enumerate(nums):
                data.append(dict(sample(i,b),reason='observed',t=stamp(f'2025-{m:02d}-0{i+1}')))
        data.append(dict(reason='missing price',t=stamp('2025-03-25')))
        z=r.annual(data,2025)
        self.assertEqual((z['months'],z['pairs'],z['weeks'],z['base']),(2,4,6,.5))
        self.assertFalse(z['clears'] or z['interval'])

    def test_shared_block_draws_and_sparse_coverage(self):
        months=[dict(base=1.,stress=0.)]*6+[None]*6
        self.assertEqual(r.intervals(months),dict(base=[1.,1.],stress=[0.,0.]))
        months[0]=None
        self.assertIsNone(r.intervals(months))
        with self.assertRaises(ValueError):
            r.intervals(months[:6])

    def test_forecast_uses_lower_net_and_no_future_price(self):
        row=dict(price=60.,mc=.12,history=-.03)
        result=r.decision(row,r.w.FILL['cap'])
        self.assertLess(result['score'],0)
        self.assertEqual(result,r.decision(dict(row,mc=.3,actual=1000),r.w.FILL['cap']))
        self.assertLessEqual(result['cash']/U+.01*60.,8.)

    def test_full_reserve_can_disqualify_an_ordinary_size(self):
        row=dict(price=120.,mc=.1,history=.1)
        self.assertTrue(r.decision(row,r.w.FILL['cap']))
        self.assertIsNone(r.decision(row,r.w.FILL['full']))

    def test_missing_late_bar_cannot_be_selected_away(self):
        fr=r.w.FILL['cap']
        prior=r.decision(dict(price=60.,mc=.1,history=.1),fr)
        q={i:[60.,80.,42.,60.,120.] for i in range(S,S+T,S)}
        result=r.settle(q,0,prior,fr)
        self.assertTrue(result['stop'])
        self.assertEqual(result['fee'],50_000*(60+42)/L)
        self.assertLess(result['stress'],result['base'])
        del q[T]
        self.assertEqual(r.settle(q,0,prior,fr)['reason'],'missing price')

    def test_no_reuse_of_previous_ticket_after_delayed_open(self):
        fr=r.w.FILL['full']
        before=r.decision(dict(price=60.,mc=.1,history=.1),fr)
        q={i:[100.,101.,99.,100.,100.] for i in range(S,S+T,S)}
        self.assertEqual(r.settle(q,0,before,fr)['reason'],'unfunded at entry')
        fr=replace(fr,full=False)
        reprice=r.settle(q,0,before,fr)
        self.assertNotEqual(reprice['principal'],reprice['target'])
        self.assertEqual(reprice['end'],T+S)

    def test_reject_truncated_calendar(self):
        with self.assertRaises(ValueError):
            r.summarize([])
