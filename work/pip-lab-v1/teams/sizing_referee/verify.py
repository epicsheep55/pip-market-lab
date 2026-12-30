"""Independent PIP-70 count checks. Standard library only, no file or service access."""
from collections import Counter

WIDTHS=(165,170)
SETUPS=('none','target','both')
CODES={f'{w}_{s}' for w in WIDTHS for s in SETUPS}
GROUPS={'first','approved','risk','quoted'}
DENOMS={'direct','wrapped'}
QUALIFIED={'bound','unbound'}
AVAIL=QUALIFIED|{'conflict','unavailable','missing','invalid','unsupported'}
EXCLUDED=set('duplicate other_roster reference_or_other invalid_evidence invalid_lookback incomplete_file_tail unreadable_line unlocated'.split())
FIXED={'no_target','changed_stop','changed_mark_ok'}|{f'same_{m}_{a}_{b}' for m in ('ok','low') for a in ('yes','no') for b in ('yes','no')}
TICKETS={'low','middle','high','other','unusable'}
CENTS={f'c{i}' for i in range(42,83)}|{'other','unusable'}
PARITY={'no_target','unchanged_stop','unchanged_mark_ok','changed_mark_ok'}
# The independent grid uses 1/50 microdollar units. Each lamport costs 3 units.
RENT={165:754475,170:767350}
GAS=3000*50
BOTH={w:3*(RENT[w]+RENT[165]) for w in WIDTHS}
MINIMUM={w:(85*(GAS+BOTH[w])+100*GAS)//(12*50)+1 for w in WIDTHS}
LIMIT={w:(820000*50-GAS-BOTH[w])//50 for w in WIDTHS}

def check(condition,message):
    if not condition: raise ValueError(message)

def fields(row,expected):
    check(type(row) is dict and set(row)==set(expected),'unexpected field set')

def natural(n):
    check(type(n) is int and 0<=n<=2_000_000_000,'expected nonnegative integer')
    return n

def frequency(row,codes,expected=None):
    check(type(row) is dict and set(row)<=codes,'unsupported label')
    check(all(natural(v)>0 for v in row.values()),'zero frequency category')
    check(expected is None or sum(row.values())==expected,'frequency denominator')
    return Counter(row)

def add(values):
    """Independent sparse summation. Input mappings must already have passed verify()."""
    if type(values[0]) is int: return sum(values)
    labels=set().union(*(set(d) for d in values))
    return {k:add([d[k] for d in values if k in d]) for k in sorted(labels)}

def interval(x):
    return sum(x>=cut for cut in [MINIMUM[165],MINIMUM[170],LIMIT[170]+1,LIMIT[165]+1])

def bucket_parity(cents,ticket,profiles):
    """Infer the only possible five parity interval totals for all plans, including fractional cents."""
    lo=profiles['165_both']['parity']
    hi=profiles['170_both']['parity']
    use=sum(ticket.values())-ticket['unusable']
    bounds=[0,lo.get('unchanged_stop',0),hi.get('unchanged_stop',0),
            use-hi.get('changed_mark_ok',0),use-lo.get('changed_mark_ok',0),use]
    categories=[v-u for u,v in zip(bounds,bounds[1:])]
    for k,n in cents.items():
        if k.startswith('c'): categories[interval(int(k[1:])*10000)]-=n
    check(min(categories)>=0 and sum(categories)==cents['other'],'fractional-cent intervals')
    for width in WIDTHS:
        cut=profiles[f'{width}_both']['parity'].get('changed_mark_ok',0)
        stop=profiles[f'{width}_both']['parity'].get('unchanged_stop',0)
        check(cut>=ticket['high'] and stop>=ticket['low']+ticket['middle'],'mandatory stop and reduction')
        for setup in SETUPS:
            p=profiles[f'{width}_{setup}']
            stops=stop if setup=='both' else 0
            wanted={'no_target':ticket['unusable'],'unchanged_stop':stops,'changed_mark_ok':cut,
                    'unchanged_mark_ok':use-stops-cut}
            check(Counter(p['parity'])==Counter(wanted),'cost and sizing partition')
            expected=Counter(other=wanted['unchanged_mark_ok'])
            if setup!='both':
                expected.update(low=ticket['low'],middle=ticket['middle'])
                expected['other']-=ticket['low']+ticket['middle']
            check(Counter(p['tickets_unchanged'])==expected,'unchanged interval labels')
    return categories

def fixed_rates(total,profiles,unusable,bound):
    """Check necessary implications of the economics for every rate in the declared band."""
    targets=set()
    possible={}
    for w in WIDTHS:
        flags=[]
        for setup in SETUPS:
            profile=profiles[f'{w}_{setup}']
            fixed=Counter(profile['fixed'])
            parity=Counter(profile['parity'])
            no=fixed['no_target']
            targets.add(no)
            check(max(0,unusable+bound-total)<=no<=min(unusable,bound),'unknown fixed targets')
            # Above the parity cap every supported conversion still fills the measured cap.
            # Its mark clears even for a 0.995 credit factor on the smaller 170-byte capacity.
            outside=(total-unusable)-(bound-no)
            check(fixed['changed_mark_ok']+outside>=parity['changed_mark_ok'],'cap reduction vanished')
            same={k:v for k,v in fixed.items() if k.startswith('same_')}
            unchanged=sum(same.values())
            yes95=sum(n for k,n in same.items() if k.endswith(('_yes_no','_yes_yes')))
            strict=sum(n for k,n in same.items() if k.endswith('_yes'))
            ceiling=sum(n for k,n in same.items() if k.startswith('same_ok_'))
            flags.append((unchanged,yes95,strict))
            check(unchanged<=parity['unchanged_mark_ok']+parity['unchanged_stop'],'unchanged over capacity')
            check(ceiling<=parity['unchanged_mark_ok'],'unchanged mark exceeds parity bound')
            possible[w,setup]=ceiling+fixed['changed_mark_ok']
            check(possible[w,setup]<=parity['unchanged_mark_ok']+parity['changed_mark_ok'],'mark exceeds parity bound')
            if setup=='both':
                check(not any(k.endswith('_no_yes') for k in same),'two deposits imply strict hurdle exceeds 95%')
            else:
                check(not fixed['changed_stop'] and unchanged==ceiling,'mark impossible with zero or one deposit')
                check(not any(k.endswith('_yes_no') for k in same),'at most one deposit makes 95% harder')
        check(len({v[:2] for v in flags})==1,'size or 95% changed with creation scenario')
        check(flags[0][2]>=flags[1][2]>=flags[2][2],'stricter deposit scenario gained successes')
    check(len(targets)==1,'target validity changed across scenarios')
    check(possible[165,'both']>=possible[170,'both'],'wider account improved mark feasibility')

def group(g,quoted=False):
    fields(g,{'anchors','ticket','cents','availability','recorded','profiles'})
    n=natural(g['anchors'])
    t=frequency(g['ticket'],TICKETS,n)
    cents=frequency(g['cents'],CENTS,n)
    for k,c in [('low','c42'),('middle','c62'),('high','c82'),('unusable','unusable')]:
        check(t[k]==cents[c],'cent and ticket disagree')
    available=frequency(g['availability'],QUALIFIED if quoted else AVAIL,n)
    recorded=frequency(g['recorded'],AVAIL|{'tie','history'},n)
    check(all(recorded[k]<=available[k] for k in AVAIL),'recorded status changed')
    bound=recorded['bound']
    profiles=g['profiles']
    fields(profiles,CODES)
    for p in profiles.values():
        fields(p,{'parity','fixed','tickets_unchanged'})
        par=frequency(p['parity'],PARITY,n)
        frequency(p['fixed'],FIXED,bound)
        frequency(p['tickets_unchanged'],TICKETS-{'unusable'},par['unchanged_mark_ok'])
    bucket_parity(cents,t,profiles)
    fixed_rates(n,profiles,t['unusable'],bound)
    # Width can change an exact match only near the cap, between 72 and 73 whole cents.
    left=Counter(profiles['165_none']['fixed'])
    right=Counter(profiles['170_none']['fixed'])
    check(sum((left-right).values())<=cents['other'],'width changed a whole-cent no-deposit comparison')
    return {'anchors':n,'priced':available['bound']+available['unbound'],'bound':bound,
            'ties':recorded['tie'],'history':recorded['history']}

def subset(smaller,larger,exceptions=0):
    if type(smaller) is int:
        check(smaller<=larger+exceptions,'group overrun')
    elif smaller and all(type(v) is int for v in smaller.values()):
        check(sum(max(0,n-larger.get(k,0)) for k,n in smaller.items())<=exceptions,'subset count overrun')
    else:
        for k,v in smaller.items(): subset(v,larger[k],exceptions)

def verify(report):
    """Validate one Block result or an available merged Review summary. Return simple counts."""
    fields(report,{'scan','groups','quoted_by_asset'})
    s,groups,assets=report['scan'],report['groups'],report['quoted_by_asset']
    fields(s,{'periods','rows','pools','approvals','gap_ceiling','exclusions'})
    fields(groups,GROUPS)
    fields(assets,DENOMS)
    periods,rows,pools,approved,gap=(natural(s[k]) for k in ['periods','rows','pools','approvals','gap_ceiling'])
    excluded=frequency(s['exclusions'],EXCLUDED)
    check(excluded['duplicate']!=1,'a repeated key excludes all matching rows')
    check(1<=periods<=10 and 1<=gap<=7200,'period or gap bound')
    check(pools<=rows and bool(rows)==bool(pools),'pool denominator')
    stats={k:group(g,k=='quoted') for k,g in groups.items()}
    for g in assets.values(): group(g,True)
    check(add(list(assets.values()))==groups['quoted'],'denomination split')
    a,r,f,q=[stats[k]['anchors'] for k in ('approved','risk','first','quoted')]
    check(a<=r<=f==pools and q<=pools,'anchor populations')
    check(bool(a)==bool(approved) and a<=approved<=rows-pools+a,'approval records versus pools')
    extra=rows-pools
    for k,x in stats.items():
        check(x['priced']<=q and x['ties']<=extra,'support or tied-review denominator')
        if k!='first': subset(groups[k],groups['first'],extra)
    check(q-stats['first']['priced']<=extra,'later quote count')
    for kind in QUALIFIED:
        for column in ('availability','recorded'):
            check(groups['first'][column].get(kind,0)<=groups['quoted'][column].get(kind,0),'first usable quote changed')
    if stats['first']['priced']==pools: check(groups['first']==groups['quoted'],'all first reviews already priced')
    if approved==rows: check(groups['approved']==groups['risk']==groups['first'],'all rows approved')
    if rows==pools: subset(groups['approved'],groups['risk'])
    # Same-pool ties consume records without adding distinct clock positions.
    effective=rows-max(t['ties'] for t in stats.values())
    check((effective//periods+1)*gap>=7200,'maximum gap too short to cover the periods')
    return dict(periods=periods,rows=rows,pools=pools,approvals=approved,gap_ceiling=gap,groups=stats)

def combine(blocks):
    """Recompute a summary from already identified, available block results only."""
    check(type(blocks) in (list,tuple) and len(blocks)<=10,'block count')
    if not blocks: return None
    check(all(verify(block)['periods']==1 for block in blocks),'individual period required')
    out=add(blocks)
    out['scan']['gap_ceiling']=max(block['scan']['gap_ceiling'] for block in blocks)
    verify(out)
    return out

