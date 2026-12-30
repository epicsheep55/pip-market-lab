"""Synthetic-only PIP-48 checks. No input file arguments or market prices."""
from array import array
from io import StringIO
from math import floor
import unittest
from seal import HERE, check, digest, locked, record
from transfer import (HEADER, ROSTERS, START, TOTAL, History, account, coverage, evaluate, passive,
                      prior, run, FILES)


STANDARD = prior.COSTS['standard']
NAMES = ROSTERS['next']


def make(n=480, change=None, exclude=(), rising=True):
    def lines():
        yield ','.join(HEADER)+'\n'
        for j, name in enumerate(NAMES):
            for i in range(n):
                if (j,i) in exclude:
                    continue
                price = 100+i*.01 if rising else 100
                o,h,l,c = (change or {}).get((j,i), (price,)*4)
                yield f'{name},{START+i*3600},{o},{h},{l},{c}\n'
    return History('next', lines(), n)


def path(x, end=402, rule='renew', omit=None, case=STANDARD):
    return account(x, 168, end, rule, case, omit)


def sample(omitted=False):
    paths = {}
    holds = {}
    for scenario in prior.COSTS:
        for r, o in [('fixed',''),('renew','')]+[('renew',s) for s in NAMES]:
            paths[r,scenario,o] = dict(sales=120 if r=='fixed' else 100,
                net=3 if r=='fixed' else 10, friction=3 if r=='fixed' else 1, raw=6 if r=='fixed' else 11,
                extensions=1, extended_sales=1, extension_delta=2, without_sale=5,
                without_asset=2, without_month=1)
        for label in ('btc','first'):
            holds[scenario,label] = dict(net=5, symbol='BTCUSDT')
    if omitted:
        paths['renew','standard',NAMES[-1]]['net'] = None
    return paths,holds


class Checks(unittest.TestCase):
    def test_bad_schema(self):
        with self.assertRaises(ValueError):
            History('next',StringIO('symbol,time,close\n'))

    def test_unexpected_ticker_and_range(self):
        for symbol, t in [('POLUSDT',0),(NAMES[0],-3600),(NAMES[0],1),(NAMES[0],3600)]:
            with self.assertRaises(ValueError):
                History('next',[','.join(HEADER),f'{symbol},{START+t},1,1,1,1'],1)

    def test_bad_candle(self):
        for candle in ['0,1,1,1','1,1,1,2','1,1,2,1','1,inf,1,1','1,1,0,1','1,1,1,nan']:
            with self.assertRaises(ValueError):
                History('next',[','.join(HEADER),f'{NAMES[0]},{START},{candle}'],1)

    def test_duplicate_or_out_of_order(self):
        row = lambda j,t: f'{NAMES[j]},{START+t*3600},1,1,1,1'
        for j,t in [(1,1),(0,1),(1,0)]:
            with self.assertRaises(ValueError):
                History('next',[','.join(HEADER),row(1,1),row(j,t)],2)

    def test_full_history_and_ties(self):
        x = make(exclude={(0,0)})
        self.assertEqual(x.reviews[168], (set(range(1,7)),tuple(range(1,7))))
        self.assertEqual(x.reviews[174], (set(range(7)),tuple(range(7))))
        self.assertEqual(path(x)[1][0]['symbol'], NAMES[1])

    def test_two_endpoints_and_72h(self):
        x = make(change={(0,95):(200,)*4,(1,0):(200,)*4,(2,94):(400,)*4,(3,96):(500,)*4})
        self.assertEqual(x.reviews[168][1], (2,3,4,5,6))

    def test_score_weight(self):
        x = make(change={(0,0):(80,)*4,(1,95):(60,)*4})
        self.assertEqual(x.reviews[168][1][:2], (1,0))

    def test_no_lookahead(self):
        x = make()
        y = make(change={(2,168):(900,)*4,(2,169):(600,)*4,(3,264):(200,)*4})
        self.assertEqual(x.reviews[168],y.reviews[168])
        self.assertEqual(x.reviews[264],y.reviews[264])
        self.assertEqual(path(x)[1][0],path(y)[1][0])
        self.assertEqual(path(y)[2][0]['latest_bar'],y.mark(263))

    def test_no_quorum_or_no_leader(self):
        x = make(rising=False)
        r = path(x)[0]
        self.assertEqual((r['signals'],r['no_pick']),(0,r['reviews']))
        y = make(exclude={(k,167) for k in range(4)})
        self.assertEqual(next(y.signals(168,174))['leader'],'')
        self.assertGreater(path(y)[0]['no_quorum'],0)

    def test_omitted_name_and_quorum(self):
        x = make()
        self.assertEqual(path(x,omit=0)[1][0]['symbol'],NAMES[1])
        x.reviews[264] = ({0,1,2,3}, (0,1))
        self.assertEqual(path(x,omit=3)[2][0]['reason'],'quorum')

    def test_timer_and_no_renewal_charge(self):
        x = make()
        r, rows, votes, _, _ = path(x)
        self.assertEqual((r['sales'],r['extensions'],r['extended_sales'],r['paid']),(1,1,1,623100))
        self.assertEqual((rows[0]['duration'],rows[0]['exit']),(192,x.mark(361)))
        self.assertEqual((votes[0]['decision'],votes[0]['due']),(x.mark(264),x.mark(265)))
        self.assertEqual(votes[-1]['reason'],'boundary')
        self.assertEqual(rows[0]['original_net'],path(x,rule='fixed')[1][0]['net'])
        self.assertEqual(r['terminal_cash'],prior.START+r['net'])

    def test_window_boundary(self):
        x = make()
        self.assertEqual(path(x,end=264)[0]['sales'],0)
        self.assertEqual(path(x,end=360)[0]['extensions'],0)
        self.assertEqual(path(x,end=366)[0]['extensions'],1)
        self.assertEqual(path(x,end=474)[0]['extensions'],2)

    def test_leader_change(self):
        x = make(change={(1,263):(130,)*4})
        _,sold,votes,_,_ = path(x)
        self.assertEqual(votes[0]['reason'],'changed')
        self.assertEqual((sold[0]['exit'],sold[1]['entry']),(x.mark(265),x.mark(271)))

    def test_stop_on_entry_and_same_hour_no_reentry(self):
        x = make(change={(0,169):(100,110,85,101),(0,270):(100,110,75,102)})
        r, rows, _, _, _ = path(x)
        self.assertEqual(rows[0]['duration'],0)
        self.assertEqual(rows[1]['exit'],x.mark(270))
        self.assertEqual(rows[2]['decision'],x.mark(276))
        self.assertEqual(r['stops'],2)

    def test_stop_during_vote(self):
        x = make(change={(0,264):(100,101,82,100)})
        r, rows, votes, _, _ = path(x)
        self.assertEqual((votes[0]['approved'],votes[0]['effective']),(1,0))
        self.assertEqual((rows[0]['ratio'],votes[0]['disposition']),(.85,'stop_before_due'))

    def test_expiry_stop_priority(self):
        x = make(change={(0,265):(105,105,80,103)})
        r, rows, votes, _, _ = path(x)
        self.assertEqual((rows[0]['reason'],votes[0]['disposition']),('stop','stop_at_due'))
        self.assertEqual(path(x,rule='fixed')[1][0]['reason'],'time')
        self.assertEqual(rows[0]['ratio'],.85)

    def test_original_stop_gap(self):
        x = make(change={(0,265):(220,)*4,(0,280):(103,104,87,102),(0,281):(72,80,71,74)})
        r, sold, _, _, exposure = path(x)
        self.assertEqual((sold[0]['exit'],r['worse_gaps']),(x.mark(281),1))
        self.assertEqual(sold[0]['ratio'],round(72/101.69,12))
        self.assertTrue(exposure[0]['above_10_open'])
        self.assertFalse(exposure[0]['above_10_sale'])

    def test_exposure_at_sale(self):
        x = make(change={(0,361):(210,)*4})
        r, sold, _, _, e = path(x)
        self.assertEqual((r['sales_above_10'],r['positions_above_10']),(1,1))
        self.assertEqual(e[0]['sale_value'],floor(620000*(210/101.69)))
        self.assertEqual(e[0]['idle_cash'],7376900)
        self.assertEqual(e[0]['sale_share'],r['max_open_share'])
        self.assertEqual(e[0]['priced_opens'],sold[0]['duration']+1)

    def test_missing_fill(self):
        x = make(exclude={(0,169)})
        r, rows, _, _, _ = path(x)
        self.assertEqual((r['missed_entry'],rows[0]['entry']),(1,x.mark(175)))
        self.assertEqual(rows[0]['symbol'],NAMES[1])

    def test_missing_held_time_or_exit(self):
        for t in [170,264,265,266,361]:
            x = make(exclude={(0,t)})
            r, rows, _, _, e = path(x)
            self.assertEqual((r['net'],r['terminal_cash'],r['unpriced_at']),(None,None,x.mark(t)))
            self.assertEqual((r['cash'],r['total_paid'],r['paid'],len(rows)),(7376900,623100,0,0))
            self.assertEqual(r['open_extensions'],int(t>=266))
            self.assertEqual((e[0]['last_known'],e[0]['sale_share']),(x.mark(t-1),None))

    def test_passive_strict(self):
        for t in [169,170,401]:
            x = make(exclude={(0,t)})
            hold = passive(x,169,401,0,STANDARD)
            self.assertEqual((hold['net'],hold['terminal_cash'],hold['received']),(None,None,None))
            self.assertEqual(hold['paid'],0 if t==169 else 623100)
            self.assertEqual(hold['first_gap'],x.mark(t))
            self.assertNotIn('endpoint_net',hold)
        self.assertEqual(passive(x,None,401,None,STANDARD)['unresolved'],'no_purchase')

    def test_no_gap_passive_costs(self):
        x = make(rising=False)
        expected = {'standard':-8678,'lower':-1860,'stress':-18585,'sale15':-9604}
        for name,c in prior.COSTS.items():
            p = passive(x,169,401,1,c)
            self.assertEqual(p['net'],expected[name],name)
            self.assertEqual(p['received']-p['paid'],p['net'])

    def test_cash_size_limits(self):
        self.assertEqual(prior.ticket(4261999,3100),0)
        self.assertEqual(prior.ticket(4262000,3100),420000)
        self.assertEqual(prior.ticket(6261999,3100),610000)
        self.assertEqual(prior.ticket(8000000,3100),620000)

    def test_coverage(self):
        x = make()
        self.assertTrue(coverage(x,'early',168,402)[-1]['adequate'])
        bad = make(exclude={(j,i) for j in (0,1) for i in range(402)})
        last = coverage(bad,'early',168,402)[-1]
        self.assertEqual(last['quorum'],last['reviews'])
        self.assertFalse(last['adequate'])

    def test_unknown_exclusion_not_pass(self):
        r = evaluate('next','full',*sample(True),True)
        self.assertEqual((r['unpriced_exclusions'],r['worst_exclusion'],r['passes']),(1,None,False))
        self.assertIn('exclusions_positive',r['undefined'])

    def test_gate_count_and_costs(self):
        p,h = sample()
        self.assertTrue(evaluate('next','full',p,h,True)['passes'])
        p['renew','standard','']['sales'] = 99
        self.assertFalse(evaluate('next','full',p,h,True)['passes'])
        early = evaluate('next','early',p,h,True)
        self.assertTrue(early['passes'])
        self.assertFalse(early['passes_with_100'])
        p['renew','stress','']['net'] = 0
        self.assertFalse(evaluate('next','early',p,h,True)['passes'])

    def test_gates_and_comparator(self):
        p,h = sample()
        self.assertFalse(evaluate('next','full',p,h,False)['passes'])
        h['standard','btc']['net'] = 10
        self.assertFalse(evaluate('next','full',p,h,True)['beat_btc'])
        h['standard','btc']['net'] = 5
        h['lower','first']['net'] = None
        self.assertFalse(evaluate('next','full',p,h,True)['passes'])

    def test_two_baskets_every_case_synthetic(self):
        class Count:
            rows = 0
            schema = ()
            def add(self, item):
                self.schema = self.schema or tuple(item)
                check(self.schema == tuple(item),'schema')
                self.rows += 1
        histories = {}
        for g in ROSTERS:
            x = History(g,[','.join(HEADER)])
            prices = array('d', (100+i*.001 for i in range(TOTAL)))
            x.values = [[prices]*4 for _ in range(7)]
            for i in x.reviews:
                x.reviews[i] = set(range(7)),tuple(range(7))
            histories[g] = x
        tables = {name:Count() for name in FILES}
        result = run(histories,tables)
        self.assertEqual((tables['cases'].rows,tables['passive'].rows),(216,48))
        self.assertEqual((tables['coverage'].rows,tables['comparisons'].rows),(64,6))
        self.assertEqual(tables['trades'].rows,tables['exposure'].rows)
        self.assertFalse(result['both_pass'])


if __name__ == '__main__':
    locked('design')
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Checks)
    names = [t.id().split('.')[-1] for t in suite]
    tests = unittest.TextTestRunner(verbosity=2).run(suite)
    if not tests.wasSuccessful():
        raise SystemExit(1)
    source = {p:digest(HERE/p) for p in ('transfer.py','preflight.py')}
    print(record(HERE/'synthetic.json', dict(source=source, passed=tests.testsRun, checks=names), True))
