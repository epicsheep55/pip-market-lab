"""Read sealed tape, join by explicit cycle and market. All metrics are counts."""
from tape import *
from collections import Counter,defaultdict
from itertools import groupby
def load(expected):
    check(digest(D/'ledger-lock.json')==expected)
    doc=json.loads((D/'ledger-lock.json').read_bytes())
    data=D/'matched.ndjson.gz'
    check(digest(data)==doc['ledger'])
    check(digest(D/'sequence2-lock.json')==doc['source'])
    check(digest(D/'seq_metrics2.py')==json.loads((D/'sequence2-lock.json').read_bytes())['seq_metrics2.py'])
    with gzip.open(data,'rb')as f:
        pairs=[json.loads(x)for x in f]
    check(len(pairs)==doc['rows']==2880)
    check(all(120*x['world']+x['cycle']==j+1 for j,x in enumerate(pairs)))
    with gzip.open(D/'worlds.ndjson.gz','rb')as f:
        for x,line in zip(pairs,f,strict=True):
            r=json.loads(line)
            check((r['world'],r['cycle'])==(x['world'],x['cycle']))
            offers={o['i']:o for o in r['offers']}
            for arm in ('base','preview'):
                for slot in x[arm]['slots']:
                    o=offers[slot['i']]
                    slot.update(issuer=o['issuer'],venue=o['venue'])
    return pairs
FLAGS=('hint','eligible','supported','strict')
def one(pairs,arm):
    y=Counter()
    distinct=defaultdict(set)
    for x in pairs:
        a=x[arm]
        check(len(a['slots'])==len(a['hints'])==len(a['original_hints'])==3-a['idle'])
        check(a['nominal']==3 and 0<=a['idle']<=2)
        y['cycles']+=1
        y['nominal']+=3
        y['vacancies']+=a['idle']
        y['short_scans']+=a['idle']>0
        y['venue_sum']+=a['venues']
        y['deferred']+=a['deferred']
        y['cleared_identities']+=a['removed']
        y['original_hints']+=sum(a['original_hints'])
        y['substitutions']+=a['rank']is not None
        if a['rank']:y['rank_'+str(a['rank'])]+=1
        y['retry_'+a['reserve']]+=1

        for s in a['slots']:
            y['attempts']+=1
            y['time_sum']+=s['lag']
            y['after90']+=s['age']>90
            y['lost_to_age']+=s['hint'] and s['age']>90
            y['warned']+=s['warning']
            y[s['venue']]+=1
            for f in ('received','same','current','written',*FLAGS):y[f]+=s[f]
            for metric in ['all','hint','current','supported','strict']:
                if metric!='all'and not s[metric]:continue
                distinct[metric+'_identities'].add((x['world'],s['identity']))
                distinct[metric+'_issuers'].add((x['world'],s['issuer']))
                distinct[metric+'_mints'].add((x['world'],s['i']))
    for k,v in distinct.items():y[k]=len(v)
    y['repeats']=y['attempts']-y['all_identities']
    check(y['nominal']==y['attempts']+y['vacancies']==3*len(pairs))
    check(y['attempts']>=y['received']>=y['current']>=y['eligible']>=y['supported']>=y['strict'])
    check(y['attempts']>=y['hint']>=y['eligible'])
    return y
def compare(pairs):
    a,b=[one(pairs,k)for k in ('base','preview')]
    c=Counter()
    for x in pairs:
        left,right=x['base'],x['preview']
        u,v=[{s['i']:s for s in side['slots']}for side in (left,right)]
        both=set(u)&set(v)
        check(all(u[i]['identity']==v[i]['identity'] for i in both))
        c['changed_sets']+=u.keys()!=v.keys()
        c['extra_attempts']+=max(0,len(v)-len(u))
        c['fewer_attempts']+=max(0,len(u)-len(v))
        c['extra_cycles']+=len(v)>len(u)
        c['fewer_cycles']+=len(v)<len(u)
        c['changed_order']+=left['after']!=right['after']
        c['changed_initial']+=left['before']!=right['before']
        c['entering']+=len(v)-len(both)
        c['leaving']+=len(u)-len(both)
        c['shared']+=len(both)
        c['changed_warnings']+=left['warnings']!=right['warnings']

        for name in (*FLAGS,'venues','received','current'):
            def total(k,a):return a['venues']if name=='venues'else sum(s[name]for s in k.values())
            d=total(v,right)-total(u,left)
            c[name+'_more']+=d>0
            c[name+'_less']+=d<0
            c[name+'_identical_count']+=d==0
            if name=='venues':continue
            c[name+'_in']+=sum(v[i][name]for i in v if i not in both)
            c[name+'_out']+=sum(u[i][name]for i in u if i not in both)
            c[name+'_common_gain']+=sum(v[i][name]and not u[i][name]for i in both)
            c[name+'_common_loss']+=sum(u[i][name]and not v[i][name]for i in both)
            if name in FLAGS:
                for i in both:
                    if v[i][name]!=u[i][name]:
                        check(v[i]['warning']!=u[i]['warning']or
                            ((i in left['warnings'])!=(i in right['warnings'])))
    delta=b.copy()
    delta.subtract(a)
    check(c['entering']+c['shared']==b['attempts'])
    check(c['leaving']+c['shared']==a['attempts'])
    check(c['extra_attempts']-c['fewer_attempts']==delta['attempts'])
    for name in (*FLAGS,'received','current'):
        check(delta[name]==c[name+'_in']-c[name+'_out']+c[name+'_common_gain']-c[name+'_common_loss'])
    return dict(base=a,preview=b,delta=delta,paired=c)
def evaluate(expected):
    pairs=load(expected)
    result=dict(ledger=expected,overall=compare(pairs),worlds=[],halves=[])
    for world,rows in groupby(pairs,key=lambda x:x['world']):
        rows=list(rows)
        check(len(rows)==120)
        result['worlds'].append(dict(world=world,**compare(rows)))
        for h in range(2):
            result['halves'].append(dict(world=world,half=h,**compare(rows[h*60:(h+1)*60])))
    for k in ('worlds','halves'):
        for name in ('hint','supported','strict','received','venue_sum','attempts'):
            check(sum(r['delta'][name]for r in result[k])==result['overall']['delta'][name])

    out=D/'sequence-results.json'
    fixed(out,body(result))
    print(digest(out))
    for k in ('attempts','received','current','written','original_hints','hint','supported','strict','venue_sum','all_identities','all_issuers','supported_issuers','time_sum','retry_reserved','retry_unlisted','substitutions'):
        a,b=[result['overall'][t][k]for t in ('base','preview')]
        print(k,a,b,b-a,'world/half down',*(sum(x['delta'][k]<0 for x in result[t]) for t in ('worlds','halves')))
if __name__=='__main__':evaluate(sys.argv[1])
