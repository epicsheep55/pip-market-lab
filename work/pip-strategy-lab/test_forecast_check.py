"""Earlier-only forecasts and known price paths. No network."""
import unittest
from unittest.mock import patch
from forecast_check import *

class ForecastScores(unittest.TestCase):
    def setUp(self):
        self.bars={i*300:dict(l=97.,h=104.,c=101.)for i in range(12)}
    def test_price_outcomes(self):
        self.assertTrue(outcome(self.bars,0,100))
        self.bars[3300]["c"]=100
        self.assertFalse(outcome(self.bars,0,100))
        self.bars[0]["h"]=120
        self.assertTrue(outcome(self.bars,0,100))
        self.bars[300]["l"]=85
        self.assertTrue(outcome(self.bars,0,100))
        self.bars[0]["l"]=85
        self.assertFalse(outcome(self.bars,0,100))
        self.bars.pop(600)
        self.assertIsNone(outcome(self.bars,0,100))
    def test_time_travel(self):
        self.bars[-300]=dict(l=1,h=200,c=4)
        self.bars[3600]=dict(l=1,h=200,c=4)
        self.assertTrue(outcome(self.bars,0,100))
        with self.assertRaises(ValueError):outcome(self.bars,0,-1)
    def test_scores(self):
        self.assertIsNone(score([]))
        self.assertEqual(score([(0,False),(1,True)]),0)
        self.assertEqual(score([(1,False),(0,True)]),1)
        self.assertEqual(score([(.5,False),(.5,True)]),.25)
        for bad in [(1.1,True),(float("nan"),False),(.2,None),(0,0)]:
            with self.assertRaises(ValueError):score([bad])
    def test_same_denominator(self):
        rows=[dict(mint=k,stamp=7,yes=ok,model=p,history=q) for k,ok,p,q in
                (("a",True,.8,.5),("b",False,.3,.4),("c",None,None,None))]
        r=summarize(rows,"yes","model","history",.5)
        self.assertEqual(r["missing"],1)
        self.assertEqual(r["n"],2)
        self.assertEqual(r["hits"],1)
        self.assertEqual(r["hours"],1)
        self.assertAlmostEqual(r["calculator"],.065)
        self.assertAlmostEqual(r["history"],.205)
        self.assertEqual(r["fixed"],.25)
        self.assertTrue(r["beats_both"])
        self.assertFalse(summarize([],"yes","model","history",.5)["beats_both"])
    def test_nonresponses(self):
        vals=[dict(p_green=.65,expected_net=None,positive=None),
              dict(p_green=.55,expected_net=.003,positive=True,net=.01,stress=-.001),
              dict(p_green=.4,expected_net=-.02,positive=False,net=-.14,stress=-.15)]
        sel=segments(vals)
        self.assertEqual(sel["green_50"]["forecasts"],2)
        self.assertEqual(sel["green_50"]["priced"],1)
        self.assertEqual(sel["green_50"]["wins"],1)
        self.assertEqual(sel["green_50"]["stressed"],0)
        self.assertEqual(sel["mean_positive"]["priced"],1)
    def test_opening_window(self):
        doc=dict(stage="fixed-1",start=FUTURE[0],end=OPEN+3600,forecasts=[dict(
                 stamp=FUTURE[0],mint="fake")],complete=False)
        with patch("forecast_check.verified",return_value="check"),patch("forecast_check.time.time",return_value=OPEN+3800):
            result=check(doc,{})
            self.assertEqual(result["potential"],4)
            self.assertEqual(result["count"],0)
            self.assertEqual(result["gaps"],4)
            self.assertEqual(result["cash"]["hits"],0)
            self.assertIsNone(result["cash"]["calculator"])
    def test_history_before_forecast(self):
        src=load(ROOT/"hourly-initial.json")
        data=prices("initial")
        x=src["forecasts"][0]
        key=x["mint"]
        t=x["stamp"]
        mat={m:dict(v)for m,v in data.items()}
        mat[key]={k:v for k,v in data[key].items()if k<t}
        doc=dict(src,forecasts=[x])
        with patch("forecast_check.verified",return_value="check"):
            r=check(doc,data)["reviews"][0]
            s=check(doc,mat)["reviews"][0]
            for k in ("p_green","p_gain","prior_green","prior_gain","expected_net"):
                self.assertEqual(r[k],s[k])
            self.assertIsNone(s["green"])
            self.assertIsNone(s["positive"])
            with self.assertRaises(ValueError):check(dict(doc,forecasts=[x,x]),mat)

if __name__=="__main__":unittest.main()
