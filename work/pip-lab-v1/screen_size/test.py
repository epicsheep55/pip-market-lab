from pathlib import Path
import sys,unittest,json,copy
sys.path.insert(0,str(Path(__file__).parent))
from decimal import Decimal as D
from collections import Counter
import measure as m
from prices import arithmetic,compact,quote_kind,decorate,count_groups,ASSUMPTIONS,cents
class Reader:
    VETOES=('a','b')
def fake(t,x=620000,kind='bound',den='wrapped',risk=True,approved=False,clean=True,rate='1',proceeds=690000):
    return dict(at=t,approved=approved,yes=set('abcdefghij'if approved else 'abcdefg'if risk else 'af'),
        quote_kind=kind,denomination=den,proposed=x,clean=clean,
        lot=(dict(entry=x,price=D(rate),proceeds=proceeds,par=kind=='unbound')
        if kind in ('bound','unbound')else None))
def aggregate(v):
    out=count_groups(Reader,v,0,7200,Counter())
    m.validate(out)
    return out

class Tests(unittest.TestCase):
    def test_first_hour_not_a_limit(self):
        t=aggregate({1:[fake(20,kind='unavailable',risk=False),fake(5000,den='direct',approved=True)]})
        self.assertEqual(t['scan']['approvals'],1)
        for tag in ['quoted','approved','risk']:self.assertEqual(t['groups'][tag]['recorded'],{'bound':1})
        self.assertEqual(t['groups']['first']['recorded'],{'unavailable':1})
        self.assertEqual(t['quoted_by_asset']['direct']['anchors'],1)
        self.assertEqual(t['quoted_by_asset']['wrapped']['anchors'],0)

    def test_equality_and_threshold(self):
        z=arithmetic(700000,170,'both',D(1))
        self.assertEqual(z,dict(size=700000,measured=True,ceiling=True,standard=671000,strict=678164))
        self.assertEqual(arithmetic(820000,165,'both',D(1))['strict'],700001)
        self.assertEqual(arithmetic(820000,170,'both',D(1))['strict'],700000)
        self.assertTrue(arithmetic(690000,165,'both',D(1))['ceiling'])
        self.assertFalse(arithmetic(690000,170,'both',D(1))['ceiling'])
        anchors={i:[fake(i+1,700000,proceeds=z)] for i,z in enumerate([670999,671000,678163,678164])}
        self.assertEqual(aggregate(anchors)['groups']['first']['profiles']['170_both']['fixed'],
                         {'same_ok_no_no':1,'same_ok_yes_no':2,'same_ok_yes_yes':1})

    def test_change_invalidates_proceeds(self):
        a=aggregate({0:[fake(1,820000,proceeds=10**15)],1:[fake(2,420000,rate='0.9995',proceeds=10**15)]})
        self.assertEqual(a['groups']['first']['profiles']['170_both']['fixed'],{'changed_mark_ok':1,'changed_stop':1})

    def test_missing_and_unbound(self):
        a=aggregate({idx:[fake(12,kind=key)]for idx,key in enumerate(['unbound','invalid','unavailable','missing'])})
        self.assertEqual(a['groups']['quoted']['anchors'],1)
        self.assertEqual(a['groups']['first']['profiles']['165_target']['fixed'],{})
        self.assertEqual(a['groups']['first']['profiles']['165_target']['parity'],{'unchanged_mark_ok':4})
        self.assertEqual(quote_kind({'evidence':{}},fake(1)),'missing')
        q=fake(1)
        self.assertEqual(quote_kind({'evidence':{'quote_usdc_price':None}},q),'unbound')
        q['pool']=(0,0,'unknown')
        self.assertEqual(decorate({'evidence':{'quote_usdc_price':1}},lambda row:q,{'direct':'direct'})['quote_kind'],'unsupported')
        self.assertEqual(aggregate({1:[q]})['groups']['quoted']['anchors'],0)

    def test_tie_and_history(self):
        a=aggregate({1:[fake(2),fake(2,approved=True)],2:[fake(3,clean=False),fake(4,approved=True)]})
        t=a['groups']['first']
        self.assertEqual(t['recorded'],{'history':1,'tie':1})
        self.assertEqual(t['profiles']['170_both']['fixed'],{})
        self.assertEqual(a['groups']['approved']['recorded'],{'tie':1,'bound':1})

    def test_unusable(self):
        for val in [False,None,1.0,419999,820001]:
            t=aggregate({1:[fake(50,x=val,kind='missing')]})['groups']['first']
            self.assertEqual(t['ticket'],{'unusable':1})
            with self.assertRaises(ValueError): arithmetic(val,170,'none',D(1))
        for val in [D('NaN'),D(0),D('1.00501'),D('.9949'),1,False]:
            with self.assertRaises(ValueError): arithmetic(420000,170,'both',val)
        self.assertEqual(cents(420001),'other')
        self.assertEqual(cents(700000),'c70')

    def test_end_exclusive(self):
        with self.assertRaises(ValueError):aggregate({1:[fake(7200)]})
        with self.assertRaises(ValueError):aggregate({1:[fake(4),fake(1)]})
        self.assertEqual(aggregate({})['scan']['gap_ceiling'],7200)
        self.assertEqual(aggregate({1:[fake(0),fake(3.9),fake(7199)]})['scan']['gap_ceiling'],7196)

    def test_all_cents(self):
        t=aggregate({x:[fake(x,x*10000)]for x in range(42,83)})['groups']['first']
        self.assertEqual(len(t['cents']),41)
        self.assertEqual(t['profiles']['170_both']['tickets_unchanged'],{'other':3})
        self.assertEqual(t['profiles']['165_both']['tickets_unchanged'],{'other':4})
        self.assertEqual(t['profiles']['165_none']['parity']['unchanged_mark_ok'],31)

    def test_earlier_examples(self):
        doc=m.day.confirmed(m.LAB/'price_limits/Bounds.json','6e80b568b7c4c386f94b559f0bd9c01e8e109cda24d060f146c2c2fdb71e71d5')
        checked=0
        for row in doc['examples']:
            e,q=row['example'],row['result']
            if e['created']=='bridge_only'or not e['measure']:continue
            r=arithmetic(e['plan'],e['width'],e['created'],D(e['rate'])/10000)
            self.assertEqual(r['size'],q['final_raw'])
            self.assertEqual(r['standard'],q['reverse_95_min_raw'])
            self.assertEqual(r['strict'],q['reverse_stop_min_raw'])
            self.assertEqual(r['ceiling'],q['state']=='possible')
            checked+=1
        self.assertEqual(checked,54)

    def test_totals(self):
        block=aggregate({0:[fake(0)],1:[fake(35,700000,den='direct')],2:[fake(3599,approved=True)]})
        out=m.merge([block]*10)
        out['scan']['gap_ceiling']=block['scan']['gap_ceiling']
        m.validate(out)
        for where in ('anchors','recorded','profiles','cents','ticket'):
            v=copy.deepcopy(out)
            v['groups']['first'][where]=999 if where=='anchors' else {}
            with self.assertRaises(ValueError):m.validate(v)
        for k in ('cents','fixed'):
            v=copy.deepcopy(block)
            if k=='cents':v['quoted_by_asset']['wrapped']['cents']={'invalid':2}
            else:v['groups']['first']['profiles']['165_both']['fixed']={'invalid':3}
            with self.assertRaises(ValueError):m.validate(v)

    def test_conflict(self):
        q=fake(10,x=700000)
        q['pool']=(0,0,'valid')
        raw={'evidence':{'quote_usdc_price':1},'amount':0.42}
        old=decorate(raw,lambda record:q.copy(),{'valid':'wrapped'})
        self.assertEqual(old['quote_kind'],'conflict')
        current=fake(22,x=620000)
        z=aggregate({1:[old,current]})
        self.assertEqual(z['groups']['first']['availability'],{'conflict':1})
        self.assertEqual(z['groups']['quoted']['ticket'],{'middle':1})
        self.assertFalse(z['groups']['first']['profiles']['165_both']['fixed'])
        self.assertEqual(quote_kind({'evidence':{'quote_usdc_price':1},'amount':0.70},q),'bound')
        for n in [True,None,float('nan'),0.700000001,'0.70']:
            self.assertEqual(quote_kind({'amount':n,'evidence':{'quote_usdc_price':1}},q),'conflict')
    def test_strict_gap(self):
        sample=aggregate({1:[fake(3600)]})
        for mutate in [{'gap_ceiling':0},{'gap_ceiling':1},{'gap_ceiling':3599},{'approvals':1}]:
            edited=copy.deepcopy(sample)
            edited['scan'].update(mutate)
            with self.assertRaises(ValueError):m.validate(edited)
        edited=copy.deepcopy(sample)
        edited['scan'].update(gap_ceiling=7195,periods=10)
        with self.assertRaises(ValueError):m.validate(edited)
        edited=copy.deepcopy(sample)
        edited['groups']['risk']['profiles']['170_both']['parity']={'changed_stop':1}
        with self.assertRaises(ValueError):m.validate(edited)

    def test_pin(self):
        v=m.method()
        self.assertEqual(len(v['periods']),10)
        self.assertEqual(v['periods'][0][0],1798423200)
        self.assertEqual(v['periods'][-1][1],1798495200)
        self.assertEqual(set(m.constants().values()),{'wrapped','direct'})
if __name__=='__main__':unittest.main()
