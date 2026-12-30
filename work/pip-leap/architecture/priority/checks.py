"""A second route from reviewed rows to the counterfactual budget ceiling."""
import json
from slots import *
SEAL='fcb17b7af1e3843030a35479a6b337050c9c8aec3e38ff989e246b61e5a7f77f'
def direct():
    data=HERE/'slots.json'
    check(digest(data)==SEAL and digest(SOURCE)==DIGEST)
    a=json.loads(data.read_bytes())
    allrows=defaultdict(list);flags=defaultdict(set)
    high=[];known=set()
    votes=Counter();names=set()
    ray=0;rpool=set();links=Counter();times=[]
    with SOURCE.open(encoding='utf-8')as stream:
        for line in stream:
            v=json.loads(line)
            flags[v['cycle']].add(v['reference_only'])
            if v['reference_only']:continue
            e=v['evidence'];d={t['agent']:t['vote']for t in v['votes']}
            yes=sum(str(t)=='YES'for t in d.values())
            check(yes==v['yes'])
            ok=d['MACRO_CHIEF']==d['RUG_GUARD']=='YES'
            votes['cleared']+=int(ok)
            votes['blocked_by_both']+=int(d['MACRO_CHIEF']==d['RUG_GUARD']=='NO')
            permitted={'MACRO_CHIEF','RUG_GUARD','MIGRATION','SNIPER_EXEC','EXIT_MANAGER','POSITION_SIZER','LIQUIDITY_WARDEN','DEV_WATCHER'}
            missing=[k for k in permitted if d[k]=='NO']
            votes['preconditions']+=int(not missing)
            if yes>=10:
                high.append([v['cycle'],yes,ok,sorted(missing)])
                votes['votes']+=1
            votes['approvals']+=int(v['approved'])
            votes['entry_flags']+=int(v['entered'])
            check(v['approved']==(yes>=10 and not missing))
            key=e['mint'],e['pair'],e['dex_id'],e['quote_mint'],e['token_program']
            allrows[v['cycle']].append(key);known.add(key)
            votes['rows']+=1
            if key[2]=='raydium':
                ray+=1;rpool.add(key)
                check(not ok and d['MIGRATION']=='NO' and yes<=4)
            if key[0] and e['symbol']=='BIRB':
                names.add(key);times.append(v['cycle'])
    check(all(len(t)==1 for t in flags.values()))
    votes['markets']=len(known);check(len(names)==1)
    check(all(a['points'][0][k]==value for k,value in votes.items()))
    check(high==[[v['tick'],v['yes'],v['clear'],v['required']]for v in a['high']])
    check(sha_name(names.pop())==a['example_hash'])
    check((ray,len(rpool))==(935,37))
    check(len(set(times))==516 and len(set(times)&{t+1 for t in times})==a['min_consecutive'])
    tests=0
    for f in [4,5]:
        for slack in (2,10):
            picked=[];total=0
            for t,cohort in allrows.items():
                if len(cohort)!=3:continue
                valid_candidates=[]
                for j,k in enumerate(cohort):
                    if k[2]!='raydium':continue
                    for i in range(t-1,t-slack,-1):
                        old=allrows.get(i,[])
                        if len(old)!=3:break
                        present=[x for x in old if x[0]==k[0]]
                        if present:
                            if present[0][:f]==k[:f]:valid_candidates.append((i,j))
                            break
                total+=len(valid_candidates)
                if valid_candidates:
                    _,j=max(valid_candidates);picked.append([t,j,sha_name(cohort[j])])
                tests+=1
            ref=a['options'][f'cut{slack}_{f}']
            check(ref['repeat_rows']==total and ref['picked']==picked)
    print('independent batches',tests,dict(votes),'ray',ray,'shown',len(times))
def sha_name(k):
    return hashlib.sha256(('["'+'","'.join(k)+'"]').encode()).hexdigest()
if __name__=='__main__':direct()
