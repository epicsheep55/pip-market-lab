"""Details on exact waiting responses only. Bound coincident input failures."""
import review as r
from review import HERE,strict,sha,enc,MINIMUM,WAIT
from collections import Counter,defaultdict
import time,sys
PIN='44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d'
def valid(x,lo=1e-20,hi=1e16):return r.num(x) and lo<=x<=hi
def diagnose(name,pts):
    holder=name=='DEV_WATCHER'
    field='audit_at' if holder else 'observed_at'
    now=pts[-1][field]
    labels=['top','largest','mint_disabled','freeze_disabled','safe'] if holder else ['price','depth']
    at={};conflict=bad=False
    for p in pts:
        t=p[field]
        if not r.fresh(t,p['at'],120)or not r.fresh(t,now,3600):continue
        x=tuple(p[q]for q in labels)
        if t in at and (at[t]!=x or any(type(u) is not type(v)for u,v in zip(at[t],x))):conflict=True
        at[t]=x
        if holder:
            if not(valid(x[0],1e-12,100)and valid(x[1],1e-12,x[0])and all(c is True for c in x[2:])):bad=True
        elif not valid(x[0])or(name=='TG_SCANNER' and not valid(x[1])):bad=True
    if now not in at:return 'no_current',bad
    if conflict:return 'conflict',bad
    if len(at)<3:return 'fewer_than_three',bad
    if now-min(at)<600:return 'too_short',bad
    if name=='X_SENTIMENT'and not r.marks(pts,False)[1]:return 'no_pair',bad
    return 'invalid'if bad else 'unexplained',bad
def assess(rows,a,b):
    cnt=Counter((v['cycle'],v['pool'][0])for v in rows)
    groups={k:defaultdict(Counter)for k in ('all','seven','mandatory_except_holder')}
    memo=defaultdict(list)
    for v in sorted(rows,key=lambda x:(x['at'],x['cycle'])):
        if cnt[v['cycle'],v['pool'][0]]!=1:continue
        prev=memo[v['pool']]
        if v['market']and a<=v['at']<b:
            check=r.observe(v,prev)
            p=v['cur']
            points=[q for q in prev if r.fresh(q['at'],p['at'],3600)]+[p]
            info={k:diagnose(k,points)if check['history_consistent']else('unverified',False)for k in v['waiting']}
            timing={k for k,(why,fail)in info.items()if not fail and why in ('fewer_than_three','too_short','no_pair')}
            proposed=v['yes']|timing
            gain=len(proposed)>=10 and MINIMUM<=proposed and not check['actual_pattern']
            other=MINIMUM-{'DEV_WATCHER'}<=v['yes']
            for name,keep in [('all',True),('seven',len(v['yes'])>=7),('mandatory_except_holder',other)]:
                if not keep:continue
                g=groups[name]
                totals=g['counts']
                totals.update(rows=1,full_mandatory=int(MINIMUM<=v['yes']),complete_vote=int(check['actual_pattern']),
                  additional_optimistic=int(check['new_ceiling']),additional_narrow=int(gain),all_three_timed_waits=int(len(timing)==3))
                for k,(why,bad)in info.items():
                    g[k][why]+=1
                    g['any_incomplete_values'][k]+=int(bad)
                    g['narrow_by_role'][k]+=int(k in timing)
                if check['new_ceiling']:g['new_bound_by_number_of_missing_roles'][len(v['waiting'])]+=1
        prev.append(v['observed'])
    return groups
def design():
    return dict(base=PIN,sources={p:sha((HERE/p).read_bytes())for p in ('causes.py','Cause.md','test_causes.py')})
def main():
    strict(sha((HERE/'Design.json').read_bytes())==PIN)
    strict(enc(r.design())==enc(r.decode((HERE/'Design.json').read_bytes())['plan']))
    lock=HERE/'Cause-design.json'
    if sys.argv[1:]==['freeze']:
        strict(not lock.exists()and time.time()<r.BASE)
        print(r.write(lock,dict(design=design(),at=time.time())))
        return
    idx,pin,wsha=sys.argv[1:]
    strict(idx in ('0','1','2','3','4'))
    strict(sha(lock.read_bytes())==pin and r.decode(lock.read_bytes())['design']==design())
    a,b=r.INTERVALS[int(idx)]
    body=(HERE/f'window-{idx}.json').read_bytes()
    strict(sha(body)==wsha)
    original=r.decode(body)
    rows,issues=r.source(a,b)
    out=r.aggregate(rows,issues,a,b)
    old=original['summary']
    strict(old['start']==a and old['end']==b and original['pin']==PIN)
    groups=assess(rows,a,b)
    for name,g in groups.items():
        strict(out[name]==old[name] and g['counts']['rows']==old[name]['rows'])
        strict(g['counts']['additional_narrow']<=g['counts']['additional_optimistic']==old[name]['new_ceiling'])
        for k in WAIT:strict(sum(g[k].values())==old[name]['waiting'][k])
    result=dict(scope=pin,window=wsha,period=int(idx),subsets=groups)
    print('detail',idx,r.write(HERE/f'causes-{idx}.json',result))
    for k in ('all','mandatory_except_holder'):
        print(k,dict(groups[k]['counts']),[(role,dict(groups[k][role]))for role in WAIT])
if __name__=='__main__':main()
