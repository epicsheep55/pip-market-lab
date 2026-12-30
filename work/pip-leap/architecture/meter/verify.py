"""Check saved, non-personal totals. Standard Python, no network or app imports."""
from pathlib import Path
from hashlib import sha256
import json, math, re
ROOT = Path(__file__).resolve().parent
RELEASE = 'c3828c200831b3bb004cf6b696b9d9c24e351b41153ee65ac00252d08a05b0a8'
PLAN = '37ffd047d06b0fad199296a5b25d0b3ae8e1540c7d02b397bdf3aa4734b925cb'
FROZEN = 'df214fd881ed634e6ee317eb3ed9580133f3efc532fd52d73bd04b89943de0ef'
BASE = '002c933e816d79ff27a7246b50753d0c1f18d02066b6e9f2201a2f537188e14c'
SEQUENCE = '1d91344bef31df1199211c983fbb77da0ee85fbcfd6bf2b75c8ed53d17b2baa5'
START = 1798398000
HOURS = (1,3,6)
CORE = set('n cycles tokens all_missing'.split())
DETAIL = set('incomplete_fresh present_but_old reported fresh fields missing oversized invalid rug_yes macro_yes both_risks full price_pair blocked chart'.split())

def need(ok, why='invalid evidence'):
    if not ok:
        raise ValueError(why)

def raw(path):
    need(path.resolve()==path and path.is_file() and not path.is_symlink() and path.stat().st_size<=1000000)
    return path.read_bytes()

def sha(b):
    return sha256(b).hexdigest()

def unique(items):
    out={}
    for k,v in items:
        need(k not in out,'duplicate key')
        out[k]=v
    return out

def invalid(_):
    raise ValueError('non-finite number')

def read(b):
    return json.loads(b,object_pairs_hook=unique,parse_constant=invalid)

def dump(o):
    return json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False).encode()

def finite(x):
    return type(x) in (int,float) and math.isfinite(x)

def integer(x):
    return type(x) is int and 0<=x<=10000000

def counters(z):
    need(type(z) is dict and CORE<=set(z)<=CORE|DETAIL)
    n=z['n']
    need(all(integer(v) and v<=n for v in z.values()))
    need((n==0 or DETAIL<=set(z) and z['cycles']>0 and z['tokens']>0))
    out=dict.fromkeys(CORE|DETAIL,0)
    out.update(z)
    need(out['all_missing']<=min(out['cycles'],out['missing']))
    need(out['cycles']-out['all_missing']<=out['reported'])
    partitions(out)
    return out

def partitions(out):
    n=out['n']
    need(integer(n) and all(integer(out[k]) and out[k]<=n for k in DETAIL),'invalid residual')
    need(out['reported']+out['missing']==n,'report partition')
    need(out['fresh']+out['present_but_old']==out['reported'],'freshness partition')
    need(out['fields']+out['incomplete_fresh']==out['fresh'],'field partition')
    need(out['both_risks']<=min(out['macro_yes'],out['rug_yes']))
    need(out['macro_yes']+out['rug_yes']-out['both_risks']<=n)
    need(out['price_pair']<=out['full'])

def difference(big,small):
    result={k:big[k]-small[k] for k in DETAIL|{'n'}}
    partitions(result)
    return result

def summary(z):
    n=z['n']
    if not n:
        return 'unseen'
    if z['fields']==n:
        return 'complete'
    if z['fields']:
        return 'partial'
    if z['reported']:
        return 'incomplete'
    return 'missing'

def check(files):
    need(sha(files['Installed.md'])==PLAN and sha(files['pre-repair.json'])==BASE and sha(files['sequence.json'])==SEQUENCE)
    stamp=read(files['Install.json'])
    need(set(stamp)=={'target','at','at_check','tests','installed_tests','watch','account_unchanged','files','report'})
    need(stamp['target']==RELEASE and stamp['files']==329 and stamp['tests']==2171 and stamp['installed_tests']==918)
    need(stamp['watch'] is True and stamp['account_unchanged'] is True and stamp['report'] is True)
    need(all(finite(stamp[k]) for k in ['at','at_check']) and 1798388040<stamp['at']<=stamp['at_check']<START)
    rows=[]
    previous={}
    for h in HOURS:
        f=f'after-{h}.json'
        if f not in files:
            previous[str(h)]=None
            continue
        x=read(files[f])
        need(set(x)=={'h','pin','at','start','end','previous','issues','max_gap','complete','whole','pool'})
        need(type(x['h']) is int and x['h']==h and x['pin']==FROZEN and x['start']==START and x['end']==START+h*3600)
        need(x['at']==stamp['at_check'] and x['previous']==previous,'release chain')
        need(type(x['complete']) is bool and finite(x['max_gap']) and 0<=x['max_gap']<=h*3600)
        need(type(x['issues']) is dict and all(re.fullmatch('[a-z_]{1,45}',k) and integer(v) for k,v in x['issues'].items()))
        whole=counters(x['whole'])
        pool=counters(x['pool'])
        need(pool['tokens']<=1 and pool['tokens']==int(pool['n']>0),'unexpected affected token count')
        need(all(pool[k]<=whole[k] for k in whole if k!='all_missing'),'not a subset')
        difference(whole,pool)
        if x['complete']:
            need(x['max_gap']<=180 and whole['n']>0 and x['issues']==dict(candidate_records=whole['n']))
        if rows:
            last=rows[-1]
            difference(difference(whole,last['whole']),difference(pool,last['pool']))
            for src,z in [('whole',whole),('pool',pool)]:
                need(all(z[k]>=last[src][k] for k in z if k!='all_missing'),'cumulative count decreased')
        rows.append(dict(h=h,end=x['end'],whole=whole,pool=pool,complete=x['complete'],gap=x['max_gap'],state=summary(pool)))
        previous[str(h)]=sha(files[f])
    need(rows and set(files)=={'Install.json','Installed.md','pre-repair.json','sequence.json','Guide.md','verify.py'}|{f"after-{r['h']}.json" for r in rows})
    return dict(install=stamp,original=read(files['pre-repair.json'])[-1],sequence=read(files['sequence.json']),rows=rows,start=START)

SUPPLEMENT='1bb25bf54f77b5b5e5051283f66fa79ae96b2263d4841d236fc1afcefd19470f'
MAIN_FILE='b7c33142735078f8f1ac0b483abbfda1398b13488c6fa54d77cc89b0742cfb5e'
CATEGORIES=('fresh','late','absent')
def rate_checks(agg,x,t):
    need(type(x)is dict and set(x)=={'table','gaps','bins','together','with_chart'})
    table=x['table']
    need(type(table)is dict and set(table)==set(CATEGORIES))
    for bag,n in [(x['gaps'],6),(x['bins'],4*t)]+[(table[k],7)for k in CATEGORIES]:
        need(type(bag)is list and len(bag)==n and all(integer(v) and v<=agg['n']for v in bag))
    need(sum(x['bins'])==agg['n'])
    need([sum(table[k]) for k in CATEGORIES]==[agg['fresh'],agg['present_but_old'],agg['missing']])
    need(table['fresh'][6]==agg['fields'])
    levels=[sum(table[k][j]for k in CATEGORIES)for j in range(7)]
    need(sum(x['gaps'])==sum((6-j)*v for j,v in enumerate(levels)))
    # A field can be absent at most once on a given review. Check that
    # even the k fields with the most gaps fit the observed count histogram.
    gaps=sorted(x['gaps'],reverse=True)
    for k in range(1,7):
        need(sum(gaps[:k])<=sum(min(k,6-j)*v for j,v in enumerate(levels)))
    b=x['together'];w=x['with_chart']
    need(integer(w)and integer(b)and 0<=w<=b<=min(agg['fields'],agg['both_risks'],agg['price_pair']))
    need(b>=max(0,agg['fields']+agg['both_risks']+agg['price_pair']-2*agg['n']))
    need(max(0,b+agg['chart']-agg['n'])<=w<=min(b,agg['chart']))
def relative(x,y):
    def less(a,b):return [v-w for v,w in zip(a,b)]
    result={k:x[k]-y[k]for k in ('together','with_chart')}
    result['table']={z:less(x['table'][z],y['table'][z])for z in CATEGORIES}
    result['gaps']=less(x['gaps'],y['gaps'])
    r=len(y['bins'])
    if len(x['bins'])>r:
        need(x['bins'][:r]==y['bins'])
        result['bins']=x['bins'][r:]
    else:
        need(len(x['bins'])==r)
        result['bins']=less(x['bins'],y['bins'])
    return result
def extended(files):
    clean=dict(files)
    need(sha(clean.pop('Availability.json'))==SUPPLEMENT)
    plan=read(files['Availability.json'])
    need(plan['at']<START)
    keys={k:sha(clean.pop(k))for k in ('Evidence.md','field_set.py')}
    need(plan['terms']==dict(primary=FROZEN,source=MAIN_FILE,files=keys,start=START,version=RELEASE,hours=list(HOURS)))
    extra={h:clean.pop(f'fields-{h}.json') for h in HOURS if f'fields-{h}.json' in clean}
    model=check(clean)
    periods={a['h']:a for a in model['rows']}
    need(set(extra)==set(periods))
    prior={}
    previous=None
    for h in HOURS:
        if h not in extra:
            prior[str(h)]=None
            continue
        info=periods[h]
        v=read(extra[h])
        need(set(v)=={'h','method','original','prior','whole','pool'} and type(v['h'])is int and v['h']==h)
        need(v['method']==SUPPLEMENT and v['prior']==prior and v['original']==sha(files[f'after-{h}.json']))
        q={k:v[k] for k in ('whole','pool')}
        for k,x in q.items():rate_checks(info[k],x,h)
        if info['complete']:
            need(min(q['whole']['bins'])>=5,'empty or sparse quarter in complete period')
        rate_checks(difference(info['whole'],info['pool']),relative(q['whole'],q['pool']),h)
        if previous:
            n=h-previous['h']
            parts={k:relative(q[k],previous['extra'][k]) for k in q}
            base={k:difference(info[k],previous[k]) for k in q}
            for k in parts:rate_checks(base[k],parts[k],n)
            rate_checks(difference(base['whole'],base['pool']),relative(parts['whole'],parts['pool']),n)
        info['extra']=q
        prior[str(h)]=sha(extra[h])
        previous=info
    return model

CHAIN='977ce45a3bf9b36b18a0731daac371bb7e11b33cad440a929bfc905a470e632e'
def prove(files):
    src=dict(files)
    meta=src.pop('Consistency.json')
    need(sha(meta)==CHAIN)
    doc=read(meta)
    need(doc['at']<START and doc['method']['start']==START and doc['method']['supplement']==SUPPLEMENT)
    need(doc['method']['script']==sha(src.pop('field_chain.py')))
    closures={i:read(src.pop(f'identical-{i}.json')) for i in HOURS if f'identical-{i}.json'in src}
    model=extended(src)
    rounds={r['h']:r for r in model['rows']}
    need(set(closures)==set(rounds))
    seen={}
    for i,obj in closures.items():
        need(set(obj)=={'h','method','windows'} and type(obj['h'])is int and obj['h']==i and obj['method']==CHAIN)
        a=obj['windows'][str(i)]
        need(set(a)=={'release','fingerprint','n'} and integer(a['n']) and a['n']==rounds[i]['whole']['n'])
        need(a['release']==sha(src[f'fields-{i}.json']) and re.fullmatch('[a-f0-9]{64}',a['fingerprint']))
        seen[str(i)]=a
        need(dump(obj['windows'])==dump(seen),'previous period changed')
        rounds[i]['matched']=len(seen)-1
    return model

def members(sums):
    # Admit only complete published groups. The two underscore-bearing
    # source files are inspected as bytes and never loaded as modules.
    need(type(sums) is dict and all(type(k) is str and type(v) is str
         and re.fullmatch('[0-9a-f]{64}',v) for k,v in sums.items()),'invalid hash table')
    names={'Availability.json','Consistency.json','Evidence.md','Guide.md','Install.json',
           'Installed.md','pre-repair.json','sequence.json','verify.py','field_set.py','field_chain.py'}
    for h in HOURS:
        names.update(f'{prefix}-{h}.json' for prefix in ('after','fields','identical'))
        if set(sums)==names:
            return h
    raise ValueError('file list does not match a complete reader release')

def replay():
    sums=read(raw(ROOT/'Hashes.json'))
    members(sums)
    files={k:raw(ROOT/k) for k in sums}
    need(sums=={k:sha(v) for k,v in files.items()},'file mismatch')
    model=prove(files)
    print('Checked release and aggregate totals. Each row starts at the same time.')
    for r in model['rows']:
        z=r['pool']
        print(r['h'],'hours. Previously affected pool',z['n'],'reviews,',z['fields'],'fresh complete reports,',z['price_pair'],'two-way prices. Interval coverage complete',r['complete'])
if __name__=='__main__':
    replay()
