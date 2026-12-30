"""PIP-44 aggregate-only logical check. Never load app code or execute either public method."""
import ast, hashlib, itertools as it, json
from pathlib import Path
from collections import Counter
HERE = Path(__file__).resolve().parent
V = HERE.parents[1]/'visits'
PINS = {
    'window-4.json':'19f796f03a1e815af68d4e49a63522757d7da875be34f8f4f2603678281314f9',
    'causes-4.json':'9ed18748d8aa75c6c00caf3244fd808940c319203b1f0d40b45a0e451e2de0c3',
    'Totals.json':'3922c4d9233a21079d106ae9891a8f8553b05cf947ad18d1242df7ad72649a5f',
    'review.py':'537036f5ae567d443d16b5be98d037c5eeacdf67d9f7cfe86ab04aa96de4557d',
    'causes.py':'91c792686c5766600ae4adf8e42f99a556e49b91430608881f540c498f22c710',
}
def require(condition):
    if not condition:raise ValueError('aggregate or logical inconsistency')
def sha(data):return hashlib.sha256(data).hexdigest()
def read(name):
    path=V/name
    require(path==path.resolve())
    raw=path.read_bytes()
    require(sha(raw)==PINS[name])
    return raw
def subsets(values):
    return [set(a) for n in range(len(values)+1) for a in it.combinations(sorted(values),n)]
def hist(sets,keys):
    return {k:sum(k in s for s in sets) for k in keys}
def run():
    raw={name:read(name)for name in PINS}
    totals,window,causes=[json.loads(raw[k])for k in ('Totals.json','window-4.json','causes-4.json')]
    require(len(totals['sources'])==5 and causes['period']==4)
    require(causes['window']==PINS['window-4.json'])
    for k in ('window-4.json','causes-4.json'):
        require(totals['sources'][4]['visits/'+k]==PINS[k])
    later=totals['later']
    require(later['main']['rows']==later['risk']['rows']==2148)
    require(later['reached']['ten']==later['risk']['ten_plus']==7 and later['maximum']['best']==10)
    require(later['main']['actual_pattern']==later['main']['stored_approvals']==6)
    s=window['summary']
    require(s['end']-s['start']==5400 and not s['excluded'])
    key='mandatory_except_holder'
    pair=s[key]
    g=causes['subsets'][key]
    require(pair['rows']==g['counts']['rows']==2 and s['all']['rows']==540)
    for name in ('all','seven',key):
        d=s[name]
        require(d['histogram'][10:]==[1,0,0] and sum(d['histogram'])==d['rows'])
        require(d['stored_approvals']==d['actual_pattern']==0)
        require(d['new_ceiling']==causes['subsets'][name]['counts']['additional_narrow']==1)
    scores=[n for n,k in enumerate(pair['histogram'])for _ in range(k)][::-1]
    require(scores==[10,7])
    # Extract the published definitions as literals, without imports or execution.
    defs={node.targets[0].id:ast.literal_eval(node.value)
          for node in ast.parse(raw['review.py']).body if isinstance(node,ast.Assign)
          and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('NAMES','WAIT','MINIMUM','VETOES')}
    roles=set(defs['NAMES'])
    waits=set(defs['WAIT'])
    mandatory=defs['MINIMUM']
    veto=set(defs['VETOES'])
    H,X,T='DEV_WATCHER','X_SENTIMENT','TG_SCANNER'
    require(len(roles)==12 and waits=={H,X,T} and waits & mandatory=={H} and veto<=mandatory)
    # Construct all abstract NO sets indexed only by score, then every allowed exact-wait subset.
    counts=Counter()
    for a,b in it.product(*(it.combinations(sorted(roles),12-n)for n in scores)):
        counts['vote_candidates']+=1
        no=(set(a),set(b))
        if hist(no,roles)!=pair['negative']:continue
        if any(n & (mandatory-{H})for n in no):continue
        if sum(not n&veto for n in no)!=pair['both_veto_yes']:continue
        if sum(not n&mandatory for n in no)!=g['counts']['full_mandatory']:continue
        if sum(not n&{'WHALE_TRACKER','VOLUME_ANALYST'} for n in no)!=pair['smart_and_volume']:continue
        counts['vote_survivors']+=1
        for w in it.product(*(subsets(n&waits)for n in no)):
            counts['wait_candidates']+=1
            if hist(w,waits)!=pair['waiting']:continue
            counts['wait_marginal_survivors']+=1
            counts['ten_holder_before_joint_counts']+=int(H in w[0])
            if sum(u==waits for u in w)!=pair['waiting_all']:continue
            # The published ceiling assigns YES to each exact wait, retaining every other NO.
            eligible=[len(n-u)<=2 and not (n-u)&mandatory for n,u in zip(no,w)]
            if sum(eligible)!=pair['new_ceiling'] or sum(eligible)!=pair['timing_ceiling']:continue
            counts['window_survivors']+=1
            if sum(eligible)!=g['counts']['additional_optimistic']:continue
            lengths=Counter(str(len(u)) for u,p in zip(w,eligible) if p)
            if dict(lengths)!=g['new_bound_by_number_of_missing_roles']:continue
            # Every explicit wait passed the narrower timing diagnostic in this subset.
            if hist(w,waits)!=g['narrow_by_role'] or any(g['any_incomplete_values'].values()):continue
            if sum(eligible)!=g['counts']['additional_narrow']:continue
            if sum(u==waits for u in w)!=g['counts']['all_three_timed_waits']:continue
            counts['joint_survivors']+=1
            counts['violates_ten_vote_claim']+=int(no[0]!={H,X} or bool(no[0]&veto))
            counts['ten_holder_exact_wait']+=int(H in w[0])
            counts['ten_price_exact_wait']+=int(X in w[0])
            counts['ten_ceiling']+=int(eligible[0])
            counts['seven_ceiling']+=int(eligible[1])
    require(counts['joint_survivors']==counts['window_survivors']==1)
    require(counts['violates_ten_vote_claim']==counts['ten_ceiling']==counts['ten_holder_exact_wait']==0)
    require(counts['ten_price_exact_wait']==counts['seven_ceiling']==1)
    # X and TG use identical price/depth timestamps and reject short spans before testing spacing.
    require(g[H]==g[T]=={'too_short':1} and g[X]=={'too_short':1,'no_pair':1})
    require(pair['history_consistent']==2 and pair['three_audits']==pair['three_prices']==1)
    require(pair['paired_intervals']==0)
    return dict(method_sha256=sha(Path(__file__).read_bytes()),sources_sha256=PINS,
                prospective_reviews=2148,prospective_tens=7,final_reviews=540,counts=dict(counts))
if __name__=='__main__':
    obj=run()
    data=(json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/'Proof.json'
    if not path.exists():
        with path.open('xb')as fp:fp.write(data)
    require(path.read_bytes()==data)
    print(sha(data),obj['counts'])
