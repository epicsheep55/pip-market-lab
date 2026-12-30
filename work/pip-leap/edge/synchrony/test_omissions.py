"""Synthetic vectors only. No archive, wallet, network or service IO."""
import unittest
from fractions import Fraction as F
from itertools import combinations

from omissions import (Day, Prices, Candidate, Unidentified, WINDOW, CAP, qualifying_days,
    audit, kernel, wallet_net, strata, masks, support, pack, fixed_diagnostics, exclusion)

NAMES=tuple('ABCDEF')


def event(i,skip,leader='A',level=3,buy=100,sell=100):
    return Candidate(i,leader,F(100+level,100),5 if skip else 4,buy,sell,False,6)


def one(now,quotes=None):
    return qualifying_days([Day(0,{s:(10000,x) for s,x in zip(NAMES,now)},quotes)],NAMES,1)


def typical():
    return Prices('A',100,(99,94,85,78,82,100),106)


class Inputs(unittest.TestCase):
    def test_signal_and_boundary(self):
        self.assertEqual(one([10199,10150,10100,10099,10000,9900]),())
        e=one([10200,10200,10150,10100,10099,9900],typical())[0]
        self.assertEqual((e.leader,e.band,e.breadth,e.omit),('A',0,4,False))
        e=one([10200,10200,10150,10100,10100,9900],typical())[0]
        self.assertTrue(e.omit)
        e=one([10400,10300,10100,10099,10000,9900],typical())[0]
        self.assertEqual((e.breadth,e.band),(3,1))

    def test_skipped_price_unavailable(self):
        up=[10200,10200,10150,10100,10100,9900]
        for q in (None,Prices('B',100,(100,)*6,100),Prices('A',100,(100,)*5,100),
                  Prices('A',100,(100,)*6,0),Prices('A',0,(100,)*6,100)):
            with self.subTest(q=q),self.assertRaises(Unidentified):
                one(up,q)

    def test_calendar(self):
        flat={s:(100,100) for s in NAMES}
        rows=[Day(i,flat) for i in range(WINDOW)]
        self.assertEqual(qualifying_days(rows,NAMES),())
        with self.assertRaises(Unidentified):qualifying_days(rows[:-1],NAMES)
        rows[25]=rows[26]
        with self.assertRaises(Unidentified):qualifying_days(rows,NAMES)
        with self.assertRaises(Unidentified):one([10200]*5)

    def test_first_breach_price_and_fees(self):
        e=one([10200,10200,10150,10100,10099,9900],typical())
        self.assertEqual((e[0].exit,e[0].hours,e[0].stopped),(85,3,True))
        self.assertEqual(wallet_net(kernel(e,20))+CAP,694217)
        self.assertEqual(wallet_net(kernel(e,50))+CAP,690064)
        q=Prices('A',100,(100,)*6,106)
        e=one([10200,10200,10150,10100,10099,9900],q)
        self.assertEqual((e[0].exit,e[0].hours,e[0].stopped),(106,6,False))
        self.assertEqual(wallet_net(kernel(e,20))+CAP,865730)
        self.assertEqual(wallet_net(kernel(e,50))+CAP,860551)

    def test_gap_through_stop(self):
        q=Prices('A',100,(70,60,75,90,94,96),110)
        e=one([10200,10200,10150,10100,10099,9900],q)
        self.assertEqual((e[0].exit,e[0].hours),(70,1))
        self.assertEqual(wallet_net(kernel(e,20))+CAP,571708)


class Matching(unittest.TestCase):
    def test_tail(self):
        e=[event(i,i in (27,532)) for i in (27,28,531,532,545)]
        cells=strata(e)
        self.assertEqual([c.key[0] for c in cells],[0,1,18,19])
        self.assertEqual(set(masks(cells)),{pack([0,3]),pack([0,4])})
        self.assertEqual(support(cells),2)

    def test_overlap(self):
        e=[]
        for block,(n,k) in enumerate(((1,1),(4,2),(5,0),(3,1))):
            e.extend(event(28*block+j,j<k) for j in range(n))
        a=audit(e)
        self.assertEqual((a['assignments'],a['eligible'],a['overlap_dates'],a['forced_skips']),(18,13,7,1))
        self.assertAlmostEqual(a['balanced_equivalent'],20/3)
        self.assertEqual(a['stats'][20]['ties'],18)
        self.assertEqual(a['stats'][20]['raw_tail'],1.0)

    def test_exact_finite_moments(self):
        e=[event(i,i<2) for i in range(4)]
        p=[-6,2,-2,10]
        cells=strata(e)
        q=fixed_diagnostics(e,cells,p,'primary')
        totals=[sum(v for i,v in enumerate(p) if not m>>i&1) for m in masks(cells)]
        self.assertEqual(sorted(totals),[-8,-4,0,4,8,12])
        self.assertEqual((q['observed'],q['expected'],q['lift']),(8,2,6))
        self.assertAlmostEqual(q['variance'],140/3)
        self.assertEqual(sum(t>=8 for t in totals),2)

    def test_identity_confounder(self):
        e=[event(j,j<3,'A' if j<3 else 'B',buy=820000,sell=790000 if j<3 else 840000) for j in range(6)]
        raw=audit(e)['stats'][0]
        self.assertEqual(raw['fixed_ticket']['lift'],75000)
        self.assertEqual(raw['raw_tail'],1/20)
        balanced=audit(e,'leader')
        self.assertEqual(balanced['assignments'],1)
        self.assertFalse(balanced['identifiable'])
        self.assertIsNone(balanced['stats'][0]['raw_tail'])
        self.assertEqual(balanced['stats'][0]['versus_reference'],0)

    def test_cluster_sensitivity(self):
        e=[event(i,i<4,buy=820000,sell=(750000 if i<4 else 850000)) for i in range(8)]
        a=audit(e)
        b=audit(e,'circular')
        self.assertEqual(a['stats'][0]['raw_tail'],1/70)
        self.assertEqual(b['stats'][0]['raw_tail'],1/8)
        self.assertIsNone(b['stats'][0]['fixed_ticket']['variance'])

    def test_periodic_orbit(self):
        e=[event(i,i%2==0) for i in range(6)]
        self.assertEqual(set(masks(strata(e,'circular'))),{0b010101,0b101010})

    def test_dynamic_repricing(self):
        e=[event(i,i==0,sell=p) for i,p in enumerate((85,110,100))]
        t=kernel(e,20)
        full=wallet_net(t)
        omit=wallet_net(t,1)
        self.assertEqual((full,omit,wallet_net(t,4)),(-51096,75125,-47822))
        self.assertEqual(omit-(full+125783),438)
        self.assertEqual(omit-wallet_net(t,4),122947)

    def test_fixed_vs_deletion(self):
        e=[event(i,i==0,buy=820000,sell=p) for i,p in enumerate((730000,860000,840000,870000))]
        a=audit(e)['stats'][0]['fixed_ticket']
        self.assertEqual(a['lift'],95000)
        self.assertEqual((a['saved_losses'],a['missed_gains']),(90000,0))
        b=exclusion(e,'day',0)
        self.assertFalse(b['identifiable'])
        self.assertEqual(b['stats'][0]['fixed_ticket']['lift'],0)

    def test_mc_and_common_cost_masks(self):
        e=[event(i,i%2==0,level=3 if i<14 else 4) for i in range(28)]
        cells=strata(e)
        self.assertGreater(support(cells),10000)
        test=list(masks(cells,100,18001))
        self.assertEqual(test,list(masks(cells,100,18001)))
        self.assertNotEqual(test,list(masks(cells,100,18002)))
        for mask in test:
            self.assertEqual([(mask & pack(c.indices)).bit_count() for c in cells],[7,7])
        seen=[]
        def spy(terms,m):
            seen.append(m)
            return wallet_net(terms,m)
        a=audit(e,draws=100,scorer=spy)
        self.assertEqual(a['compared'],100)
        self.assertEqual(seen[:300],[m for m in test for _ in range(3)])
        self.assertEqual(a['stats'][20]['plus_one_MC'],1.0)

    def test_exhaustive_vs_brute_force(self):
        e=[event(i,i in (0,3,5),level=3 if i<3 else 5) for i in range(7)]
        a=set(masks(strata(e)))
        b={pack(s) for s in combinations(range(7),3) if sum(i<3 for i in s)==1}
        self.assertEqual(a,b)
        self.assertEqual(len(a),18)

    def test_no_information(self):
        a=audit([])
        self.assertFalse(a['identifiable'])
        self.assertEqual(a['stats'][20]['synchrony_net'],0)
        self.assertIsNone(a['stats'][20]['raw_tail'])
        with self.assertRaises(Unidentified):audit([event(2,True),event(1,False)])


if __name__=='__main__':
    unittest.main()
