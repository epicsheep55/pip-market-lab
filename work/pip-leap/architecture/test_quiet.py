"""Synthetic decision boundaries, calendar arithmetic and controls. No source prices."""
import unittest
from quiet import *

def simple(changes=(),n=2,hours=4):
    series={s:[(100,100,100)]*(169+n*hours) for s in [*'ABCDEF','SOL']}
    for s,k,row in changes:series[s][169+k]=tuple(row)
    return Tape(ts(2024,1),tuple(range(0,n*hours+1,hours)),
        tuple(advance((2024,1),i)for i in range(n)),series)
class Quiet(unittest.TestCase):
    def test_rules(self):
        sealed()
        self.assertEqual(advance((2025,1),-1),(2024,12))
        self.assertEqual(advance((2024,8),24),(2026,8))
        self.assertEqual(advance((2025,2),22),(2026,12))
        self.assertEqual(advance((2025,2),18),(2026,8))
    def test_months(self):
        months=[advance((2025,2),m)for m in range(18)]
        self.assertEqual(sum(calendar.monthrange(*d)[1]for d in months),546)
        d=calendar_path('ABCDEF',months,0)
        self.assertEqual(d[:2],['B','C'])
        self.assertEqual(d[11],'A')
        for phase in range(6):self.assertEqual(set(Counter(calendar_path('ABCDEF',months,phase)).values()),{3})
    def test_variance(self):
        self.assertEqual(rank_power([100]*169),0)
        self.assertEqual(rank_power([2**j for j in range(168,-1,-1)]),0)
        self.assertEqual(rank_power([100]*168+[110]),F(167,100))
        for x in ([1]*168,[2]*170,[1]*168+[0],[1]*168+[-10]):
            with self.assertRaises(ValueError):rank_power(x)
    def test_exact_ties(self):
        scores={s:0 for s in 'FEDCBA'}
        self.assertEqual(pick(scores),'A')
        scores['A']=F(1,10**25)
        self.assertEqual(pick(scores),'B')
        with self.assertRaises(ValueError):
            pick({s:0 for s in ('SOL','Z','C','G','F','A')})
    def test_time_guard(self):
        t=simple([('A',0,(120,99,125)),('B',0,(100,98,100))])
        d,r=signals(t)
        self.assertEqual(d,['A','B'])
        self.assertEqual(r[0]['last_price_hour_utc'],'2023-12-31 23:00')
        self.assertEqual(r[0]['intended_entry_utc'],'2024-01-01 01:00')
        self.assertEqual(sum(m['selected']for m in r),2)
    def test_shifts(self):
        p=list('ABBBECBF')
        control=[shift_path('ABCDEF',p,k)for k in range(6)]
        self.assertTrue(all(set(row)==set('ABCDEF')for row in zip(*control)))
        switches=lambda d:[a!=b for a,b in zip(d,d[1:])]
        self.assertTrue(all(switches(row)==switches(p)for row in control))
    def test_flat(self):
        for case in PANELS:
            rec,book,marks=walk(simple(),['A','A'],case)
            q,fee=allocation(OPENING,case)
            self.assertEqual(rec['net'],r.sale(q,100,100,r.rate(case))-q-fee)
            self.assertEqual(book[0]['hours'],7)
            self.assertEqual(book[0]['reason'],'final')
            self.assertEqual(rec['second'],0)
            self.assertEqual(rec['closed'],1)
            self.assertEqual(marks[0],OPENING)
            self.assertEqual(rec['max_loss'],-rec['net'])
            if fee:self.assertEqual(rec['net'],-29263)
    def test_low_before_first_entry_is_ignored(self):
        rec,b,_=walk(simple([('A',0,(100,40,91))]),['A','A'],'no_cost')
        self.assertEqual((rec['net'],rec['stopped'],len(b)),(0,0,1))
    def test_entry_stop_and_next_month(self):
        rec,b,marks=walk(simple([('A',1,(100,85,105))]),['A','A'],'no_cost')
        self.assertEqual((rec['stopped'],rec['closed']),(1,2))
        self.assertEqual((b[0]['hours'],b[0]['profit']),(1,-123000))
        self.assertEqual(marks[1],OPENING-123000)
        self.assertEqual(b[1]['entry'],'2024-01-01 05:00')
        self.assertEqual(b[1]['principal'],(OPENING-123000)//10)
        self.assertEqual(rec['without_best'],-123000)
    def test_new_open_takes_priority(self):
        t=simple([('A',5,(110,1,50)),('B',5,(100,70,110))])
        rec,b,_=walk(t,['A','B'],'no_cost')
        self.assertEqual([m['reason']for m in b],['switch','low'])
        self.assertEqual([m['profit']for m in b],[82000,-246000])
        self.assertEqual(b[0]['sale'],b[1]['entry'])
        self.assertEqual(rec['without_best_asset'],-246000)
    def test_exact_boundary_reentry(self):
        t=simple([('A',4,(90,81,83))])
        rec,b,_=walk(t,['A','A'],'no_cost')
        self.assertEqual(b[0]['sale'],b[1]['entry'])
        self.assertEqual(rec['stopped'],1)
    def test_last_bar_stop(self):
        t=simple([('A',7,(100,80,105))])
        active,b,_=walk(t,['A','A'],'no_cost')
        passive,p,_=walk(t,['A','A'],'no_cost',passive=True)
        self.assertEqual(active['net'],-164000)
        self.assertEqual(passive['net'],41000)
        self.assertEqual((b[-1]['reason'],p[-1]['reason']),('low','final'))
    def test_skip_entry_keeps_sale(self):
        t=simple([('A',5,(110,1,95)),('B',5,(100,70,110))])
        rec,b,_=walk(t,['A','B'],'no_cost',omit=1)
        self.assertEqual(len(b),1)
        self.assertEqual(b[0]['reason'],'switch')
        self.assertEqual(rec['net'],82000)
        self.assertEqual(walk(t,['A','A'],'no_cost',omit=1),walk(t,['A','A'],'no_cost'))
    def test_empty_portfolio(self):
        t=simple(n=1)
        rec,b,_=walk(t,['A'],'primary',omit=0)
        self.assertEqual((rec['net'],b),(0,[]))
    def test_ticket_and_flat_fee(self):
        self.assertEqual(allocation(8199999,'primary'),(819999,0))
        self.assertEqual(allocation(8200000,'primary'),(820000,0))
        self.assertEqual(allocation(7000000,'sol_stress'),(696935,6129))
        self.assertEqual(allocation(30659,'sol_stress')[0],0)
        self.assertEqual(allocation(30660,'sol_stress')[0],1)
        self.assertEqual(sum(split_amount(820000,7)),820000)
        self.assertEqual(split_amount(101,4),(26,25,25,25))
    def test_basket(self):
        for cost in PANELS:
            rep,b,_=basket(simple(),cost)
            q,f=allocation(OPENING,cost)
            self.assertEqual((rep['closed'],rep['subminimum']),(7,7))
            self.assertEqual(sum(m['principal'] for m in b),q)
            self.assertEqual(rep['net'],sum(r.sale(m['principal'],100,100,r.rate(cost))for m in b)-q-7*f)
    def test_panels(self):
        t=simple(n=4,hours=24)
        dest=[[]for _ in range(4)]
        cur=view('toy',t,list('BAAC'),'no_cost',*dest)
        self.assertEqual([len(x) for x in dest],[20,3*6 + 4*6 + 6 + 7,4,8])
        self.assertFalse(cur['gate'])
        self.assertEqual([x['omitted_buy'] for x in dest[2]],[True,True,False,True])
    def test_marked_close(self):
        t=simple([('A',3,(100,95,130)),('A',7,(100,90,102))])
        rec,_,_=walk(t,['A','A'],'no_cost')
        self.assertEqual((rec['first'],rec['second']),(246000,-229600))
        self.assertEqual(rec['max_loss'],246000)
    def test_invalid_data(self):
        with self.assertRaises(ValueError):project({s:{} for s in (*'ABCDEF','SOL')},(2024,1),2)

if __name__=='__main__':unittest.main()
