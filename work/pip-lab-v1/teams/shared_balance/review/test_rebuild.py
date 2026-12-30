"""Synthetic tests for the shared-cash audit. No market files opened here."""
from io import StringIO
from unittest import TestCase, defaultTestLoader, TextTestRunner
from observations import (INITIAL, RULES, SETS, TRACKS, PRIORITY, closing, flat, rank,
                          size, utc, tindex)
from rebuild import Account, adjacent, screen, summary

A=168
P=A+1
D=P+96

def fixture(end=402,names=('BTCUSDT','LINKUSDT','SOLUSDC')):
    bars={s:tuple([100.]*end for _ in range(3)) for group in SETS.values() for s in group}
    choices={(i,g):(7,'') for i in range(A,end,6) for g in PRIORITY}
    for g,s in zip(PRIORITY,names):
        choices[A,g]=7,s
    return bars,choices

def replay(bars,choices,plan='three',cost='standard',method='active',cash=INITIAL):
    return Account(bars,choices,plan,A,len(bars['BTCUSDT'][0]),cost,method,cash).run()


class Edges(TestCase):
    def test_history_and_no_lookahead(self):
        b,_=fixture()
        for s in SETS['upper']:
            b[s][2][A-1]=110.
        b['ADAUSDT'][2][A-73]=112.
        b['AVAXUSDT'][2][A-168]=200.
        b['BNBUSDT'][2][A]=.0001
        self.assertEqual(rank(b,SETS['upper'][::-1],A),(7,'BNBUSDT'))
        b['BNBUSDT'][2][A-67]=0.
        self.assertEqual(rank(b,SETS['upper'],A),(6,'BTCUSDT'))
        for s in SETS['upper'][3:6]: b[s][2][0]=0.
        self.assertEqual(rank(b,SETS['upper'],A),(3,''))

    def test_invalid_csv(self):
        hdr='symbol,utc,open,high,low,close\n'
        row=f'BTCUSDT,{utc(A)},2,3,1,2\n'
        for body in [row+row,row.replace('BTC','XXX'),row.replace(',2,3,1',',2,1,3'),
                     row.replace(str(utc(A)),str(utc(A)+1)),row.replace(',3,',',inf,')]:
            with self.assertRaises(ValueError):
                flat(StringIO(hdr+body),'upper')

    def test_flat_costs_and_threshold(self):
        self.assertEqual(size(4261999,3100),0)
        self.assertEqual(size(4262000,3100),420000)
        self.assertEqual(size(6261999,3100),610000)
        self.assertEqual(size(6262000,3100),620000)
        for name,target in [('standard',-8678),('stress',-18585),('lower',-1860),('sale15',-9604)]:
            self.assertEqual(closing(620000,1.,name)['net'],target)

    def test_duplicate_SOL_different_quotes(self):
        a=replay(*fixture(names=('SOLUSDT','LINKUSDT','SOLUSDC')))
        self.assertEqual([t[1] for t in a.orders],['SOLUSDT','LINKUSDT'])
        self.assertEqual(a.tally['duplicate'],1)

    def test_existing_lower_priority_wins(self):
        b,c=fixture(names=('','','SOLUSDC'))
        c[A+6,'upper']=7,'SOLUSDT'
        a=replay(b,c)
        self.assertEqual([t[1] for t in a.orders],['SOLUSDC'])
        self.assertEqual(a.tally['duplicate'],1)

    def test_one_slot_priority_and_same_base(self):
        a=replay(*fixture(names=('SOLUSDT','LINKUSDT','SOLUSDC')),plan='one')
        self.assertEqual((len(a.orders),a.tally['duplicate'],a.tally['full']),(1,1,1))

    def test_sequential_size_after_debit(self):
        a=replay(*fixture(),cash=6_262_000)
        self.assertEqual([t[3] for t in a.orders],[620000,550000,500000])
        self.assertEqual(a.low_cash,6_262_000-1_670_000-3*3100)

    def test_two_slots_poor_cash(self):
        a=replay(*fixture(),cash=4_500_000)
        self.assertEqual([t[3] for t in a.orders],[440000])
        self.assertEqual(a.tally['too_small'],2)

    def test_no_backfill_missing_entry(self):
        b,c=fixture()
        b['BTCUSDT'][0][P]=0.
        a=replay(b,c,plan='one')
        self.assertEqual((a.tally['missed_entry'],len(a.orders),a.profit()),(1,0,0))

    def test_missing_fill_never_increases_second(self):
        b,c=fixture()
        b['BTCUSDT'][0][P]=0.
        a=replay(b,c,cash=6_262_000)
        self.assertEqual([t[3] for t in a.orders],[550000,500000])

    def test_recheck_price_time_budget(self):
        b,c=fixture()
        a=Account(b,c,'three',A,402,'standard')
        a.decide(A)
        a.balance=4_300_000
        a.purchase(P)
        self.assertEqual((a.tally['recheck'],len(a.orders)),(3,0))

    def test_stop_at_entry_and_expiry(self):
        b,c=fixture()
        b['BTCUSDT'][1][P]=85.
        b['LINKUSDT'][1][D]=1.
        a=replay(b,c)
        self.assertEqual((a.done[0]['duration'],a.done[0]['reason']),(0,'stop'))
        self.assertEqual(a.done[1]['reason'],'time')
        self.assertEqual(summary(a)['overlap_pairs'],1)

    def test_stop_before_continuation(self):
        b,c=fixture()
        c[D-1,'upper']=7,'BTCUSDT'
        b['BTCUSDT'][1][D-1]=84.
        a=replay(b,c)
        self.assertEqual((a.tally['approvals'],a.tally['extensions']),(1,0))
        self.assertEqual(a.done[0]['exit'],utc(D-1))

    def test_repeated_renewal_no_new_charge(self):
        b,c=fixture(end=480)
        c[D-1,'upper']=c[D+95,'upper']=7,'BTCUSDT'
        a=replay(b,c,plan='upper')
        self.assertEqual((a.tally['extensions'],a.done[0]['exit']),(2,utc(D+192)))
        self.assertEqual((a.done[0]['paid'],a.profit()),(623100,-8678))

    def test_renewed_original_stop_and_gap(self):
        b,c=fixture()
        c[D-1,'upper']=7,'BTCUSDT'
        b['BTCUSDT'][0][D]=200.
        b['BTCUSDT'][1][D+1]=86.
        b['BTCUSDT'][0][D+2]=b['BTCUSDT'][1][D+2]=75.
        a=replay(b,c,plan='upper')
        self.assertEqual((a.done[0]['ratio'],a.done[0]['exit']),(.75,utc(D+2)))
        self.assertEqual(a.tally['worse_gaps'],1)

    def test_no_same_hour_sale_reuse(self):
        b,c=fixture(names=('BTCUSDT','',''))
        c[D-1,'next']=7,'LINKUSDT'
        b['BTCUSDT'][0][D]=300.
        a=replay(b,c,cash=6_262_000)
        self.assertEqual(a.orders[1][3],550000)
        self.assertEqual(a.orders[1][-1],a.done[0]['pre_sale_cash'])
        self.assertEqual(summary(a)['both_actions'],1)

    def test_no_slot_released_during_review(self):
        b,c=fixture(names=('BTCUSDT','',''))
        c[D-1,'next']=7,'LINKUSDT'
        b['BTCUSDT'][1][D-1]=70.
        a=replay(b,c,plan='one')
        self.assertEqual((a.tally['full'],len(a.orders)),(1,1))

    def test_interrupted_before_batch(self):
        b,c=fixture()
        b['SOLUSDC'][0][D]=0.
        a=replay(b,c)
        r=summary(a)
        self.assertEqual((r['sales'],r['open_positions'],r['cash']),(0,3,INITIAL-3*623100))
        self.assertEqual((r['unpriced_at'],r['terminal_cash'],r['net']),(utc(D),None,None))
        self.assertEqual(r['hours_3'],96)

    def test_missing_after_other_entry(self):
        b,c=fixture(names=('BTCUSDT','',''))
        c[D-1,'next']=7,'LINKUSDT'
        b['BTCUSDT'][0][D]=0.
        a=replay(b,c)
        self.assertEqual((len(a.book),len(a.done),a.balance),(2,0,INITIAL-2*623100))

    def test_same_hour_drawdown_and_overlap(self):
        b,c=fixture()
        b['BTCUSDT'][0][D]=160.
        b['LINKUSDT'][0][D]=b['SOLUSDC'][0][D]=75.
        a=replay(b,c)
        r=summary(a)
        self.assertEqual((r['draw'],r['sync_hours'],r['sync_days']),(0,1,1))
        self.assertEqual((r['overlap_sales'],r['overlap_pairs'],r['both_lost_pairs']),(3,3,1))
        self.assertEqual((r['sale_hours'],r['sale_days'],r['sale_months']),(1,1,1))
        self.assertEqual(len(set(x['cash'] for x in a.done)),1)

    def test_overlap_boundaries(self):
        data=[dict(entry=1,exit=2,net=-1,group='a',base='a'),
              dict(entry=2,exit=3,net=-1,group='b',base='b'),
              dict(entry=2,exit=2,net=-1,group='c',base='c')]
        self.assertEqual(adjacent(data)['overlap_sales'],0)

    def test_capacity_and_exposure(self):
        for plan in TRACKS:
            a=replay(*fixture(),plan=plan)
            r=summary(a)
            n=TRACKS[plan][1]
            self.assertEqual(r['hours_'+str(n)],97)
            self.assertEqual(r['stake_hours'],n*620000*96)
            self.assertEqual(r['peak_share'],round((n*620000)/(INITIAL-n*3100),10))

    def test_timer_near_end(self):
        self.assertEqual(replay(*fixture(end=264)).tally['too_late'],3)
        b,c=fixture(end=360)
        c[D-1,'upper']=7,'BTCUSDT'
        self.assertEqual(replay(b,c).tally['approvals'],0)

    def test_passive_no_stop_gaps_or_partial(self):
        b,c=fixture()
        b['BTCUSDT'][1][P]=40.
        self.assertEqual(replay(b,c,method='first').done[0]['exit'],utc(401))
        b['LINKUSDT'][0][D]=0.
        self.assertIsNone(replay(b,c,method='anchor').profit())
        b,c=fixture(names=('BTCUSDT','',''))
        self.assertIsNone(replay(b,c,method='first').profit())
        self.assertEqual(replay(b,c,method='anchor',plan='one').profit(),-8678)

    def test_same_day_loss_sync(self):
        b,c=fixture()
        b['BTCUSDT'][1][P]=80.
        b['SOLUSDC'][1][P+2]=80.
        r=summary(replay(b,c))
        self.assertEqual((r['sync_days'],r['sync_hours']),(1,0))

    def test_sales_count_and_gates(self):
        active={(p,c):dict(sales=101,net=3 if p=='three' else 1,without_sale=1,
                           without_base=1,without_month=1,stake_hours=1000) for p in TRACKS for c in RULES}
        passive={(p,c,r):dict(net=1) for p,c in active for r in ('first','anchor')}
        self.assertTrue(screen(active,passive,'full')['passes'])
        active['three','standard']['stake_hours']=3000
        self.assertFalse(screen(active,passive,'full')['passes'])
        active['three','standard'].update(stake_hours=1000,sales=99)
        self.assertFalse(screen(active,passive,'full')['passes'])
        self.assertTrue(screen(active,passive,'late')['passes'])
        passive['next','lower','first']['net']=None
        self.assertFalse(screen(active,passive,'late')['passes'])

    def test_batch_cash_cannot_count_twice(self):
        b,c=fixture()
        c[D-1,'upper']=7,'BTCUSDT'
        b['SOLUSDC'][0][D]=0.
        a=replay(b,c)
        r=summary(a)
        self.assertEqual((r['approvals'],r['extensions'],r['sales']),(1,0,0))
        self.assertEqual((r['missing'],r['open_symbols']),('SOLUSDC','BTCUSDT|LINKUSDT|SOLUSDC'))
        self.assertEqual((r['paid'],r['open_paid']),(3*623100,3*623100))

    def test_missing_decision_hour_cancels_pending_intent(self):
        b,c=fixture(names=('BTCUSDT','',''))
        c[A+6,'next']=7,'LINKUSDT'
        b['BTCUSDT'][0][A+6]=0.
        a=replay(b,c)
        r=summary(a)
        self.assertEqual((r['committed'],r['entries'],r['cancelled']),(2,1,1))

    def test_100th_sale_actual_time(self):
        b,c=fixture(end=A+10200)
        for t in range(A,A+10200,102): c[t,'upper']=7,'BTCUSDT'
        r=summary(replay(b,c,plan='upper'))
        self.assertEqual((r['sales'],r['extensions'],r['close_100']),(100,0,utc(A+10195)))


def checks():
    suite=defaultTestLoader.loadTestsFromTestCase(Edges)
    names=[item.id().split('.')[-1] for item in suite]
    result=TextTestRunner().run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    return names

if __name__=='__main__':
    checks()
