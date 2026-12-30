"""Synthetic checks for the breadth filter and cost comparisons."""
import unittest
from test_quiet import simple
from sync_days import *

def construct(returns,cases=(),days=2):
    prices=[]
    for d,arr in enumerate(returns):
        for sym,p in zip('ABCDEF',arr):
            prices.extend([(sym,24*d-7,(10000,10000,10000)),(sym,24*d-1,(10000,min(10000,10000+p),10000+p))])
    return simple(prices+list(cases),n=days,hours=24)
class Check(unittest.TestCase):
    def test_fixed_inputs(self):confirm()
    def test_bar_and_count(self):
        t=construct([[200,100,100,100,99,1],[200,100,100,100,100,0]])
        first,second=evaluate(t,0),evaluate(t,1)
        self.assertEqual((first.past,first.count,first.keep),(F(1,50),4,True))
        self.assertEqual((second.count,second.keep,second.eligible),(5,False,True))
        self.assertEqual(evaluate(construct([[199,1]]),0).eligible,False)
    def test_count_and_leader_tie(self):
        x=evaluate(construct([[100,201,201,199,200,199]]),0)
        self.assertEqual((x.winner,x.count,x.keep),('B',6,False))
    def test_bands(self):
        self.assertEqual([Setup(0,'A',F(i,100),2).band for i in (1,2,3,5,10)],['below2','2–3','3–5','5–10','10+'])
    def test_entry_open_only(self):
        t=construct([[500]],[('A',0,(100,1,190)),('A',1,(110,109,111)),('A',7,(120,1,10))])
        y=price(t,evaluate(t,0))
        self.assertEqual((y.purchase,y.buy,y.exit_hour,y.sell,y.kind),(1,110,7,120,'timer'))
    def test_exact_stop(self):
        for hour in range(1,7):
            t=construct([[500]],[('A',hour,(100,85,122)),('A',hour+1,(100,50,180))])
            y=price(t,evaluate(t,0))
            self.assertEqual((y.exit_hour,y.sell,y.kind),(hour+1,85,'low'))
            self.assertEqual(trade(820000,y,F(1),0),-123000)
    def test_no_price_lookahead(self):
        t=construct([[100,210,208]],[('B',-8,(2,1,1)),('A',0,(901,100,900)),('B',0,(100,10,10))])
        self.assertEqual(evaluate(t,0).winner,'B')
    def test_missing_and_zero(self):
        t=construct([[202]],[('E',-3,(100,1,0))])
        with self.assertRaises(ValueError):evaluate(t,0)
    def test_no_event(self):
        t=construct([[100],[99]])
        _,ops=records(t)
        self.assertEqual(ops,[])
        q,tables=run_panel(t,ops,'primary')
        self.assertIn('coverage',q['checks'])
        self.assertEqual((q['net'],q['benefit'],q['sales'],q['best']),(0,0,0,None))
    def test_exact_basket(self):
        t=construct([[201]],[('A',2,(100,80,100))])
        op=price(t,evaluate(t,0))
        low,close=six(600000,op,F(1),0)
        self.assertEqual((low,close),(-20000,0))
        self.assertEqual(six(600000,op,F(1),1000),(-26000,-6000))
    def test_fixed_omissions(self):
        t=construct([[201],[201,101,101,101,101]],[('A',7,(110,100,110)),('A',31,(90,90,90))])
        d,ops=records(t)
        f,bins,_=matching(ops,'no_cost')
        self.assertEqual((f['constant'],f['constant_full'],f['constant_missed']),(82000,0,-82000))
        self.assertEqual((f['mixed_bands'],f['stratified'],f['same_count']),(1,0,0))
        q,diag=run_panel(t,ops,'no_cost')
        self.assertEqual(q['benefit'],82000)
        self.assertEqual(q['worst_omission'],0)
        self.assertEqual(len(diag['Accounts']),2)
    def test_selection_vs_sizing(self):
        t=construct([[201,110,101,102,103],[300]],[('A',1,(100,80,120)),('A',31,(120,100,120))])
        q,diag=run_panel(t,records(t)[1],'no_cost')
        self.assertEqual(q['first'],0)
        self.assertEqual(q['rejected_dynamic'],-164000)
        self.assertEqual(q['sizing_effect'],1680)
        self.assertEqual(q['conditional_edge'],0)
    def test_fee_and_gas_size(self):
        t=construct([[230],[350]])
        q,_=run_panel(t,records(t)[1],'sol_stress')
        self.assertEqual((q['net'],q['worst_omission'],q['wins']),(-58526,-58526,0))
        self.assertEqual(q['beyond_gas'],0)
    def test_repeated_day_fails(self):
        t=construct([[201]])
        _,ops=records(t)
        with self.assertRaises(ValueError):run(t,ops*2,'no_cost')
    def test_buy_skip_keeps_first_name(self):
        t=construct([[220,219],[201,200]])
        book,rows,_=run(t,records(t)[1],'primary',skip='A')
        self.assertEqual(rows,[])
        self.assertEqual(book['net'],0)
    def test_windows(self):
        self.assertEqual(730+668+2*546,2490)
if __name__=='__main__':unittest.main()
