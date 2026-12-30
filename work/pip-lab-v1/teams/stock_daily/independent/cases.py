"""Fixed artificial prices exercise chronology and cash accounting only."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from reconstruct import *


def sample(stop='2025-11-28', names=('SPY',) + CHOICE, change=None):
    days = range_dates(date(2023, 1, 3), day(stop))
    cols = sorted(names)
    lines = [','.join(['Date'] + cols)]
    for index, d in enumerate(days):
        p = dict.fromkeys(cols, 200 + index)
        if change:
            change(d, p)
        lines.append(','.join([str(d)] + [str(p[k]) for k in cols]))
    return ('\n'.join(lines) + '\n').encode('ascii')


def steps():
    return [dict(period='M'+str(i), signal_date='S'+str(i), start='B'+str(i), end='E'+str(i),
                 px=F(10+i), close=F(11+i)) for i in range(6)]


def check_bad(s):
    return table(s, '2023-01-06')


class Synthetic(unittest.TestCase):
    def test_sessions(self):
        self.assertEqual({y: len(year_dates(y)) for y in (2001,2004,2012,2018,2021,2022,2023,2024,2025,2026)},
                         {2001:248,2004:252,2012:250,2018:251,2021:252,2022:251,2023:250,2024:252,2025:250,2026:251})
        self.assertIn(day('2021-12-31'), year_dates(2021))
        self.assertNotIn(day('2025-01-09'), year_dates(2025))
        self.assertIn(day('2023-11-24'), year_dates(2023))
        self.assertEqual(len(set(range_dates(day('1995-01-01'),day('2026-12-31')))),
                         sum(len(year_dates(y)) for y in range(1995,2027)))

    def test_reject(self):
        a = sample('2023-01-06', ('SPY','ABC')).splitlines(keepends=True)
        for wrong in ((b'Date,SPY,SPY\n',*a[1:]), (b'Date,SPY,ABC\n',*a[1:]),
                      (a[0], a[2], a[1], a[3], a[4]), (*a[:2],*a[3:]),
                      (*a[:2],*a[1:]), (*a[:2], b'2023-01-05,3,0\n', *a[4:]),
                      (*a, b'2023-01-07,3,4\n'), (*a, b'2023-01-09,3,NaN\n'),
                      (*a[:2], b'20230104,2,3\n',*a[3:]), (*a, b'2023-01-09,3,10,3\n')):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                check_bad(b''.join(wrong))
        for invalid in ['', '-1', '0', '0E-6', 'NaN','inf', '1_1','000', '0.0','1e900','1e-900', ' 8']:
            with self.assertRaises(ValueError):
                num(invalid)

    def test_prefix(self):
        cutoff = '2025-03-31'
        def bump(d,p):
            if d > day(cutoff):
                p['SPY'] = 1
                p['XLF'] *= 1_000_000
        direct = score(*table(sample(cutoff),cutoff))
        suffix = score(*table(sample(change=bump),cutoff))
        self.assertEqual(direct,suffix)
        self.assertEqual(direct['intervals'][-1]['end'],cutoff)
        self.assertEqual(direct['intervals'][-1]['signal_date'],'2025-02-27')
        self.assertEqual(direct['intervals'][-1]['start'],'2025-02-28')
        self.assertIn('standard/omit_best', direct['summary'])
        self.assertTrue(direct['summary']['standard/breadth']['first']['net'] > 0)
        self.assertEqual(direct['summary']['standard/breadth']['all']['sales'], 1)
        self.assertLess(direct['summary']['standard/breadth']['all']['net'],
                        direct['summary']['low/breadth']['all']['net'])
        self.assertGreater(direct['summary']['standard/breadth']['all']['net'],
                           direct['summary']['stress/breadth']['all']['net'])
        self.assertEqual(len(direct['summary']['standard/breadth']['rolling']),
                         len(direct['intervals'])-11)

    def test_partial(self):
        ds, cs = table(sample(), '2025-03-28')
        report = score(ds,cs)
        self.assertEqual(report['intervals'][-1]['end'],'2025-02-28')
        with self.assertRaises(ValueError):
            table(sample(), '2025-03-30')

    def test_short(self):
        days, cols = table(sample(), '2023-01-06')
        res = score(days,cols)
        self.assertEqual(res['intervals'], [])
        self.assertEqual(res['months'], [])
        for row in res['instruments']:
            for k in ('return_21_pct','return_63_pct','return_252_pct','drawdown_252_pct',
                      'sma_200','above_sma_200','excess_63_pp'):
                self.assertIsNone(row[k])

    def test_metrics(self):
        drift = [F(3)] * 253
        drift[0]=F(1000)
        drift[1]=F(6)
        drift[189]=F(5)
        drift[231]=F(2)
        drift[-1]=F(4)
        row,counts = snapshot({'AAA':drift, 'SPY':[F(8)]*253})
        stock = row[0]
        self.assertEqual(stock['drawdown_252_pct'], -F(100,3))
        self.assertEqual(stock['return_252_pct'], -F(498,5))
        self.assertEqual(stock['return_63_pct'], -20)
        self.assertEqual(stock['return_21_pct'], 100)
        self.assertEqual(stock['excess_63_pp'], -20)
        self.assertEqual(stock['sma_200'], F(602,200))
        self.assertEqual(counts,{'above_200':1,'positive_63':0,'eligible_63':1,'ahead_63':0,'eligible_200':1})

    def test_constant_tie(self):
        def steady(d,p):
            for k in p:
                p[k] = '3.5'
        report = score(*table(sample(change=steady), '2025-03-31'))
        self.assertEqual(report['counts']['above_200'],0)
        self.assertEqual(report['counts']['ahead_63'],0)
        self.assertEqual(report['counts']['positive_63'],0)
        self.assertEqual(report['summary']['standard/trend']['all']['net'],0)
        self.assertLess(report['summary']['standard/passive']['all']['net'],0)
        self.assertNotIn('standard/omit_best',report['summary'])

    def test_missing_sectors(self):
        ds, cs = table(sample(names=('SPY',)+CHOICE[:-1]), '2025-03-31')
        result = score(ds,cs)
        self.assertEqual(result['missing'],['XLY'])
        self.assertNotIn('standard/breadth',result['summary'])
        self.assertIn('low/trend',result['summary'])

    def test_timing(self):
        def mutate(d,p):
            if d == day('2025-02-28'):
                p['SPY'] = 1
            for k in CHOICE[5:]:
                p[k] = 1
        result = score(*table(sample(change=mutate),'2025-03-31'))
        self.assertEqual(result['intervals'][-1]['count'], 5)
        self.assertTrue(result['intervals'][-1]['trend'])
        self.assertTrue(next(k['active'] for k in result['months'] if k['period']=='2025-03'
                         and k['strategy']=='breadth' and k['cost']=='standard'))
        def below(d,p):
            mutate(d,p)
            p[CHOICE[4]] = 1
        result2 = score(*table(sample(change=below),'2025-03-31'))
        self.assertEqual(result2['intervals'][-1]['count'],4)
        self.assertEqual(result2['summary']['standard/breadth']['all']['net'],0)

    def test_cash(self):
        rows = run(steps(), [True,True,True,False,True,False], 'demo','standard')
        self.assertEqual([r['sold'] for r in rows],[False,False,True,False,True,False])
        self.assertEqual(rows[0]['units'],rows[1]['units'])
        self.assertEqual(rows[1]['fees'],0)
        self.assertEqual(rows[1]['realized'],0)
        self.assertEqual(rows[1]['cash'],0)
        self.assertEqual(rows[2]['units'],0)
        self.assertEqual(rows[2]['cash'],rows[2]['value'])
        self.assertEqual(rows[2]['realized'],rows[2]['value']-40000)
        self.assertEqual(rows[3]['fees'],0)
        self.assertGreater(rows[4]['fees'],rows[2]['fees'])
        self.assertEqual(rows[-1]['realized'],0)
        a = steps()
        a[-1]['close'] = F(1,10**15)
        with self.assertRaises(ValueError):
            run(a,[True]*6,'bad','stress')


if __name__ == '__main__':
    unittest.main()
