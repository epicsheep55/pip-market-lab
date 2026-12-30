"""Synthetic evidence ceiling. No I/O, software imports, network or transaction methods."""
U64=(1<<64)-1
STATEMENTS={'earlier_none','earlier_zero','earlier_positive','same_increase','zero_start','positive_start','zero_growth'}

def uint(n):
    return type(n) is int and 0<=n<=U64

def position(q):
    """Resolve role groups in two passes. A table dictionary never determines slot order."""
    static=tuple(q['static'])
    prefix=q['static_writable']
    if not static or static[0]!=q['owner'] or type(prefix) is not int or not 1<=prefix<=len(static):return
    names=[t[0] for t in q['lookups']]
    if len(names)>8 or len(set(names))!=len(names):return
    parts=[]
    for branch in (1,2):
        pool=[]
        for lookup in q['lookups']:
            table=q['tables'][lookup[0]]
            for slot in lookup[branch]:
                if not uint(slot) or slot>=min(len(table),256):return
                pool.append(table[slot])
        parts.append(pool)
    writable,readonly=parts
    claimed=q['sim'].get('loadedAddresses')
    if claimed is not None and (type(claimed) is not dict or claimed.get('writable')!=writable or
                                claimed.get('readonly')!=readonly):return
    ordered=static+tuple(writable)+tuple(readonly)
    if len(ordered)>256 or len(set(ordered))!=len(ordered):return
    role=q['role']
    if role not in static[:prefix]+tuple(writable):return
    return ordered.index(role),len(ordered)

def earlier(q):
    keys,rows=q['keys'],q['rows']
    role=q['role']
    if type(keys) is not list or type(rows) is not list or not 1<=len(keys)==len(rows)<=100:return 'unavailable'
    if len(set(keys))!=len(keys) or role not in keys:return 'unavailable'
    row=rows[keys.index(role)]
    if row is None:return 'none'
    if type(row) is not dict or not uint(row.get('lamports')):return 'unavailable'
    return 'positive' if row['lamports'] else 'zero'

def evaluate(q):
    """Use only symbolic role bindings provided by a trusted fixture, never infer one from an amount."""
    facts=set()
    def result(seed='unavailable',balance='unavailable',growth='unavailable'):
        return dict(earlier=seed,trial_start=balance,comparison=growth,permitted=frozenset(facts))
    try:
        old,rent,fee,end=(q[k] for k in ('snapshot','rent','fee','end'))
        if not all(map(uint,(old,rent,fee,end))) or not 0<fee<=50000 or rent>5000000 or not end:return result()
        if old-fee-rent<1000000 or old-fee-rent==end:return result()
        if not(q['src']=='USD' and q['dst']=='asset' and q['venue']=='Pump' and q['quote'] in ('USD','wrapped')
               and q['owner']==q['user'] and q['role']==q['trusted'].get(q['owner']) and q['role']
               and q['pump_writes'].count(q['role'])==1 and q['role'] not in q['other_writes']
               and q['role'] not in (q['owner'],q['pool'])):return result()
        sim=q['sim']
        if type(sim) is not dict or sim.get('err',1) is not None or sim.get('replacementBlockhash') is not None:return result()
        if not uint(sim.get('unitsConsumed')) or not 1<=sim['unitsConsumed']<=800000:return result()
        reported=sim.get('fee')
        if reported is not None and (not uint(reported) or reported!=fee):return result()
        resolved=position(q)
        if not resolved:return result()
        i,n=resolved
        prior=earlier(q)
        if prior!='unavailable':facts.add('earlier_'+prior)
        pre,post=sim.get('preBalances'),sim.get('postBalances')
        if reported is None or type(pre) is not list or type(post) is not list or len(pre)!=n or len(post)!=n:return result(prior)
        if not all(map(uint,pre)) or not all(map(uint,post)) or post[0]!=end:return result(prior)
        if sum(pre)-sum(post)!=fee or pre[0]<fee+rent:return result(prior)
        state='positive' if pre[i] else 'zero'
        facts.add(state+'_start')
        extra=(pre[0]-post[0])-(fee+rent)
        delta=post[i]-pre[i]
        if pre[0]!=old:return result(prior,state,'different_start')
        if extra<=0:return result(prior,state,'no_extra')
        if delta==0:facts.add('zero_growth')
        if delta!=extra:return result(prior,state,'different')
        facts.add('same_increase')
        return result(prior,state,'equal')
    except (KeyError,TypeError,ValueError,IndexError,AttributeError):
        return result()

def verify(candidate,cases):
    """candidate(q) returns a set of elementary claims, empty for the unchanged generic refusal."""
    from copy import deepcopy
    counts={'tested':0,'narrower':0,'equal_clues':0,'earlier_empty':0}
    for name,q in cases.items():
        expected=evaluate(q)['permitted']
        value=deepcopy(q)
        output=candidate(value)
        if type(output) not in (set,frozenset) or not output<=STATEMENTS or not output<=expected:
            raise AssertionError('unsupported statement on '+name)
        if value!=q:raise AssertionError('changed fixture on '+name)
        counts['tested']+=1
        counts['narrower']+=int(output!=expected)
        counts['equal_clues']+=int('same_increase' in output)
        counts['earlier_empty']+=int('earlier_none' in output)
    return counts

