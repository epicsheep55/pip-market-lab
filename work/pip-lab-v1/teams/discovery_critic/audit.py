"""PIP-87. Compare the same invented quote batches against both copied source trees."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from harness import *
assert sha((AFTER.parent/'Design.json').read_bytes())=='56bf45e717c4bd1b735e6fb3088cbc0a922be14a4698f9ecc8061d823922608d'
spec=json.loads((AFTER.parent/'Design.json').read_bytes())
for k,p in [('plan',AFTER.parent/'Plan.md'),('cached',OLD/'Cache.json'),('admission',OLD/'Evidence.json')]:
    assert sha(p.read_bytes())==spec[k]
baseproof=json.loads((OLD/'Evidence.json').read_bytes())
def cases():
    for label,origin in [('j',dict(popular=1)),('flow',dict(flow=1)),('both',dict(popular=1,flow=1))]:
        for kind in ('valid','deeper_invalid','wrong_pool','wrong_venue','wrong_quote','wrong_mint','stale','future',
                     'thin','young','quiet','one_side','weak','ray_exact','ray_wrong','ray_wrong_quote','inactive',
                     'wrong_source','wsol','missing','timeout','exact_age'):
            yield label+'/'+kind,dict(origin,kind=kind)
        for life in ['j','flow','both','after_j','after_flow','ray','after_ray','already','j_wall','clock_reverse']:
            yield label+'/expiry/'+life,dict(origin,life=life)
        for key,value in [('caller_held',True),('held',True),('watched',True),('regular',True),
                          ('funded',False),('ray','none'),('ray','extra')]:
            yield f'{label}/control/{key}/{value}',dict(origin,**{key:value})
        for life in ['ray','after_ray','j','flow','after_flow','after_j']:
            yield f'{label}/ray/{life}',dict(origin,kind='ray_exact',life=life)
    for name in ['valid','wrong_pool','deeper_invalid','missing','timeout','ray_exact','ray_wrong_quote','wsol']:
        yield 'direct_only/'+name,dict(kind=name)
    for rank in [1,2,29,30,31,32,45,100]:
        for k in ['popular','flow']:
            for competing in [0,1,3,15,29]:
                yield f'rank/{k}/{rank}/{competing}',{k:rank,'other_primary':competing}
    for p in [1,29,30,31,45]:
        for f in [1,29,30,31,45]:
            yield f'dual/{p}/{f}',dict(popular=p,flow=f)

def run(env):
    results={}
    for name,args in cases():
        results[name]=sync(market(env,**args))
    return results

def clocks(env):return dict(parser=clock_checks(env),cache=cache_probe(env))
def baseline():
    env=load(BASE)
    results=run(env)
    assert not results['j/valid']['forwarded'] and not results['flow/valid']['forwarded']
    assert results['j/control/ray/none']['forwarded'] and results['flow/control/ray/none']['forwarded']
    c=clocks(env)
    assert c['parser']['early_accepted']==c['parser']['reversed_accepted']==999
    return dict(sources={n:sha(source(BASE,n))for n in [P,F,J,D]},clock=c,synthetic=results)

def judge(before,after):
    issues=[];changes=[]
    for label,params in cases():
        was,now=before[label],after[label]
        changed=was!=now
        if changed:changes.append(label)
        for metric in ['batch_sha256','fetches','mint_priced']:
            if was[metric]!=now[metric]:issues.append((label,'planned '+metric+' changed'))
        if label.startswith(('direct_only/','dual/')) or '/control/'in label or '/ray/'in label:
            if label.startswith('dual/'):
                p,f=params['popular'],params['flow']
                # The two mock lists share the same preceding identities. Only the 30
                # independent Jupiter requests can displace the front of extra flow.
                ok=p<=30 or f<=60
                if now['forwarded']!=ok:issues.append((label,'queue disagreement'))
                continue
            if changed:issues.append((label,'control changed'))
            continue
        if label.startswith('rank/'):
            rank=params.get('popular')or params['flow']
            if now['forwarded']!=(rank<=30):issues.append((label,'rank boundary changed'))
            continue
        if '/expiry/'in label:
            life=params['life']
            source_expired=(life in ('both','already','clock_reverse') or
                  (label.startswith(('j/','both/')) and life in ('after_j','j','j_wall')) or
                  (label.startswith('flow/') and life in ('after_flow','flow')))
            if (now['forwarded'] or now['watched'])==source_expired:issues.append((label,'freshness disagreement'))
            continue
        kind=params['kind']
        if kind=='ray_exact':
            if changed:issues.append((label,'primary Raydium treatment changed'))
        elif kind in ('valid','exact_age','quiet','weak'):
            control=before[label.split('/')[0]+'/control/ray/none'] if kind=='valid' else None
            if control is None:
                control=sync(market(load(BASE),**(params|{'ray':'none'})))
            if any(control[k]!=now[k]for k in ('forwarded','watched','warming','listed_at')):
                issues.append((label,'independent branch behavior differs'))
        elif changed:issues.append((label,'invalid or excluded route accepted'))
    return changes,issues

def save(name,report):
    path=HERE/name
    data=(json.dumps(report,indent=2,sort_keys=True)+'\n').encode()
    if path.exists():assert path.read_bytes()==data
    else:
        with path.open('xb')as f:f.write(data)
    print(name,sha(data))
if __name__=='__main__':
    prior=baseline()
    print(len(prior['synthetic']),prior['clock']['parser'])
    save('baseline2.json',prior)
    if sys.argv[1:]==['--before']:raise SystemExit()
    assert all((AFTER/n).is_file()for n in (P,F,J,D))
    assert all(source(AFTER,n)!=source(BASE,n)for n in (P,F))
    assert all(source(AFTER,n)==source(BASE,n)for n in (J,D))
    revised=load(AFTER)
    new=run(revised)
    changes,issues=judge(prior['synthetic'],new)
    c=clocks(revised)
    assert c['cache']==prior['clock']['cache']
    assert c['parser']==dict(early_accepted=0,reversed_accepted=0,exact_week_accepted=1000,
                one_millisecond_late_accepted=0,invalid_accepted=0,
                exact_600_seconds_accepted=1000,one_millisecond_early_accepted=0)
    print(c, 'changed',len(changes),'issues',len(issues),issues[:15])
    if len(sys.argv)>1:
        assert len(sys.argv)==2 and re.fullmatch('attempt[0-9]{2}',sys.argv[1])
        save(sys.argv[1]+'.json',dict(plan=spec['plan'],before=sha((HERE/'baseline2.json').read_bytes()),
            script=sha(Path(__file__).read_bytes()),fixtures=sha((HERE/'harness.py').read_bytes()),
            sources={n:sha(source(AFTER,n))for n in (P,F,J,D)},clock=c,changed=changes,issues=issues,synthetic=new))
