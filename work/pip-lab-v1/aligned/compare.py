"""PIP-56, independent timing constraint for the same pairs. Aggregates only."""
from pathlib import Path
import sys,collections,time,math,json,hashlib
D=Path(__file__).resolve().parent
E=D.parent/'edge'
REFERENCE='4ea97698754fd7d98238aee48c5e62c4cb8519c07323b824503089798b257b61'
def check(c,msg='invalid'):
    if not c:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def blob(p):
    check(p.parent in(D,E)and p==p.resolve()and p.is_file()and 0<p.stat().st_size<900_000)
    return p.read_bytes()
check(sha(blob(E/'Design.json'))==REFERENCE)
for k,h in json.loads(blob(E/'Design.json'))['design']['files'].items():
    check(sha(blob(E/k))==h)
sys.path.insert(0,str(E))
import record as o
import counts as c
sys.path.pop(0)
o.validate(REFERENCE)
r=o.review
def align(vals):
    result=dict(starts=len(vals))
    for name in c.WINDOWS:
        d={k:0 for k in ('missing','complete','late_base_only','late_end_only','late_both','aligned','won','lost','tied','strong_standard','other_standard','strong_stress','other_stress')}
        for p,q in vals:
            if p[name]is None or q[name]is None:
                d['missing']+=1;continue
            d['complete']+=1
            pre=abs(p['baseline_stamp']-q['baseline_stamp'])>30
            post=abs(p[name+'_stamp']-q[name+'_stamp'])>30
            if pre or post:
                d['late_both'if pre and post else 'late_base_only'if pre else 'late_end_only']+=1;continue
            d['aligned']+=1
            d['won'if p[name]>q[name]else'lost'if p[name]<q[name]else'tied']+=1
            for cost in c.CHARGES:
                for label,m in [('strong',p[name]),('other',q[name])]:
                    d[label+'_'+cost]+=int(c.above(m,cost))
        check(d['aligned']==d['won']+d['lost']+d['tied'])
        check(d['complete']==d['aligned']+d['late_both']+d['late_base_only']+d['late_end_only']==len(vals)-d['missing'])
        result[name]=d
    return result
def grouped(items,a,b,ref):
    observations=collections.defaultdict(list)
    for v in items:
        if a<=v['at']<b and c.eligible(v):observations[v['pool']].append(v)
    seats=collections.defaultdict(list)
    for pool,path in observations.items():
        path.sort(key=c.key)
        if len({(v['time'],c.exact(v['price']))for v in path})!=len({v['time']for v in path}):continue
        if path[0]['at']<a+3300:seats[path[0]['cycle']].append(path[0])
    pairs=[];narrow=[]
    for cycle,starts in sorted(seats.items()):
        yes=[v for v in starts if c.strong(v)]
        no=[v for v in starts if not c.strong(v)]
        if not yes or not no:continue
        u=min(yes,key=c.key);v=min(no,key=c.key)
        vals=(c.marks(u,observations[u['pool']]),c.marks(v,observations[v['pool']]))
        pairs.append(vals)
        if c.RISKS<=v['yes']:narrow.append(vals)
    check(r.enc(c.pairs(pairs))==r.enc(ref),'different original pairs')
    return dict(paired=align(pairs),other_risk_pass=align(narrow))
def build(rows,bad,a,b,summary):
    control=o.convert(rows,bad.copy(),a,b)
    check(r.enc(control)==r.enc(summary),'different original input')
    dupe=collections.Counter((v['cycle'],v['pool'][0])for v in rows)
    seen=collections.defaultdict(list);items=[]
    for v in sorted(rows,key=lambda x:(x['at'],x['cycle'])):
        if dupe[v['cycle'],v['pool'][0]]!=1:continue
        pool=v['pool']
        if a<=v['at']<b and v['market']:
            q=v['cur']
            items.append(dict(at=v['at'],cycle=v['cycle'],pool=pool,approved=v['approved'],yes=v['yes'],
                  price=q['price'],time=q['observed_at'],history=r.observe(v,seen[pool])['history_consistent']))
        seen[pool].append(v['observed'])
    out=grouped(items,a,b,summary['paired'])
    out['clean']=summary['integrity']and not summary['conflicted_pools']and not any(k not in ('other_roster','reference_or_other')for k in bad)
    return out
def half(items):
    check(len(items)==5)
    result={}
    for name in ('paired','other_risk_pass'):
        n=sum(v[name]['starts']for v in items)
        d={k:sum(v[name]['primary'][k]for v in items)for k in items[0][name]['primary']}
        checks=dict(min_n=n>=30,coverage=n>0 and d['aligned']*5>=n*4,won=d['won']*2>n,stress=d['strong_stress']*2>n,clean=all(v['clean']for v in items))
        result[name]=dict(starts=n,counts=d,checks=checks,passed=all(checks.values()))
    return result
def put(name,data):
    p=D/name
    check(p==p.resolve()and p.parent==D)
    b=r.enc(data)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(b==blob(p))
    return sha(b)
def design():
    return dict(reference=REFERENCE,files={p:sha(blob(D/p))for p in ['compare.py','test_compare.py','Plan.md']})
def main(args):
    check(sys.version_info[:2]==(3,12)and __debug__)
    path=D/'Design.json'
    if args==['freeze']:
        check(time.time()<o.BASE and not path.exists())
        print(put('Design.json',dict(at=time.time(),spec=design())))
        return
    verb,pin,*values=args
    check(sha(blob(path))==pin and r.decode(blob(path))['spec']==design())
    if verb=='joint':
        k,=values;i=int(k)
        check(k in list('0123456789'))
        a=o.STARTS[i];b=a+o.SECONDS
        check(time.time()>=b+30)
        name='block-'+k+'.json'
        check(not(D/name).exists())
        check(not(E/name).exists())
        rows,bad=r.source(a,b)
        summary=o.convert(rows,bad.copy(),a,b)
        o.validate(REFERENCE)
        h=o.place(name,dict(pin=REFERENCE,block=i,summary=summary))
        print('original',k,h,flush=True)
        print('reviews',summary['eligible'],'maximum absence',summary['max_gap_seconds'],'seconds','integrity',summary['integrity'])
        counts=build(rows,bad,a,b,summary)
        print('aligned',k,put(name,dict(key=i,parent=h,pin=pin,counts=counts)))
        for g in ('paired','other_risk_pass'):
            q=counts[g]
            print(g,q['starts'],q['primary']['complete'],q['primary']['aligned'],q['primary']['won'])
    elif verb=='report':
        check(len(values)in(5,10))
        ary=[];summaries=[]
        for k,h in enumerate(values):
            name='block-'+str(k)+'.json';content=blob(D/name);ref=blob(E/name)
            v=r.decode(content)
            check(sha(content)==h and v['key']==k and v['pin']==pin and v['parent']==sha(ref))
            ary.append(v['counts']);summaries.append(r.decode(ref)['summary'])
        halves=[half(ary[i:i+5]) for i in range(0,len(ary),5)]
        prior=[o.half(summaries[i:i+5])['all_met'] for i in range(0,len(ary),5)]
        passed=len(ary)==10 and all(prior)and all(s['passed']for h in halves for s in h.values())
        print(put('Summary-'+str(len(ary))+'.json',dict(pin=pin,hashes=values,halves=halves,original=prior,possible_follow_up=passed)),passed)
    else:raise ValueError()
if __name__=='__main__':main(sys.argv[1:])
