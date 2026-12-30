"""Two fully disjoint groups of 100 realized changes within each continuous record."""
from pathlib import Path
import sys
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare_v2 import *
def parts(seq,begin,name):
    if not seq:
        return dict(window=name,sales=0,begin='',entry='',end='',hours=None,gross=D(0),expenses=D(0),net=D(0),wins=0,
            best=D(0),omit_sale=D(0),leader='',contribution=D(0),omit_coin=D(0))
    gross=net=wins=best=D(0)
    assets=Counter()
    for r in seq:
        gain=D(r['credit'])-D(r['debit'])
        assert gain==D(r['net'])
        gross+=D(r['gross'])
        net+=gain
        wins+=int(gain>0)
        best=max(best,gain)
        assets[r['symbol']]+=gain
    s=max(assets,key=assets.get)
    contribution=max(D(0),assets[s])
    t1=seq[-1]['exit']
    delta=(datetime.fromisoformat(t1)-datetime.fromisoformat(begin)).total_seconds()
    assert delta>0 and delta%3600==0
    return dict(window=name,sales=len(seq),begin=begin,entry=seq[0]['entry'],end=t1,hours=int(delta/3600),
        gross=gross,expenses=gross-net,net=net,wins=int(wins),best=best,omit_sale=net-best,leader=s if contribution>0 else '',
        contribution=contribution,omit_coin=net-contribution)
def execute(mode):
    assert mode in ('save','verify')
    save=mode=='save'
    assert hashed(DIR/'Agreement.json')=='07fc271a7cb69cca139d0708e3142a7118cb29b339383243c449adc6fd9f48d5'
    assert hashed(DIR/'Receipt.json')==data(DIR/'Agreement.json')['ledger']
    for n,h in data(DIR/'Receipt.json')['files'].items():assert hashed(DIR/n)==h
    sales=defaultdict(list)
    for r in rows(DIR/'Sales.csv'):
        if r['strategy']=='plurality'and r['micro']in ('0','200'):
            sales[r['period'],r['micro']].append(r)
    periods={'early':'2024-07-08T00:00Z','later':'2025-08-01T00:00Z'}
    controls={(r['period'],r['micro']):r for r in rows(DIR/'Accounts.csv')if r['strategy']=='plurality'}
    output=[]
    for p,start in periods.items():
        for micro in ('0','200'):
            cohort=sales[p,micro]
            a=controls[p,micro]
            assert len(cohort)==int(a['sales'])>=200
            assert int(a['missing'])==int(a['unresolved'])==0
            assert len(set(t['entry'] for t in cohort))==len(cohort)
            assert all(prev['exit']<cur['decision']for prev,cur in zip(cohort,cohort[1:]))
            assert cohort[99]['exit']<cohort[-100]['decision']
            group=[parts(cohort[:100],start,'first'),parts(cohort[100:-100],cohort[100]['decision'],'between'),
                   parts(cohort[-100:],cohort[-100]['decision'],'last')]
            for name,goal in (('net','total_net'),('expenses','cost'),('sales','sales'),('wins','positive')):
                assert sum(r[name] for r in group)==D(a[goal])
            assert sum(r['net'] for r in group)==D(a['cash'])-8
            assert group[0]['net']==D(cohort[99]['settled'])-8
            assert group[2]['net']==D(cohort[-1]['settled'])-D(cohort[-101]['settled'])
            for row in group:
                output.append(dict(period=p,micro=micro,**row))
                print(p,micro,row['window'],row['sales'],row['wins'],row['hours'],row['leader'],*[round(row[k],6)for k in ('net','omit_sale','omit_coin')])
    restart={q:len(sales['recent',q])for q in ('0','200')}
    assert max(restart.values())<100
    result={fee:{field:sum(1 for q in output if q['micro']==fee and q['sales']==100 and q[field]>0)
                 for field in ('net','omit_sale','omit_coin')}for fee in restart}
    pin=dict(sources={n:hashed(DIR/n)for n in ('Agreement.json','Blocks.md','blocks.py')},
             output=keep(DIR/'Windows.csv',table(output),save),restart=restart,positive=result)
    print(result,keep(DIR/'Window-check.json',pack(pin),save))
if __name__=='__main__':execute(*sys.argv[1:])
