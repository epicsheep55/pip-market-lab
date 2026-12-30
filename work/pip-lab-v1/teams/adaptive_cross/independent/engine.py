"""Independent predeclared cross-market calculations. Local research only."""
import csv
from datetime import datetime, timezone
import io
import json
import sys
from history import HOME, COINS, SYMBOLS, load, digest, require
from ledger import INITIAL, ZERO, D, replay


ADVISERS = ('SPY','QQQ','AI','Mix','Trend','Relative')
PRINCIPAL = ADVISERS + ('Equal','Adaptive','Matched','Cash')
STRIP = {k:(k,) for k in SYMBOLS} | {'Coins':COINS,'Companies':('NVDA','GOOGL')}
CODE = ('engine.py','history.py','ledger.py','../Plan.md','../Sources.json')


def expected_hashes():
    return {k:digest((HOME/k).read_bytes()) for k in CODE}


def write(name, content):
    path = HOME/name
    if path.exists():
        require(path.read_bytes()==content, 'Previous evidence differs ' + name)
    else:
        path.write_bytes(content)
    return digest(content)


def obj(name, value):
    return write(name,(json.dumps(value,indent=2,sort_keys=True)+'\n').encode('ascii'))


def table(name, rows):
    if not rows:
        return None
    stream = io.StringIO()
    writer = csv.DictWriter(stream, list(rows[0]), lineterminator='\n')
    writer.writeheader()
    for row in rows:
        writer.writerow({k: (format(v,'.18f') if k in SYMBOLS or k=='max_drawdown' else format(v,'.10f'))
                         if isinstance(v,D) else v for k,v in row.items()})
    return write(name,stream.getvalue().encode('ascii'))


def baseline(market, i):
    current, old = [market.close[market.ends[idx]] for idx in (i-1,i-2)]
    up = {k:int(current[k]>old[k]) for k in SYMBOLS}
    ahead = {k:int(up[k] and current[k]*old['SPY']>current['SPY']*old[k]) for k in SYMBOLS}
    return {
        'SPY': [10,0,0,0,0,0],
        'QQQ': [0,10,0,0,0,0],
        'AI': [8,0,1,1,0,0],
        'Mix': [8,0,0,0,1,1],
        'Trend': [6*up['SPY'],2*up['QQQ'],0,0,up['BTC'],up['ETH']],
        'Relative': [0,6*up['QQQ'],ahead['NVDA'],ahead['GOOGL'],ahead['BTC'],ahead['ETH']],
    }


def fractions(points, scale):
    return {k:D(n)/scale for k,n in zip(SYMBOLS,points,strict=True)}


def top_two(values, m):
    scores = {k:(v[m]-v[m-6])/v[m-6] for k,v in values.items()}
    order = sorted(ADVISERS,key=lambda k:-scores[k])
    return [k for k in order[:2] if scores[k]>0],scores


def make_targets(market, cost):
    views = [baseline(market,m) for m in range(78)]
    weights = {k:[fractions(v[k],10) for v in views] for k in ADVISERS}
    observations = {}
    for k in ADVISERS:
        rows,_ = replay(market,weights[k],0,78,cost=='Stress',False)
        observations[k] = [INITIAL]+[row['liquid'] for row in rows]
    for k in ('Equal','Adaptive','Matched','Cash'):
        weights[k] = []
    scores_log = []
    for m, v in enumerate(views):
        points = list(map(sum,zip(*v.values(),strict=True)))
        equal = fractions(points,60)
        weights['Equal'].append(equal)
        weights['Cash'].append(dict.fromkeys(SYMBOLS,ZERO))
        if m < 6:
            competitive = equal
            funded = 2
        else:
            picked,scores = top_two(observations,m)
            funded = len(picked)
            competitive = fractions([sum(v[p][j] for p in picked) for j in range(6)],20)
            scores_log.append(dict(cost=cost, month=str(market.ends[m])[:7],
                                   funded=funded,choices=' '.join(picked),**scores))
        weights['Adaptive'].append(competitive)
        weights['Matched'].append(fractions([n*funded for n in points],120))
    for chosen in ('Adaptive','Equal'):
        for label,omit in STRIP.items():
            weights[chosen+'_no_'+label]=[
                {k:ZERO if k in omit else n for k,n in monthly.items()} for monthly in weights[chosen]]
    return weights,scores_log


def run():
    require(sys.version_info[:2]==(3,12),'Use Python 3.12')
    require(json.loads((HOME/'Seal.json').read_text())['files']==expected_hashes(),'Code or design changed')
    market,pins=load()
    declared = json.loads((HOME.parent/'Sources.json').read_text())['inputs']
    require({'../../'+k:v for k,v in pins.items()}==declared,'Source disagreement')
    paths={'Long':(0,78),'Early':(0,48),'Late':(48,78)} | {
        str(market.ends[i])[:7]:(i,i+12) for i in range(67)}
    targets,accounts,monthly,scores,problems=[],[],[],[],[]
    for cost in ('Base','Stress'):
        menu,seen=make_targets(market,cost)
        scores.extend(seen)
        for policy, weights in menu.items():
            for i, row in enumerate(weights):
                targets.append(dict(cost=cost,month=str(market.ends[i])[:7],policy=policy,**row))
            for span,(start,stop) in paths.items():
                if policy not in PRINCIPAL and span!='Long':
                    continue
                for mode in ('Keep','Draw'):
                    key=dict(span=span,policy=policy,cost=cost,mode=mode)
                    try:
                        rows,summary=replay(market,weights,start,stop,cost=='Stress',mode=='Draw')
                    except ValueError as exc:
                        problems.append(key|dict(reason=str(exc)))
                        continue
                    accounts.append(key|summary)
                    monthly.extend(key|r for r in rows)
    outputs={name+'.csv':table(name+'.csv',rows) for name,rows in
             [('Targets',targets),('Accounts',accounts),('Months',monthly),('Scores',scores)]}
    require(len(accounts)+len(problems)==2864 and len(targets)==4056 and len(scores)==144, 'Coverage')
    require(problems or len(monthly)==43392, 'Missing monthly marks')
    result={'source':pins,'code':expected_hashes(),'output':outputs,'targets':len(targets),
            'accounts':len(accounts),'failed':problems,'months':len(monthly),
            'daily_marks':sum(a['daily_marks'] for a in accounts),
            'refusals':sum(a['refused'] for a in accounts)}
    obj('Reconstruction.json',result)
    print(json.dumps({k:result[k] for k in ('accounts','months','daily_marks','targets','refusals')}))
    print('withheld',len(problems),problems[:3])


if __name__=='__main__':
    if sys.argv[1:]==['--seal']:
        obj('Seal.json',dict(files=expected_hashes(),utc=datetime.now(timezone.utc).isoformat()))
    else:
        run()
