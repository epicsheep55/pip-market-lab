"""Fabricated balances only. No market history."""
import csv
import io
import unittest
from decimal import Decimal as D
from diagnostic import (COSTS, DATES, PAPER, POLICIES, START, Decision,
                        calculate, collect, identity_shifts, score_month)


def fixture():
    m, p = io.StringIO(), io.StringIO()
    month = csv.writer(m, lineterminator='\n')
    pick = csv.writer(p, lineterminator='\n')
    month.writerow('span mode cost policy month economic liquid change paid due'.split())
    pick.writerow(['cost','month','first','second',*PAPER])
    for cost in COSTS:
        for j, name in enumerate(POLICIES):
            for i,t in enumerate(DATES):
                v = START + (j+1)*(i+1)
                month.writerow(['Long','Keep',cost,name,t,v,v,j+1,0,0])
        for i,t in enumerate(DATES):
            if i < 6:
                pick.writerow([cost,t,'Equal','Equal',*['']*6])
            else:
                scores = [D(6*j)/(START+(i-6)*j) for j in range(1,7)]
                pick.writerow([cost,t,'Relative','Trend',*scores])
    return m.getvalue().encode(), p.getvalue().encode()


class Checks(unittest.TestCase):
    def test_concentrated_leader(self):
        out,table = calculate(*fixture())
        self.assertEqual(len(table.splitlines()),145)
        self.assertFalse(out['supported'])
        for c in COSTS:
            for name,n in (('All',72),('Early',42),('Late',30)):
                x = out[c][name]
                self.assertEqual(x['wins'],n)
                self.assertEqual(x['rotations']['tied'],n)
                self.assertEqual(x['rotations']['timing_bp'],0)
                self.assertEqual(x['slots_0_1_2'],[0,0,n])
                self.assertGreater(x['without_best_bp'],0)

    def test_failure(self):
        months, picks = fixture()
        for altered in (months.replace(b'40001,40001',b'NaN,NaN',1),
                        months.replace(b'40001,40001',b'0,0',1),
                        months.replace(b'2020-01',b'2020-02',1),
                        months + b'Long,Keep,Base,SPY,2026-06,1,1,1,0,0\n',
                        b'\n'.join(months.splitlines()[:-1])):
            with self.assertRaises(ValueError):
                collect(altered,picks)
        with self.assertRaises(ValueError):
            calculate(months, picks.replace(b'Relative,Trend',b'Trend,Relative',1))
        with self.assertRaises(ValueError):
            calculate(months, picks.replace(b'Equal,Equal',b'Equal,Cash',1))
        with self.assertRaises(ValueError):
            calculate(months, picks.replace(b'0.00015,',b'0.00016,',1))

    def test_chronology_ties_cash(self):
        # 0, 1 and 3 strictly positive runners. The next losing runner has a
        # much better return than the current leaders, but is never chosen.
        for k in (0,1,3):
            pos = {name:([START]*6 + [START+400 if j<k else START,
                         START-400 if j<k else START+400]) for j,name in enumerate(POLICIES)}
            signal = {p:'.01' if i<k else '0' for i,p in enumerate(PAPER)}
            signal.update(first='SPY' if k else 'Cash', second='QQQ' if k>1 else 'Cash')
            x = score_month(6,pos,signal)
            self.assertEqual(x.picked,PAPER[:min(2,k)])
            self.assertEqual(x.metrics['ranking'],0)
            if k:
                self.assertLess(x.metrics['eligibility'],0)
            else:
                self.assertEqual(x.metrics['chosen'],0)

    def test_rotations(self):
        rows = []
        for i,chosen in enumerate(((), ('SPY',), ('QQQ',), ('SPY','Mix'), ('QQQ','AI'), ('Mix','AI'))):
            r = {p:D('0.02') if p in chosen else D(0) for p in PAPER}
            rows.append(Decision(DATES[i],PAPER,chosen,r,{'chosen':D('.01')*len(chosen)}))
        info, timing = identity_shifts(rows)
        self.assertEqual(info['count'],6)
        self.assertEqual(info['better'],0)
        self.assertEqual(info['tied'],1)
        self.assertGreater(timing,0)
        info, timing = identity_shifts(rows[:1])
        self.assertEqual(info['count'],1)
        self.assertEqual(timing,0)


if __name__ == '__main__':
    unittest.main()
