"""Discovery-only replacement rule. Deliberately no provider or trading imports."""
from collections import Counter

def require(ok):
    if not ok:raise ValueError("unexpected discovery evidence")

def valid(r):
    return (type(r) is dict and set(r)=={'coin','pool','tier','canonical','direct','ready','surge','valid'}
            and type(r['tier']) is int and r['tier'] in (0,1,2,3)
            and all(type(r[k]) is int and 0<r[k]<2**31 for k in ('coin','pool'))
            and all(type(r[k]) is bool for k in ('canonical','direct','ready','surge','valid')))

def options(cands,baseline,seen,protected):
    """Positions are zero-based here. Return edges ordered by the original feed position."""
    require(type(cands) is list and all(valid(x) for x in cands))
    tokens={r['coin']:r for r in cands}
    require(len(tokens)==len(cands) and len(baseline)==len(set(baseline))<=3)
    require(all(type(k) is int and k in tokens and tokens[k]['valid'] for k in baseline))
    occupied=set(baseline)
    pairs=Counter(r['pool'] for r in cands)
    for i,k in enumerate(baseline):
        c=tokens[k]
        if not i or k in protected or k not in seen or c['ready'] or c['surge'] or c['tier']==3:continue
        for j,x in enumerate(cands):
            if (x['valid'] and x['coin'] not in occupied and x['coin'] not in seen and pairs[x['pool']]==1
                and x['canonical'] and x['tier']>=max(1,c['tier']) and (not c['direct'] or x['direct'])):
                yield i,j

def decide(rows,baseline,old,research,protected):
    """Protect every original first appearance, even one already advanced by this branch."""
    require(type(old) is set and type(research) is set and old<=research)
    tokens={r['coin']:r for r in rows}
    base=list(baseline)
    edges=[(i,j) for i,j in options(rows,base,research,protected) if base[i] in old]
    if edges:
        # Prefer the lowest quality repeat on the latest slot, then the best unseen
        # candidate by activity tier, ready chart, direct market and stable order.
        i,j=min(edges,key=lambda e:(tokens[base[e[0]]]['tier'],-e[0],
                     -rows[e[1]]['tier'],-int(rows[e[1]]['ready']),-int(rows[e[1]]['direct']),e[1]))
        base[i]=rows[j]['coin']
    require(not baseline or base[0]==baseline[0])
    require(set(baseline)-old<=set(base))
    return base,len(edges)

def evaluate(events):
    require(type(events) is list and len(events)==12)
    absent=False
    for i,e in enumerate(events,1):
        require(type(e['position']) is int and e['position']==i)
        if e['rows'] is None:absent=True
        elif absent:raise ValueError("cannot reopen closed stream")
    old=set()
    alt=set()
    protected=set()
    options_by_time={}
    cases=[]
    for position,r in enumerate(events,1):
        require(r['position']==position and position<=12)
        if r['rows'] is None:break
        rows,base=r['rows'],r['baseline']
        chosen,edges=decide(rows,base,old,alt,protected)
        require(r['chosen']==chosen and r['edges']==edges)
        options_by_time[position]={rows[j]['coin'] for i,j in options(rows,base,old,protected)}
        protected.update(r['coin'] for r in rows if r['coin'] in base and (r['ready'] or r['surge'] or r['tier']==3))
        old.update(base)
        alt.update(chosen)
        require(old<=alt)
        cases.append(dict(position=position,ranked=len(rows),eligible=sum(
            x['canonical'] and x['valid'] and x['tier']>=1 for x in rows),
            eligible_slot_pairs=edges,
            changed=chosen!=base,partial=r['state']=='partial'))
    # This optimistic bound can see the future. The rule above never can.
    edges={t:xs-old for t,xs in options_by_time.items()}
    matching={}
    def search(t,seen):
        for mint in sorted(edges[t]):
            if mint in seen:continue
            seen.add(mint)
            if mint not in matching or search(matching[mint],seen):
                matching[mint]=t
                return True
        return False
    for p in edges:search(p,set())
    require(len(alt-old)<=len(matching))
    changes=sum(x['changed'] for x in cases)
    return dict(positions=len(cases),slots=sum(len(e['baseline']) for e in events if e['rows'] is not None),
        partial=sum(x['partial'] for x in cases),control=len(old),rotated=len(alt),control_lost=len(old-alt),
        replacements=changes,only_earlier=changes-len(alt-old),additional=len(alt-old),upper=len(matching),
        screens_with_option=sum(x['eligible_slot_pairs']>0 for x in cases),positions_by_case=cases)
