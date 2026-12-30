"""Synthetic controls plus independent checks of each archived pair and its totals."""
import csv
from dataclasses import replace
import json
import math
import unittest

import fast_placebo as f
from fast_placebo import CH, D, H, S, T, HERE, ROOT


EVENT = f.State(4., 0., 0., .02, -.05, .001)
NO_TURN = replace(EVENT, hour=0.)
FLAT = replace(NO_TURN, six=0.)


def iso(value):
    return f.n.stamp(value)


class Matching(unittest.TestCase):
    def test_prior_only(self):
        t = 123*D
        class Guard(dict):
            def __getitem__(self, key):
                if key >= t:
                    raise AssertionError('future feature')
                return super().__getitem__(key)
        q = Guard({t-i*CH-S: (100.,)*4+(500.,) for i in range(121)})
        q[t-S] = (94.,)*4+(500.,)
        q[t-H-S] = (93.,)*4+(500.,)
        x = f.state(q,t,True)
        self.assertTrue(x.signal())
        self.assertEqual((x.day,x.week,x.rms), (0.,0.,0.))
        self.assertAlmostEqual(x.logprice,math.log(100))
        q[t-S] = (94.,)*4+(499.,)
        self.assertIsNone(f.state(q,t,True))
        q[t-S] = (94.,)*4+(500.,)
        del q[t-110*CH-S]
        with self.assertRaises(KeyError):
            f.state(q,t,True)

    def test_direction_tie_and_exact_clock(self):
        t=400*D
        states = {t:EVENT, t-3*D:NO_TURN, t-4*D:FLAT, t-5*D:EVENT,
                  t-6*D:NO_TURN, t-8*D:NO_TURN, t+4*D:NO_TURN,
                  t-4*D-CH:NO_TURN, t-366*D:NO_TURN}
        pairs, counts, _ = f.select(states,[t],0,'last_hour')
        self.assertEqual((len(pairs),pairs[0]['lag'],counts['eligible']),(1,6,2))
        pairs, counts, _ = f.select(states,[t],0,'market')
        self.assertEqual((len(pairs),pairs[0]['lag'],counts['eligible']),(1,4,3))

    def test_distance_and_caliper(self):
        t=30*D
        states={t:EVENT,t-4*D:replace(FLAT,day=.04),t-8*D:FLAT,
                t-7*D:replace(FLAT,week=.241)}
        pairs, counts, _ = f.select(states,[t],0,'market')
        self.assertEqual((pairs[0]['lag'], counts['caliper']), (8,1))
        # A control before the start of the window is disallowed.
        self.assertEqual(f.select(states,[t],t-3*D,'market')[2], [t])

    def test_overlap_and_no_reuse(self):
        # t2's choices would overlap the original signal and the first control.
        t=50*D
        states = {t:EVENT, t+10*D:EVENT, t-8*D:FLAT, t-9*D:FLAT, t+D:FLAT}
        pairs, counts, missing = f.select(states,[t,t+10*D],0,'market')
        self.assertEqual((len(pairs),missing,counts['overlap']),(1,[t+10*D],3))
        self.assertEqual(f.select(states,[t],0,'market')[0],pairs)


class Accounting(unittest.TestCase):
    def setUp(self):
        self.q = {i:(100.,100.,100.,100.,600.) for i in range(-S,10*D,S)}

    def test_delay_stop_first_and_fee(self):
        self.q[0]=(100.,200.,50.,100.,600.)
        self.q[S]=(100.,120.,87.,99.,600.)
        _, trades=f.account(self.q,[0],0,10*D,True)
        row=trades[0]
        self.assertEqual((row['buy'],row['sell'],row['exit'],row['reason']),(S,2*S,87.,'stop'))
        self.assertEqual(row['principal'],710_000)
        self.assertEqual(row['gas_after'],9_900_000)
        self.assertAlmostEqual(row['fee'],.00935)

    def test_overlap_missing_exit_and_no_replacement(self):
        report,trades=f.account(self.q,[0,CH,4*D],0,10*D,False)
        self.assertEqual(list(trades),[0,4*D])
        self.assertEqual(report['skipped'],{'overlap':1})
        del self.q[4*S]
        report,trades=f.account(self.q,[0,4*D],0,10*D,False)
        self.assertEqual((report['unpriced'],report['missing_bar'],len(trades)),(0,4*S,0))
        self.assertNotIn('net',report)

    def test_stress_changes_later_size(self):
        def run(stress):
            return f.account(self.q,[0,4*D],0,10*D,True,stress)[1]
        # Move close to a cent boundary so the first haircut reduces the second size.
        self.q[4*D+S]=(110.,110.,110.,110.,600.)
        a,b=run(False),run(True)
        self.assertEqual(b[0]['principal'],a[0]['principal'])
        self.assertLess(b[0]['returned'],a[0]['returned'])
        self.assertEqual((a[4*D]['principal'],b[4*D]['principal']),(720_000,710_000))


class Output(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        f.verify_inputs()
        cls.results=json.loads((HERE/'fast-results.json').read_bytes())
        with (HERE/'fast-pairs.csv').open(encoding='ascii',newline='') as src:
            cls.rows=list(csv.DictReader(src))

    def test_pair_audit(self):
        for period, report in self.results.items():
            for key, limit in [('market',90), ('last_hour',365)]:
                x=report[key]
                rows=[r for r in self.rows if r['period']==period and r['comparison']==key]
                self.assertEqual(len(rows),x['pairs'])
                self.assertEqual(x['pairs']+len(x['unmatched']),report['original']['n'])
                self.assertEqual(sum(x['candidates'].values()),(limit-3)*report['original']['n'])
                if not rows:
                    self.assertEqual(x['status'],'no pairs')
                    continue
                self.assertEqual(x['status'],'complete')
                signals=[iso(z) for z in x['unmatched']]+[iso(r['signal']) for r in rows]
                used=[]
                for row in rows:
                    s,c=iso(row['signal']),iso(row['control'])
                    self.assertEqual(s-c,int(row['days'])*D)
                    self.assertTrue(4<=int(row['days'])<=limit)
                    self.assertTrue(all(abs(c-other)>S+T for other in signals+used))
                    self.assertLessEqual(float(row['signal_six']),-.05)
                    self.assertGreater(float(row['signal_hour']),0)
                    six,hour=float(row['control_six']),float(row['control_hour'])
                    self.assertFalse(six<=-.05 and hour>0)
                    if key=='last_hour':
                        self.assertTrue(six<=-.05 and hour<=0)
                    used.append(c)
                    gap=[]
                    for feature,scale in zip(f.FEATURES[:5 if key=='last_hour' else 4],f.SCALE):
                        delta=float(row['signal_'+feature])-float(row['control_'+feature])
                        gap.append(delta/scale)
                    self.assertLessEqual(max(map(abs,gap)),2+1e-8)
                    self.assertAlmostEqual(float(row['distance']),sum(g*g for g in gap),places=6)
                for role in ('signal','control'):
                    end=iso(report['begin'])-1
                    for row in sorted(rows,key=lambda r:r[role]):
                        self.assertGreater(iso(row[role]),end)
                        end=iso(row[role+'_end'])
                        self.assertTrue(iso(row[role])+S < end <= iso(row[role])+S+T)
                    for case,field in [('base','net'),('stress','stress')]:
                        amount=sum(float(row[role+'_'+field]) for row in rows)
                        self.assertAlmostEqual(amount,x[case][role]['net'],places=8)
                diff=[float(r['difference']) for r in rows]
                self.assertAlmostEqual(sum(diff),x['base']['difference'],places=8)
                self.assertAlmostEqual(sum(diff)-max(diff),x['omit_best'],places=8)

    def test_original_ticket_attribution(self):
        # Descriptive accounting only. These totals use the original tickets.
        src=json.loads((ROOT/'weekly-early.json').read_bytes())
        trades=next(r for r in src['rows'] if r['name']=='Fast reversal')['cap']['closed']
        matched={iso(r['signal']) for r in self.rows if r['period']=='early' and r['comparison']=='market'}
        a=sum(r['net'] for r in trades if r['signal'] in matched)
        b=sum(r['net'] for r in trades if r['signal'] not in matched)
        self.assertEqual((len(matched),len(trades)-len(matched)),(35,19))
        self.assertAlmostEqual(a,-.1252786706,places=9)
        self.assertAlmostEqual(b,.7702904548,places=9)
        self.assertAlmostEqual(a+b,self.results['early']['original']['net'],places=9)


if __name__=='__main__':
    unittest.main()
