"""Supplemental comparable funding checks for retained schedules, cash model unchanged."""
from __future__ import annotations
import json, sys, importlib.util
from pathlib import Path
import native as n, panel, blind_cases as bc
from native import ok,ROOT
from types import SimpleNamespace
def channel():
    spec=importlib.util.spec_from_file_location('slow',ROOT/'teams/trend/trend.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module
def compute():
    mod=channel();result={};book=panel.collect()
    forecasts=panel.rows(ROOT/'teams/creative-council/decisions.csv')
    for p in panel.PERIODS:
        lo,hi=n.bounds(p);q=n.tape(p)
        choices={}
        for key,size in [('creative-council',15),('creative-council:comparison12',12)]:
            ticks=[int(d['signal'])for d in forecasts if d['period']==p and d['signal'+str(size)]=='1']
            choices[key]={k:n.path(q,ticks,lo,hi,n.CASES[k]) for k in ('primary','stress','reserve','limits')}
        cal=mod.signals(q,lo,hi)
        choices['trend']={}
        for k in ('primary','stress','reserve','limits'):
            # Local reference for one offline function. No modification to shared library.
            ref=SimpleNamespace(**vars(n))
            ref.affordability=lambda cash,gas,rate,fee:n.affordability(cash,gas,rate,fee,full=k=='reserve')
            mod.n=ref
            choices['trend'][k]=mod.replay(q,lo,hi,cal,n.CASES[k])
        mod.n=n
        for name,cases in choices.items():
            for case,metric in [('primary','net'),('stress','stress')]:
                base=book[name]['periods'][p]
                ok(panel.near(cases[case]['net'],base[metric]),'variant mismatch')
            ok([r['signal']for r in cases['primary']['trades']]==[r['signal']for r in base['trades']],'trigger mismatch')
        result[p]=choices
    print(n.write('extra-reserve.json',result))
    for name,arms in result['ab'].items():print(name,arms['reserve']['n'],round(arms['reserve']['net'],6))
def merged():
    book=panel.collect()
    more=n.read('extra-reserve.json')
    for k,v in book.items():
        for p,st in v['periods'].items():
            if k in more[p]:
                c=more[p][k]
                st.update(required=c['reserve']['n'],limits=c['limits']['net'],vs_idle=c['primary']['vs_idle'],
                   marked=c['primary']['ending_dollars'],idle=c['primary']['passive_dollars'])
            elif k.startswith('n')and k[1:].isdigit():
                c=n.read('native-'+p+'.json')['trials'][int(k[1:])]
            else:
                team,_,variant=k.partition(':')
                _,c=panel.fetch(team,variant,p)
            res=c['reserve']
            st.update(required_net=res['net'],required_wins=res.get('win',res.get('wins')))
            ok(panel.near(st['vs_idle'],st['marked']-st['idle']) and st['required']==res['n'],'marks')
            if res.get('trades')is not None:
                ok(len(res['trades'])==res['n'],'count')
                st.update(required_signals=[v['signal']for v in res['trades']])
            else:ok(res['n']==0 or k=='adaptive','missing')
    return book
if __name__=='__main__':
    compute()
    for k,v in merged().items():
        x=v['periods']['ab']
        if x['required']:print(k,x['required'],x['required_net'],x.get('required_signals'))

