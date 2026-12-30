"""Explain why the recent weekly forecast stayed in cash. No future input to a forecast."""
from collections import Counter
from decimal import Decimal as D
from statistics import mean
import math,sys
import native as n,weekly as w
from native import ROOT,S,D as DAY,U,L,ok,read
def execute(gross):
    buy=math.floor(.7*.999/61.29*L)
    back=math.floor(buy/L*(gross*61.29)*.999*U)
    return buy,back
def compare():
    p=read('weekly-recent.json')
    w.plancheck()
    lock=read('weekly-lock.json')
    ok(n.hashes(lock['files'])==lock['files'] and p['rows'][0]['cap']['n']==0,'unexpected primary')
    q=w.data('recent')
    cost=w.FILL['cap']
    lo,hi=w.calendar('recent')
    ok([x['t']for x in p['forecasts']]==w.schedule(lo,hi),'weekly schedule')
    c=Counter();rows=[];cash=7387100;gas=10**7;last=lo-1;check=[]
    for x in p['forecasts']:
        ok(x['why']=='ok'and x['latest']<=x['t']-DAY+S and x['price']==q[x['t']-S][3],'inputs')
        t=x['t'];px=x['price'];u,why=n.affordability(p['rows'][0]['cap']['cash'],10**7,px,cost.fee)
        ok(u and not why,'primary funding')
        for field in ['mc','history']:
            c[field]+=int(x[field]>0)
        c['both']+=int(min(x['history'],x['mc'])>0)
        native=[w.estimate(u,px,x[key],cost)for key in ('mc','history')]
        check.append((min(native),t,native,u))
        ok(min(native)<=0,'different decision')
        evaluations=[w.estimate(700000,61.29,x[key],cost)for key in ('mc','history')]
        if min(evaluations)<=0:continue
        c['fixed_trigger']+=1
        ok(t>last and cash>=700000 and gas-804475>=1150000,'solvency')
        cap=min(.82,(cash/U+gas/L*61.29)/10)
        ok(cap>=.42+.00505*61.29 and cap>=.70+.000804475*61.29,'calibration cap')
        a=t+S;end,sale,why=w.observed(q,t)
        ok(a<end<=hi,'exit')
        qty,back=execute(sale/q[a][0])
        gas-=100000;cash+=back-700000;last=end
        rows.append(dict(t=t,entry=a,end=end,mc=x['mc'],intact=x['history'],forecast=min(evaluations),why=why,
          qty=qty,back=back,net=(back-700000-6129)/U,stress=(back*99//100-700000-6129)/U,cash=cash,gas=gas))
    net=sum(t['net']for t in rows)
    ok(abs((cash/U+gas/L*61.29-8)-net)<1e-9,'counterfactual funding')
    val,t,values,u=max(check)
    y=dict(weeks=len(check),counts=dict(c),closest=dict(t=t,net=val,net_each=values,principal=u),
        rows=rows,net=net,stress=sum(x['stress']for x in rows),
        files=n.hashes(['clock_cost.py','weekly-recent.json','weekly-lock.json','weekly.py','native.py']))
    print(n.write('clock-details.json',y));print(y['counts'],n.iso(t),val,[(n.iso(a['t']),a['net'])for a in rows],net,y['stress'])
if __name__=='__main__':compare()

