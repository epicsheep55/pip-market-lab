"""No network or wallet dependencies. Run next to hedge.py."""
import csv
import json
import unittest
from decimal import Decimal as D
import hedge as h


def flat(p):
    return h.Bar(p,p,p,p,True)


def synthetic():
    lo = h.stamp('2026-01-01')
    p = 100*h.PX
    tape = {t:flat(p) for t in range(lo-30*h.DAY,lo+4*h.DAY,h.STEP)}
    for i in range(1,30):
        tape[lo-h.STEP-i*h.DAY] = flat(p+i*h.PX)
    return tape,lo,lo+4*h.DAY


class HedgeTests(unittest.TestCase):
    def test_rounding_and_reference_cutoff(self):
        p = 6129*h.PX//100
        sale,fail = h.open_sale(7387100,h.START,p,True,False)
        self.assertIsNone(fail)
        self.assertEqual(sale.q,7831620)
        self.assertEqual(sale.receipt,479519)
        self.assertEqual(h.buy(sale.q,p),480481)
        self.assertEqual(h.pnl(sale,p),-7091*h.MICRO)
        for stress in (True,False):
            ref = h.reference(True,stress)
            self.assertEqual(ref['flat_rounds'],2)
            self.assertEqual(ref['blocked'],'gas')
            bound = round(ref['break_even_price']*h.PX)
            s,_ = h.open_sale(7387100,h.START,p,True,stress)
            self.assertGreaterEqual(h.pnl(s,bound),0)
            self.assertLess(h.pnl(s,bound+1),0)

    def test_gas_boundary(self):
        p = 100*h.PX
        gas = 4_800_000 + h.WRAP + 2*h.NETWORK + h.FLOOR
        s,f = h.open_sale(7*h.USDC,gas,p,False,False)
        self.assertIsNone(f)
        self.assertEqual(s.gas-h.NETWORK-h.WRAP,h.FLOOR)
        self.assertEqual(h.open_sale(7*h.USDC,gas-1,p,False,False)[1],'gas')

    def test_caps_and_prepaid_backup(self):
        p = 100*h.PX
        self.assertEqual(h.gate(7*h.USDC,h.START,p,h.MIN*h.MICRO-1,False),'minimum')
        self.assertEqual(h.gate(7*h.USDC,h.START,p,720000*h.MICRO,False),'all_in_cap')
        self.assertEqual(h.gate(9*h.USDC,h.START,p,740000*h.MICRO,False),'all_in_cap')
        self.assertEqual(h.open_sale(7*h.USDC,h.START,p,True,False)[1],'full_reserve')
        self.assertEqual(h.open_sale(0,h.SOL,p,False,False)[1],'cash_backup')
        # $250 keeps the adverse buyback just under $0.82. $300 pushes it over.
        self.assertIsNone(h.open_sale(7*h.USDC,h.START,250*h.PX,False,False)[1])
        self.assertEqual(h.open_sale(7*h.USDC,h.START,300*h.PX,False,False)[1],'backup_all_in_cap')

    def test_delayed_entry_and_exact_restoration(self):
        q,lo,hi = synthetic()
        q[lo] = flat(130*h.PX)
        self.assertTrue(h.signal({k:v for k,v in q.items() if k<lo},lo))
        row,trades = h.replay(q,lo,hi,False,False)
        self.assertEqual(row['n'],1)
        trade = trades[0]
        self.assertEqual(trade['sold_price'],100)
        self.assertEqual(trade['sale'],h.iso(lo+h.STEP))
        self.assertEqual(trade['buy'],h.iso(lo+h.STEP+h.HOLD))
        self.assertEqual(trade['sold_lamports'],trade['restored_lamports'])
        self.assertEqual(row['gas'],h.START-100000)
        self.assertAlmostEqual(row['ending']-row['idle'],row['vs_idle'])
        self.assertAlmostEqual(row['net'],row['vs_idle'])
        q[lo] = q[lo]._replace(liquid=False)
        self.assertEqual(h.replay(q,lo,hi,False,False)[0]['skip'],{'delay_liquidity':1})

    def test_ambiguous_stop_and_high(self):
        q,lo,hi = synthetic()
        q[lo+h.STEP] = h.Bar(100*h.PX,116*h.PX,90*h.PX,96*h.PX,True)
        row,trades = h.replay(q,lo,hi,False,False)
        self.assertEqual(row['overshoots'],1)
        self.assertEqual(trades[0]['reason'],'stop')
        self.assertEqual(trades[0]['bought_price'],116)
        q[lo+h.STEP] = q[lo+h.STEP]._replace(high=100*h.PX)
        self.assertEqual(h.replay(q,lo,hi,False,False)[1][0]['bought_price'],96)

    def test_gaps_and_failed_exits_invalidate(self):
        q,lo,hi = synthetic()
        del q[lo+2*h.STEP]
        row,_ = h.replay(q,lo,hi,False,False)
        self.assertEqual(row['pending']['reason'],'missing_exit')
        self.assertIsNone(row['net'])
        q[lo+2*h.STEP] = flat(200*h.PX)
        row,_ = h.replay(q,lo,hi,False,False)
        self.assertEqual(row['pending']['reason'],'all_in_cap')
        self.assertIsNone(row['net'])
        del q[lo-h.STEP]
        self.assertEqual(h.replay(q,lo,hi,False,False)[0]['status'],'missing')

    def test_real_run_reconciles(self):
        doc = json.loads((h.HERE/'results.json').read_text())
        self.assertEqual(doc['source'],h.digest(h.HERE/'hedge.py'))
        self.assertEqual(doc['plan'],h.digest(h.HERE/'Plan.md'))
        self.assertEqual(doc['coverage']['missing'],0)
        for results in doc['data'].values():
            for row in results.values():
                self.assertEqual(row['status'],'complete')
                self.assertEqual(row['n']+sum(row['skip'].values()),row['signals'])
                self.assertEqual(sum(row['exits'].values()),row['n'])
                self.assertEqual(row['gas'],h.START-2*h.NETWORK*row['n'])
                self.assertAlmostEqual(row['net'],row['before_network']-row['fees'])
                self.assertAlmostEqual(row['vs_idle'],row['ending']-row['idle'])
        with (h.HERE/'continuous.csv').open() as f:
            ledger = list(csv.DictReader(f))
        for case in ('full','temporary'):
            rows = [x for x in ledger if x['case']==case]
            prior = ''
            net = D(0)
            for r in rows:
                self.assertTrue(prior < r['signal'] < r['sale'] < r['buy'])
                prior = r['buy']
                self.assertEqual(r['sold_lamports'],r['restored_lamports'])
                sell = D(r['sold_lamports'])/10**9 * D(r['sold_price']) * D('0.999')
                buy = D(r['sold_lamports'])/10**9 * D(r['bought_price']) / D('0.999')
                self.assertEqual(int(sell*10**6),int(r['receipt_micro']))
                self.assertEqual((buy*10**6).to_integral_value(rounding='ROUND_CEILING'),int(r['paid_micro']))
                fees = D('0.00005')*(D(r['sold_price'])+D(r['bought_price']))
                net += (D(r['receipt_micro'])-D(r['paid_micro']))/10**6 - fees
            self.assertEqual(float(net),doc['data'][case]['continuous']['net'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
