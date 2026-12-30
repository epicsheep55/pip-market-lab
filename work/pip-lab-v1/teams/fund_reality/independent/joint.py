"""Additional reported precision test. Use 3.12 -B -I -S with manual JSON on stdin."""
from pathlib import Path
from math import log, exp, inf, prod
import datetime, hashlib, json, sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rebuild_v2 import HERE, digest, COSTS, B, P, HALF, limits, replay, cross_rates, ratio_tests

def full_bounds(bp, checks, half=HALF):
    # d[a][b] is an upper bound on cumulative log growth x[b] - x[a].
    d=[[inf]*26 for _ in range(26)]
    for j in range(26):
        d[j][j]=0.0
    obs = [(i,i+1,v) for i,v in enumerate(bp)]
    for y, values in checks.items():
        j = y-2000
        assert values[0] == bp[j-1]
        obs.extend([(j-5,j,values[1]),(j-10,j,values[2])])
    for a,b,bps in obs:
        r=1+bps/10000
        d[a][b] = min(d[a][b], (b-a)*log(r+half))
        d[b][a] = min(d[b][a], -(b-a)*log(r-half))
    # Floyd-Warshall over tiny difference-constraint matrix, detect contradictions.
    for k in range(26):
        for i in range(26):
            for j in range(26):
                d[i][j] = min(d[i][j],d[i][k]+d[k][j])
        if any(d[i][i] < -1e-11 for i in range(26)):
            return None,obs
    return d,obs

def prefix_bounds(d, c, scenario, bp):
    worst=16+bp[15:].index(min(bp[15:]))
    best=1+bp[:15].index(max(bp[:15]))
    def logs(j):
        if scenario=='bad' and 15<j<worst:
            # Up to j, omit the last chronological year and include the bad one.
            a,u,v = j-1,worst,worst-1
        elif scenario=='bestZero':
            # Subtract the best saving year's log return from every spending prefix.
            a,u,v = j,best-1,best
        else:
            return -d[j][0],d[0][j]
        # Two ways to pair the two plus and two minus terms in x_a + x_u - x_v - x_0.
        return -min(d[a][0]+d[u][v],d[a][v]+d[u][0]), min(d[0][a]+d[v][u],d[0][u]+d[v][a])
    return [[exp(s)*(1-c.drag)**j for s in logs(j)] for j in range(15,26)]

def branch_examination(bounds,c):
    # With any fixed payment path, presale z is initial dollars less discounted
    # cash demands, multiplied by growth to the current date. It increases with
    # every prefix factor while z stays positive. Branches are outer bounds.
    gross=c.remit(P)
    candidates=[((),c.entry(),c.entry())]
    for pl,ph in bounds[:-1]:
        refined=[]
        for years,lo,hi in candidates:
            assert lo>0 and 0<pl<=ph
            for k in range(13):
                floor=B+2*c.fee+k*gross if k else -inf
                next_bill=B+2*c.fee+(k+1)*gross if k<12 else inf
                if hi*ph<floor-1e-7 or lo*pl>next_bill+1e-7:
                    continue
                reserve=k*gross+c.fee if k else 0
                refined.append((years+(k,),lo-reserve/pl,hi-reserve/ph))
        candidates=refined
    assert candidates
    return {path: (lo*bounds[-1][0]-c.fee,hi*bounds[-1][1]-c.fee) for path,lo,hi in candidates}

def get_witnesses(data,bp,check):
    # Shrink input ranges for concrete interior points. All observed controls must match.
    d,obs=full_bounds(bp,check,HALF-1e-8)
    assert d
    lows=[-d[j][0] for j in range(26)]
    highs=d[0]
    points=[('low',lows),('high',highs)]
    for i in range(1,26):
        points.append(('max-from-'+str(i),[d[i][j]-d[i][0] for j in range(26)]))
        points.append(('min-to-'+str(i),[d[0][i]-d[j][i] for j in range(26)]))
    for name,x in points:
        delta=max(abs(10000*(exp((x[b]-x[a])/(b-a))-1)-v) for a,b,v in obs)
        assert delta < .5
        yield name,[exp(x[j]-x[j-1]) for j in range(1,26)],delta

def analyze(src, initial,fx):
    bp=src['bp']
    annual=[1+r/10000 for r in bp]
    check={int(k):v for k,v in src['check'].items()}
    assert len(check)==16
    errors=ratio_tests(annual,check)
    d,obs=full_bounds(bp,check)
    if d is None:
        return {'compatible':False, 'control_count':len(obs)}
    witnesses=list(get_witnesses(annual,bp,check))
    report={'compatible':True, 'controls':len(obs), 'maxDeviationBP':max(abs(v[2]) for v in errors),
            'programPoints':len(witnesses),'trials':{},'bands':{}}
    for key,lead in initial['payment'].items():
        fee,scenario=key.split('/')
        c=COSTS[fee]
        bounds=prefix_bounds(d,c,scenario,bp)
        outer=branch_examination(bounds,c)
        assert set(outer) <= {tuple(path) for path in lead['rounding']['years']}
        seen={}
        for name,growth,delta in witnesses:
            g=growth.copy()
            if scenario=='bestZero':
                g[g[:15].index(max(g[:15]))]=1
            elif scenario=='bad':
                g.insert(15,g.pop(15+g[15:].index(min(g[15:]))))
            path=[r*(1-c.drag) for r in g]
            z0=c.entry()*prod(path[:15])
            stat=replay(z0,path[15:],c,fx if c.fxfix and scenario!='bad' else None)
            paid=tuple(stat['yearly'])
            assert paid in outer and outer[paid][0]-1e-6<=stat['last']<=outer[paid][1]+1e-6
            seen.setdefault(paid,{'example':name,'maxDeviationBP':delta, 'paid':sum(paid),
                                  'years':list(paid),'end':stat['last'],'shekels':stat.get('shekels')})
        possible = {sum(o) for o in outer}
        row = {'outerCounts':sorted(possible),'outerPaths':len(outer),
               'outerEnd':[min(q[0] for q in outer.values()),max(q[1] for q in outer.values())],
               'witnesses':list(seen.values()),'unproved':len(set(outer)-set(seen)),
               'nominalPathCompatible':tuple(lead['yearly']) in seen}
        report['trials'][key]=row
        if scenario=='history':
            # Prefix extrema in chronological order are feasible simultaneously.
            f=[limits(c.entry()*bounds[0][i],
                      [bounds[j+1][i]/bounds[j][i] for j in range(10)],c) for i in [0,1]]
            report['bands'][fee]={'savings':[c.entry()*v-c.fee for v in bounds[0]],
                                  'full':[c.entry()*v-c.fee for v in bounds[-1]],
                                  'maxMonth':[k['maxMonth'] for k in f]}
    return report

def run(raw):
    assert sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and __debug__
    locked=json.loads((HERE/'PrecisionLock.json').read_text(encoding='utf-8-sig'))
    assert locked['initial']==digest(HERE/'Rebuilt.json').upper()
    assert locked['sha256']==digest(HERE/'PrecisionPlan.md').upper()
    initial=json.loads((HERE/'Rebuilt.json').read_text())
    source=json.loads(raw)
    report={'data':hashlib.sha256(json.dumps(source,sort_keys=True).encode()).hexdigest(),
            'program':digest(Path(__file__))}
    fx=cross_rates()
    for name in ('IJS','IJR'):
        a=analyze(source[name],initial[name],fx)
        report[name]=a
        print(name, {k:v for k,v in a.items() if k not in ('trials','bands')})
        if a['compatible']:
            print('band',a['bands']['base'])
            for key,v in a['trials'].items():
                if initial[name]['payment'][key]['rounding']['paths']>1 or not v['nominalPathCompatible']:
                    print(key, v)
    (HERE/'Joint.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':
    run(sys.stdin.read())
