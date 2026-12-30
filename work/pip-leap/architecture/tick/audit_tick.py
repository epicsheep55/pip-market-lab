"""Join only explicit, released and hashed observations to the independent reference."""
from summary_tick import *
BASE2=DIR.parents[1]/'director'
def refhashes():
    keys=local.uns((BASE2/'tick-verifier-digests.json').read_bytes())
    for k in ('stage_tick.py','study_tick.py','reachable_votes.py','test_stage_tick.py','test_study_tick.py'):
        check(digest((BASE2/k).read_bytes())==keys[k],k)
    return keys
def release(z):
    refhashes()
    sys.path.insert(0,str(BASE2))
    from stage_tick import stage
    hashed=dict(z['source'])
    def fetch(k,i):
        p=name(k,i)
        check(p.name in hashed and p.resolve()==p,'outside release')
        if hashed[p.name]is None:
            check(not p.exists());return None
        raw=p.read_bytes()
        check(digest(raw)==hashed[p.name])
        return raw
    out=stage(z['n'],LOCK,fetch)
    for k,h in out['inputs'].items():check(hashed[k+'.json.gz']==h)
    return out

def audit(z,other):
    import study_tick as ind
    seen=Counter();errs=Counter();examples=[];norms=Counter()
    def compare(field,v,w,entry=None):
        seen[field]+=1
        if v==w:return
        if type(v)in (float,int)and type(w)in (float,int)and abs(v-w)<1e-9:return
        errs[field]+=1
        if len(examples)<16:
            examples.append([field,(entry['slot'],entry['symbol'])if entry else None,str(v)[:109],str(w)[:109]])
    compare('count',z['n'],len(other['frames']))
    keys={}
    normalized=[]
    for f in other['frames']:
        q=[]
        for row in f['rows']:
            if row['team']not in panel._RULES:
                check(row['cohort']=='unready'and row['reason']=='tracking only')
                norms['tracking only']+=1;continue
            q.append(row)
            k=(row['slot'],row['symbol']);check(k not in keys)
            keys[k]=row
        normalized.append(dict(f,rows=q))
    data=aggregate(z)
    for r in z['rows']:
        k=r['slot'],r['symbol']
        compare('match',k in keys,True,r)
        if k not in keys:continue
        a=keys.pop(k)
        for name0 in ['team','symbol','base','decision','at','ask','minimum']:
            compare(name0,r.get(name0),a.get(name0),r)
        compare('group',{'flags':'flag','nines':'nine','other':'other','incomplete':'unready'}[score(r)],a['cohort'],r)
        compare('mask',r.get('mask'),a.get('mask'),r)
        compare('yes',r.get('yes'),a.get('yes'),r)
        if r.get('excluded')=='already_observed'and 'results'in a:
            # Main study disallows altering a last trade already in the local feed.
            norms['prior observation at same market timestamp']+=1
            check(r['same_stamp'])
            for f in ['results','inbook','combinations']:a.pop(f,None)
            a['reason']='already_observed'
        compare('testable',r['eligible'],'results'in a,r)
        if r['eligible']and 'results'in a:
            b=r['case']
            compare('support',b['in_book'],a['inbook'],r)
            compare('compatible',b['modes'],a['combinations'],r)
            for method,alt in zip(METHODS,ind.SCENARIOS):
                aa=a['results'][alt];bb=b[method]
                compare('variant',sorted(map(tuple,bb['paths'])),sorted(map(tuple,aa['votes'])),r)
                compare('switch',status(r,method),aa['state'],r)
                compare('moves',bb['changed'],aa['moved'],r)
                compare('max_changes',bb['changes_max'],aa['max_changed'],r)
        left=r.get('later');right=a.get('mark')
        compare('coverage',bool(left),bool(right),r)
        if left and right:
            compare('receipt',left['received'],right['receipt'],r)
            compare('market_time',left['at'],right['stamp'],r)
            compare('bid',left['bid'],right['bid'],r)
            for f in ('net','gross'):compare(f,left[f],right[f]*100,r)
    compare('unmatched',len(keys),0)
    ref=ind.aggregate(normalized)
    compare('complete',data['complete'],ref['complete'])
    compare('rows',data['rows'],ref['selected'])
    compare('veto',data['vetoed'],ref['vetoed'])
    def summaries(s,v):
        for k in ['total','supported','resolved','changed','fraction','lower','upper','times','assets','symbols',
                'equal_time','any_vote_change_min','any_vote_change_max']:compare('summary:'+k,s[k],v[k])
        for k in FIELDS:compare('states',s['states'][k],v['states'].get(k,0))
        for slot,values in s['by_slot'].items():
            comp=v['by_slot'][int(slot)]
            for k in ['total','supported','resolved','changed','fraction','lower','upper']:compare('slots',values[k],comp[k])
    for cohort in data['cohorts']:
        for x,y in zip(METHODS,ind.SCENARIOS):
            summaries(data['cohorts'][cohort][x],ref['cohorts'][cohort][y])
    summaries(data['strict'],ref['strict_disagreement'])
    for c in ['flags','nines']:
        for bucket,t in ref['marks'][c].items():
            s=data['price'][c][bucket]
            for k,h in [('count','count'),('missing','missing'),('reported','paired'),('above_minimum_budget','above'),
                        ('unknown_minimum','no_minimum'),('times','starts')]:
                compare('outcomes',t[k],s[h])
            for k in ['gross','net']:
                v=t[k]['equal_time_mean']
                compare('positive',s[k+'_positive'],t[k]['positive'])
                compare('time-average',s[k],v*100 if v is not None else None)
    return dict(tested=sum(seen.values()),errors=dict(errs),fields=dict(seen),examples=examples,normalizations=dict(norms),
            study=z['code'],other_sources=refhashes(),reference_inputs=len(other['inputs']))

def save_audit(n):
    z,h=read_result(n)
    y=audit(z,release(z))
    print(y['tested'],y['normalizations'],y['errors'],y['examples'][:3])
    check(not y['errors'],'differences')
    out=y|dict(raw_sha256=h,slots=n,audit=digest(Path(__file__).read_bytes()))
    retain(RESULTS/f'Agreement-{n:02d}.json',J(out))
def test():
    from test_schedule import fixture
    from tempfile import TemporaryDirectory
    import observe_tick as o
    from unittest.mock import patch
    with TemporaryDirectory(prefix='synthetic-',dir=DIR)as f,patch.object(o,'ROOT',Path(f)),patch('ballot_tick.confirm',return_value='synthetic'),patch.object(time,'time',return_value=START+36*FREQ+400):
        fixture(Path(f))
        z=snapshot(6)
        report=aggregate(z);check(report['cohorts']['flags']['linked']['changed']==12)
        y=audit(z,release(z))
        print(y['tested'],y['errors'],y['examples'][:2])
        check(not y['errors'])
        z['rows'][0]['later']['bid']+=.01
        diff=audit(z,release(z));check(diff['errors']=={'bid':1})
        print('corrupt bid detected')
if __name__=='__main__':
    x=sys.argv[1]
    if x=='test':test()
    else:save_audit(int(x))
