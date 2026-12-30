import unittest
import json
import price_reason as p


class TestPriceDetails(unittest.TestCase):
    def setUp(self):
        self.vote=dict(t=35,cycle=4,digest='x')
        self.case=dict(passed=True,status='Price outside limit',missing=[])
        self.points=[35]
        self.stat=dict(count=6,test='average',price=.000965,mean=.00097545)

    def test_exact_labels_only(self):
        def line(t,value):
            return json.dumps(dict(at=t,message=value)).encode()+b'\n'
        message='Buy quote outside the 3% limit for the market quote.'
        raw=line(30,message)+line(31,message+' private')+line(32,42)+line(33,message)+line(34,message)[:-1]
        self.assertEqual(p.quotes(raw,30,33),[[30,'buy']])
        self.assertEqual(p.quotes(raw,33,35),[[33,'buy']])

    def test_price_direction(self):
        p.apply(self.case,self.vote,self.points,[[41.25,'buy']],{})
        self.assertEqual(self.case['price_note'],'buy')
        self.assertIn('3%',self.case['status'])
        self.assertEqual(self.case['delay'],6.25)

    def test_boundary(self):
        p.apply(self.case,self.vote,self.points,[[65,'resale']],{})
        self.assertEqual(self.case['price_note'],'resale')

    def test_extra_or_late_notices_stay_unassigned(self):
        for points,marks in [([31,35],[[40,'buy']]),([35],[[65.1,'buy']]),
                             ([35],[[36,'buy'],[47,'resale']])]:
            with self.subTest(marks):
                p.apply(self.case,self.vote,points,marks,{})
                self.assertNotIn('price_note',self.case)

    def test_do_not_reclassify_ambiguous_notices(self):
        self.case['status']='Multiple possible matches'
        p.apply(self.case,self.vote,self.points,[[40,'earlier']],{})
        self.assertNotIn('price_note',self.case)

    def test_chart_exact_evidence(self):
        case=dict(passed=False,status='Required NO · Sniper',missing=['Sniper'])
        observations={(4,'x'):self.stat,(4,'z'):self.stat}
        p.apply(case,self.vote,[],[],observations)
        self.assertEqual(case['status'],'$0.000965 below 6-bar average of $0.00097545')
        self.assertEqual(set(observations),{(4,'z')})

    def test_no_replacement_of_other_rejection(self):
        case=dict(passed=False,status='Top ten above limit',missing=['Sniper','Holder stability'])
        p.apply(case,self.vote,[],[],{(4,'x'):self.stat})
        self.assertIn('Top ten above limit',case['status'])
        self.assertIn('Sniper',case['status'])

    def test_bad_chart_does_not_explain_an_approval(self):
        with self.assertRaises(ValueError):
            p.apply(self.case,self.vote,self.points,[],{(4,'x'):self.stat})

    def test_equal_is_not_below(self):
        case=dict(passed=False,missing=['Sniper'])
        with self.assertRaises(ValueError):
            p.apply(case,self.vote,[],[],{(4,'x'):dict(self.stat,mean=self.stat['price'])})
