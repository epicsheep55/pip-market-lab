"""Fixed exploratory breadth test, no web access."""
from statistics import median
import sys
from pathlib import Path
import math
import json
from zipfile import ZipFile
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from model import (HERE, COST, JAN, INIT, PORTS, read_archive, choices, parse, spend, initial, 
                   grow, account, net, sha, dump, now)

def columns(bm_high,op_high):
    return tuple(i for i in range(32) if (i%16>=8)==bm_high and (i%4>=2)==op_high)

BASKETS={'narrow':PORTS['value'], 'broad':columns(True,True),
         'expensive':columns(False,True), 'weak':columns(True,False), 'bothlow':columns(False,False),
         'mix':PORTS['mix']}
ACTIONS=['narrow','broad','mix']

def company_counts(path):
    with ZipFile(path) as z:
        lines=z.read(z.namelist()[0]).decode('latin1').splitlines()
    counts=parse(lines,'Number of Firms in Portfolios',True)
    def stats(x):
        return dict(minimum=min(x),median=median(x),maximum=max(x),lt5=sum(v<5 for v in x),lt10=sum(v<10 for v in x))
    def record(table,idx):
        small=[sum(r[i] for i in idx if i<16) for r in table]
        big=[sum(r[i] for i in idx if i>=16) for r in table]
        floor_on_max=[.5/min(a,b) for a,b in zip(small,big,strict=True)]
        return dict(n=len(table), small=stats(small),big=stats(big),total=stats([a+b for a,b in zip(small,big,strict=True)]),
           median_largest_lower_bound=median(floor_on_max),max_largest_lower_bound=max(floor_on_max))
    return {f'{era}/{name}':record(rows,indices) for name,indices in BASKETS.items()
            for era,rows in [('all',counts),('matched',counts[JAN[2016]:JAN[2016]+126])]}

def returns(block,name):
    idx=BASKETS[name]
    return [sum(row[i] for i in idx)/len(idx) for row in block]

def cross(first,second,same,cost):
    saved=grow(first,cost)[0][-1]
    begin=saved if same else saved*initial(cost)/INIT
    result=spend(begin,net(second,cost),len(first))
    return dict(paid=result['paid'],end=result['end'],full=result['full'],
                joint=result['floor'] and result['end']>=saved,
                profit=result['profit']-(saved-begin),below=result['below'])

def summarize(data,cost,era):
    years,_=choices(data,180,era)
    if not years:
        raise ValueError('No sample')
    paths={name:[returns(data[JAN[y]:JAN[y]+180],name) for y in years] for name in BASKETS}
    values={name:[grow(p,cost)[0][-1] for p in group] for name,group in paths.items()}
    lead=values['broad']
    interaction=[math.log(v/w)-math.log(g/l) for v,w,g,l in zip(
        lead,values['weak'],values['expensive'],values['bothlow'],strict=True)]
    wins=lambda comp: sum(a>b for a,b in zip(lead,values[comp],strict=True))
    candidate=[account(p,cost,120) for p in paths['broad']]
    matched=data[JAN[2016]:JAN[2016]+126]
    if None in matched:
        raise ValueError('Missing matched dates')
    report=dict(n=len(years),median=median(lead),ahead_growth=wins('expensive'),ahead_mix=wins('mix'),
        ahead_narrow=wins('narrow'),full=sum(a['full'] for a in candidate),joint=sum(a['joint'] for a in candidate),
        matched=grow(returns(matched,'broad'),cost)[0][-1],interaction_positive=sum(i>0 for i in interaction),
        interaction_median=median(interaction),median_capacity=median(a['capacity'] for a in candidate),
        best_year_full=sum(a['best_year_full'] for a in candidate),best_year_joint=sum(a['best_year_joint'] for a in candidate))
    details={}
    for name,group in paths.items():
        details[name]=dict(median_end=median(values[name]), median_saved=median(grow(p[:120],cost)[0][-1] for p in group),
              median_fresh_final60=median(grow(p[120:],cost)[0][-1] for p in group),
              worst_decline=max(grow(p,cost)[1] for p in group),
              matched=grow(returns(matched,name),cost)[0][-1])
    crossover={}
    for a in ACTIONS:
        for b in ACTIONS:
            pairs=[cross(f[:120],s[120:],a==b,cost) for f,s in zip(paths[a],paths[b],strict=True)]
            summary={k:sum(t[k] for t in pairs) for k in ['full','joint','below']}
            summary.update({f'median_{k}':median(t[k] for t in pairs) for k in ['paid','end','profit']})
            crossover[f'{a}/{b}']=summary
    if crossover['broad/broad']['joint']!=report['joint']:
        raise ArithmeticError('No-switch control')
    report['passes']=report['joint']*2>=len(years) and all(
        wins(c)*2>len(years) and median(lead)>median(values[c]) for c in ('expensive','mix'))
    return dict(**report,detail=details,crossover=crossover)

def tests():
    assert BASKETS['broad']==(10,11,14,15,26,27,30,31)
    assert sorted(i for nm in ['broad','expensive','weak','bothlow'] for i in BASKETS[nm])==list(range(32))
    # A switch immediately before spending can disable a borderline payment.
    flat=[44020/initial('base')/(1-COST['base'][1])-1]
    assert cross(flat,[0],True,'base')['paid']==1
    assert cross(flat,[0],False,'base')['paid']==0
    assert cross(flat,[0],False,'base')['profit']<cross(flat,[0],True,'base')['profit']
    print('Breadth controls passed')

def main(path,write):
    for filename in ['breadth/Protocol.json','breadth/Code.json']:
        for f,val in json.loads((HERE/filename).read_bytes())['files'].items():
            if sha(HERE/f)!=val:
                raise ValueError('Source changed '+f)
    data,coverage=read_archive(path)
    if coverage['invalid_months']:
        raise ValueError('Withhold')
    counts=company_counts(path)
    results={f'{era}/{cost}':summarize(data,cost,era) for era in ['all','later'] for cost in COST}
    for name,result in [('breadth/Counts.json',counts),('breadth/Result.json',results)]:
        if write:
            dump(name,result)
        elif result!=json.loads((HERE/name).read_bytes()):
            raise ArithmeticError('Replay mismatch')
    if write:
        dump('breadth/Evidence.json',dict(utc=now(),files={f:sha(HERE/f) for f in ['breadth/Code.json','breadth/Counts.json','breadth/Result.json']}))
    print('Verified breadth data')

if __name__=='__main__':
    tests()
    if len(sys.argv)>1:
        main(sys.argv[1],sys.argv[2:]==['--write'])
