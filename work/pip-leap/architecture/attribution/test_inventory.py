"""Synthetic inputs. No actual markets. Do not publish a synthetic table as measured."""
import unittest
from random import Random
from inventory import *
from copy import deepcopy

def mock(n=9,p=60,q=61,change=0):
    p,q=F(p),F(q)
    stamp=[];rows=[]
    for i in range(2,n+1):
        stamp.append(dict(index=i,begin=str(p),end=str(q),first_slot=100*i,second_slot=100*i+10,
            first_time=CLOCK[i],second_time=CLOCK[i]+1020,open_reason=None,exit_reason=None))
        for coin,style,case in product(TOKENS,PATHS,DEPOSITS):
            deposit=DEPOSITS[case]
            x=F(820000)-p*(50000+deposit)/1000
            fields=dict(index=i,asset=coin,style=style,case=case)
            if x<420000:
                rows.append(fields|dict(state='below minimum'))
                continue
            paid=min(723662,x.numerator//x.denominator)
            sale=paid+change
            dollars=change-50*(p+q)-p*deposit/1000
            row=fields|dict(state='complete',size=paid,leg=dict(quantity=123,sale=sale,stage='priced'),
                      outcome=dict(sale=sale,before_charges=change,after_deposit=str(dollars)))
            rows.append(row)
    return dict(through=n,sha=ENTRY,code=MATH,period=START,end=CLOCK[n]+1020,
        limit=COST,fee=50000,minimum=MIN,original=TARGET,case=DEPOSITS.copy(),
        files={f'{i}{j}.json':'a'*64 for i in range(2,n+1)for j in ('','a','b')},
        rows=rows,openings=stamp)

def where(rows,i,token='JUP',style='direct',case='existing'):
    x,=[r for r in rows if (r['index'],r['asset'],r['style'],r['case'])==(i,token,style,case)]
    return x

def omit(d,i,step='sale',**group):
    row=where(d['rows'],i,**group)
    row.update(state=step,leg=dict(stage=step))
    del row['outcome']

class Examples(unittest.TestCase):
    def test_static(self):
        protocol()
        d=account(mock(),9)
        self.assertEqual(d['reset']['count'],{'priced':84})
        self.assertEqual(d['carry']['resolved'],12)
        p=d['reset']['paths'][0]
        r=p['rows'][0]
        self.assertEqual([x['index']for x in p['rows']],list(range(3,10)))
        self.assertEqual(r['delta']['idle'],10000)
        self.assertEqual(r['delta']['relative'],-6100)
        self.assertEqual(r['conversion'],-6050)
        self.assertEqual(r['delta']['change'],3900)
        self.assertEqual(r['delta']['display_change'],0)
        self.assertEqual(r['delta']['sign_difference'],True)
        self.assertEqual(r['delta']['display_differs'],True)
        self.assertEqual(p['different'],7)
        self.assertIsNone(p['final'])

    def test_carry(self):
        d=account(mock(change=8000),9)
        for a,b in zip(d['reset']['paths'],d['carry']['paths']):
            one=0 if a['option']=='reuse'else 767350 if a['style']=='direct'else 1521825
            for x in a['rows']:self.assertEqual(x['balance']['tied'],one)
            for j,y in enumerate(b['rows'],1):
                self.assertEqual(y['balance']['free'],10**7-j*100000-one)
                self.assertEqual(y['balance']['cash'],USD+j*8000)
                if j>1:self.assertEqual(y['case'],'existing')
            z=b['final']
            self.assertEqual(z['idle'],10000)
            self.assertEqual(z['credited'],7*1900)
            self.assertEqual(z['relative'],7*1900-F(one*61,1000))
            self.assertEqual(z['gross'],56000)
            self.assertEqual(z['fees'],42700)
    def test_partial(self):
        d=account(mock(7),7)
        self.assertEqual(d['carry']['resolved'],0)
        self.assertEqual(d['carry']['count'],{'priced':60})
        self.assertTrue(all(r['final']is None for r in d['carry']['paths']))
    def test_stop_after_gap(self):
        d=mock()
        omit(d,5)
        x=account(d,9)
        for k in [0,1]:
            p=x['carry']['paths'][k]
            self.assertEqual(p['count'],dict(priced=2,unknown=1,stopped=4))
            self.assertIsNone(p['final'])
        self.assertEqual(x['carry']['resolved'],10)
        self.assertEqual(x['reset']['count'],dict(priced=83,unknown=1))
    def test_rejected(self):
        d=mock(p=85)
        omit(d,4,'purchase')
        x=account(d,9)
        for t in x['carry']['paths']:
            self.assertEqual(t['count'],dict(skipped=7))
            self.assertTrue(all(r['why']=='full reserve'for r in t['rows']))
            self.assertEqual(t['final']['relative'],0)
            self.assertEqual(t['final']['change'],-240000)
        self.assertEqual(x['carry']['resolved'],12)
    def test_unknown_prices(self):
        updates=[dict(begin=None,open_reason='missing'),dict(end=None,exit_reason='missing'),
                 dict(first_slot=510),dict(first_slot=410),dict(first_time=CLOCK[5]+121),
                 dict(second_time=CLOCK[5]+1020+100,first_time=CLOCK[5]-21)]
        for z in updates:
            d=mock()
            d['openings'][3].update(z)
            x=account(d,9)
            self.assertEqual(x['carry']['resolved'],0)
            self.assertEqual(x['carry']['count'],dict(priced=24,unknown=12,stopped=48))
            self.assertEqual(x['reset']['count'].get('unknown',0),0 if z.get('first_slot')==410 else 12)
    def test_upper_bound(self):
        s=State()
        for p,reason in [(F(400000,5050),''),(F(400001,5050),'full reserve')]:
            self.assertEqual(admission(s,p,420000,0)[1],reason)
        for size in (5,-1,1.23,True,2**64):
            with self.assertRaises(ValueError):s.settle(size,9,0)
        tag=State(7000000)
        self.assertEqual(admission(tag,F(60),723662,1521825)[1],'ten percent')
        self.assertEqual(admission(s,F(60),723662,1521825)[1],'')
    def test_distinct(self):
        for p,q,move in [(57,60,6000),(57,54,5700),(61,61,6100)]:
            a=account(mock(3,p,q,move),3)['reset']['paths'][0]['rows'][0]
            self.assertEqual(a['delta']['relative'],move-q*100)
            self.assertEqual(a['delta']['idle'],10000*(q-p))
    def test_mismatches(self):
        for key in ('size','gross','result','id','moved','duplicate','mixed','empty','zero','cost'):
            d=mock(4);row=where(d['rows'],4)
            match key:
                case 'size':row['size']+=1
                case 'gross':row['outcome']['before_charges']+=1
                case 'result':row['outcome']['after_deposit']='1'
                case 'id':d['code']='other'
                case 'moved':row['index']=3
                case 'duplicate':d['rows'].append(row.copy())
                case 'mixed':row['leg']['quantity']=True
                case 'empty':d['rows'].pop()
                case 'zero':d['openings'][1]['begin']='0'
                case 'cost':d['case']['existing']=True
            with self.assertRaises(ValueError):account(d,4)
    def test_no_future_reset(self):
        x=mock()
        a=account(x,9)
        omit(x,7)
        b=account(x,9)
        for arm in ('reset','carry'):
            for t,u in zip(a[arm]['paths'],b[arm]['paths']):
                self.assertEqual(t['rows'][:4],u['rows'][:4])
    def test_round(self):
        self.assertEqual([cents(F(v))for v in (0,4999,5000,5001,14999,15000)],[0,0,1,1,1,2])
        with self.assertRaises(ValueError):decode(b'{"a":1,"a":0}')
        with self.assertRaises(ValueError):decode(b'{"a":NaN}')

if __name__=='__main__':unittest.main()
