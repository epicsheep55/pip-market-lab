"""Offline synthetic counterexamples for the independent reconstruction."""
import unittest
from replay import (Bar, Q, DAY, date, Lot, PHASE, Exit, SYMS, rotate, resolve,
                    read_bars, sales, summary, cash_test, net_return, analyze)

A = date(2024,1,1)
P = Bar(Q(100),Q(95),Q(99))


def bar(o=100, l=89, c=102):
    return Bar(Q(o),Q(l),Q(c))


def position(reason='rank', start=A, days=1, symbol='ADA', net=0):
    return Lot(symbol,start,start+days*DAY,reason,net)


class Boundaries(unittest.TestCase):
    def test_full_cycle_permutations(self):
        self.assertEqual(rotate('XRP',1),'ADA')
        self.assertEqual(rotate('ADA',11),'XRP')
        self.assertEqual(sorted(SYMS),SYMS)
        for s in SYMS:
            self.assertEqual({rotate(s,k) for k in range(1,12)},set(SYMS)-{s})
        for k in range(1,12):
            self.assertEqual({rotate(s,k) for s in SYMS},set(SYMS))

    def test_ranks_exclude_final_low(self):
        for r in ('gap','rank'):
            self.assertEqual(resolve({A:P,A+DAY:bar(102,50)},position(r),'standard'),
                             Exit(A+DAY,'rank',3672))

    def test_end_and_stop_include_final_low(self):
        for r in ('end','stop'):
            self.assertEqual(resolve({A:P,A+DAY:bar(102,85)},position(r),'standard'),
                             Exit(A+DAY,'stop',-101306))

    def test_original_stop_survivor_gets_close(self):
        self.assertEqual(resolve({A:P,A+DAY:bar(90,'85.00001',102)},position('stop'),'stress'),
                         Exit(A+DAY,'end',-6309))

    def test_same_day_stop(self):
        self.assertEqual(resolve({A:bar(100,85)},position('stop',days=0),'stress'),
                         Exit(A,'stop',-110657))

    def test_equal_gap_has_priority(self):
        for reason in PHASE:
            self.assertEqual(resolve({A:P,A+DAY:bar(85,50)},position(reason),'standard'),
                             Exit(A+DAY,'gap',-101306))

    def test_worse_opening_paid(self):
        self.assertEqual(resolve({A:P,A+DAY:bar(80,75)},position('rank'),'stress'),
                         Exit(A+DAY,'gap',-141348))

    def test_full_first_day_no_wait(self):
        self.assertEqual(resolve({A:bar(100,80)},position('rank',days=10),'standard'),
                         Exit(A,'stop',-101306))

    def test_prior_open_no_wait(self):
        self.assertEqual(resolve({A:P,A+DAY:bar(80,79)},position('end',days=9),'standard'),
                         Exit(A+DAY,'gap',-132183))

    def test_no_missing_price_interpolation(self):
        with self.assertRaises(KeyError):
            resolve({A:P,A+2*DAY:P},position(days=2),'standard')

    def test_floor_once_and_both_sides(self):
        self.assertEqual(net_return(Q(1),'standard'),-8678)
        self.assertEqual(net_return(Q(1),'stress'),-18585)
        self.assertEqual(net_return(Q(143,136),'standard'),23106)
        self.assertEqual(net_return(Q(5,7),'stress'),-193961)
        # Flooring gross first would cost one microdollar at this exact ratio.
        ratio = next(Q(1000+i,1003) for i in range(20)
                     if net_return(Q(1000+i,1003),'standard') !=
                     ((620000*(1000+i)//1003) * 998**2 // 1000**2)-626200)
        self.assertEqual(net_return(ratio,'standard'),
                         620000*ratio.numerator*998**2//(ratio.denominator*1000**2)-626200)

    def test_missing_duplicate_malformed_bars(self):
        row=dict(date='2019-11-01',open='100',high='102',low='90',close='95',volume='3')
        for entries in ([row], [row,row], [dict(row,low='96')], [dict(row,volume='0')]):
            with self.assertRaises(ValueError):
                read_bars(entries)

    def test_calendar_pairs_keep_original_year(self):
        year_end=date(2024,12,31)
        orig=position('stop',start=year_end,days=1,net=-101306)
        alt=resolve({year_end:bar(100,80)},orig,'standard')
        r=summary('later','standard',orig.end.year,1,[(orig,alt)])
        self.assertEqual((r['year'],r['earlier_years'],r['early_dates'],r['nights']),(2025,1,1,0))

    def test_duplicate_and_concurrent_entries(self):
        lots=[position(symbol=s,net=10) for s in SYMS[:4]]
        self.assertEqual(cash_test(lots[:3],'standard'),
                         dict(peak_slots=3, minimum_idle=6121400, final_cash=8000030))
        for bad in (lots, [lots[0],lots[0]], [lots[0],position(start=A+DAY)]):
            with self.assertRaises(ValueError):
                cash_test(bad,'standard')

    def test_wrong_scope_rejected(self):
        row=dict(window='later',cost='stress',mode='Keep',excluded='',ticker='ETH',entry='2024-01-01',
                 exit='2024-01-08',reason='rank',net='-18585',stake='620000')
        self.assertEqual(len(sales([row,dict(row,excluded='XLM'),dict(row,mode='Replace')])['later','stress']),1)
        for update in [dict(stake='1'),dict(entry='2024-01-02'),dict(exit='2024-01-01'),dict(reason='end')]:
            with self.assertRaises(ValueError):
                sales([dict(row,**update)])

    def test_unmodified_original_required(self):
        panel={s:{A:P,A+DAY:P} for s in SYMS}
        with self.assertRaises(ValueError):
            analyze('later','standard',[position(net=-8677)],panel)
        rows,facts=analyze('later','standard',[position(net=-8678)],panel)
        self.assertEqual(len(rows),44)
        self.assertEqual(facts['lead_x11'],0)
        self.assertEqual(facts['shifts_beaten'],0)


if __name__=='__main__':
    unittest.main(verbosity=2)
