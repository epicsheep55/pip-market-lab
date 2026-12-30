import unittest,copy
from audit import *
class Audit(unittest.TestCase):
    def setUp(self):
        self.report=load(D/'period-a.json')['stats']
        home=D if (D/'ticket-a.json').exists()else D.parent/'ticket'
        self.ticket=load(home/'ticket-a.json')
    def edited(self,keys,value):
        altered=copy.deepcopy(self.report)
        d=altered
        for k in keys[:-1]:d=d[k]
        d[keys[-1]]=value
        self.assertRaises(ValueError,testrow,altered,self.ticket)
    def test_reconcile(self):
        testrow(self.report,self.ticket)
        self.edited(['two','count','details','accepted'],2)
        self.edited(['two','count','details','full_impact'],True)
        self.edited(['two','matches','n'],False)
        self.edited(['one','matches','details','overlap_exit'],4)
    def test_removing_top(self):
        self.edited(['two','without_largest'],18)
        self.edited(['one','without_largest'],0)
        self.edited(['one','without_largest'],50)
    def test_links(self):
        self.edited(['matched'],0)
        self.edited(['matched_both'],26)
        self.edited(['skipped'],2210)
        self.edited(['invalid'],865)
        self.edited(['unconfirmed_amounts'],1)
    def test_group(self):
        self.edited(['one','count','other'],4)
        self.edited(['two','count','continued'],14)
        self.edited(['one','count','cost_or_clear'],1)
        self.edited(['two','matches','tokens'],2)
        self.edited(['one','count','tokens'],43)
    def test_sum(self):
        d=add([self.report,self.report])
        self.assertEqual(d['one']['matches']['n'],16)
        self.assertEqual(d['two']['count']['both'],6)
        self.assertEqual(d['reviews'],6152)
        self.assertEqual(add([{'v':{'a':11}},{'v':{'b':12}}]),{'v':{'a':11,'b':12}})
    def test_types(self):
        self.assertRaises(ValueError,obj,[('ingress',1),('ingress',3)])
        for bad in [None,-1,True,False,0.0,10000001]:
            self.assertRaises(ValueError,count,bad)
if __name__=='__main__':unittest.main()
