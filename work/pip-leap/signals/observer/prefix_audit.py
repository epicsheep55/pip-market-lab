"""Closed-prefix extension of the synthetic observer. No live adapter or file I/O."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from hashlib import sha256
import json
import sys

import observer as o

SCHEMA='paired-neutral-prefix-v1'
PROTOCOL='neutral-raw-recompute-v1'
COLUMNS=('drift','spread_effect','gross','allowance','net','stress_allowance','stress')
ARMS=('10vs9','nearest','cash','score10','score11','score12','rank','rank_multi','draw','family')
CASH={'cash','score10','score11','score12'}
ZERO={k:F(0) for k in COLUMNS}
demand=o.demand

def digest(v):
    return sha256(o.encode(v)).hexdigest()

def deadline(i):
    return o.TS(i)+1080000

def boundary(doc):
    demand(type(doc) is dict and doc.get('schema')==SCHEMA,'prefix schema')
    n,t=doc.get('n'),doc.get('as_of')
    demand(o.strictint(n) and 0<=n<=o.SLOTS and o.strictint(t),'prefix bounds')
    # A receipt at the deadline is still permitted. as_of is an exclusive watermark.
    demand(n==sum(deadline(i)<t for i in range(o.SLOTS)),'inconsistent closed count')
    for phase in ('entries','exits'):
        demand(type(doc.get(phase)) is list and len(doc[phase])==n,'only closed slots allowed')
    draw=doc.get('draw')
    if draw is not None:
        demand(type(draw) is dict and draw.get('profile')=='neutral-utf8-v1'
            and type(draw.get('phrase')) is str and bool(draw['phrase']),'draw contract')
    if doc.get('bootstrap_seed') is not None:
        demand(o.strictint(doc['bootstrap_seed']),'bootstrap seed')
    return n,t

def commitments(doc):
    # The schedule and neutral settings are bound before any row. Every null is retained.
    h=digest([PROTOCOL,SCHEMA,o.UTC0,o.SLOTS,o.TEAMS,o.ROLES,doc.get('draw'),doc.get('bootstrap_seed')])
    chain=[h]
    for i,(entry,exit_) in enumerate(zip(doc['entries'],doc['exits'],strict=True)):
        h=digest([h,i,o.TS(i),entry,exit_])
        chain.append(h)
    if 'previous' in doc:
        old=doc['previous']
        demand(type(old) is dict and o.strictint(old.get('n')) and 0<=old['n']<len(chain),
               'invalid prior checkpoint')
        demand(old.get('digest')==chain[old['n']],'a closed slot or setting changed')
    return {'n':len(chain)-1,'digest':h}

def lock(frames,draw):
    """Make immutable decisions without receiving follow-ups or their availability."""
    seen=set()
    plans=[]
    for i,packet in enumerate(frames):
        try:teams,rec=o.envelope(packet,i,'entry',seen)
        except o.Invalid as e:
            plans.extend(o.select(i,g,(),draw,str(e)) for g in o.TEAMS)
            continue
        for g in o.TEAMS:
            try:rows=o.entries(o.team_rows(teams,g,True),o.TS(i),rec,g)
            except o.Invalid as e:plans.append(o.select(i,g,(),draw,str(e)))
            else:plans.append(o.select(i,g,rows,draw))
    return tuple(plans)

def prices(b,a,e):
    """Bid-to-bid movement, not midpoint movement. Compute every term directly."""
    demand(0<b<a and e>0,'uncrossed positive prices required')
    result={
        'drift':100*(e-b)/b,
        'spread_effect':100*e*(a-b)/(a*b),
        'gross':100*(e-a)/a,
        'allowance':e/(5*a),
        'net':(998*e-1000*a)/(10*a),
        'stress_allowance':e/(2*a),
        'stress':(995*e-1000*a)/(10*a)}
    demand(result['drift']-result['spread_effect']==result['gross'],'spread identity')
    demand(result['gross']-result['allowance']==result['net'],'net identity')
    demand(result['gross']-result['stress_allowance']==result['stress'],'stress identity')
    return result

def leg_rows(p,packet,later,accepted):
    """Look up the source strings again. Do not derive numbers from a reported leg."""
    required={e.key:e for e in p.all_rows if e.cleared}
    if not required:return [],{}
    entry={o.identity(r,p.team):r for r in packet['teams'][p.team]['rows']}
    exit_rows=[]
    if type(later) is dict:
        teams=later.get('teams')
        if type(teams) is dict and type(teams.get(p.team)) is dict:
            candidate=teams[p.team].get('rows')
            if type(candidate) is list:exit_rows=candidate
    symbol_rows=defaultdict(list)
    for r in exit_rows:
        if type(r) is dict and o.textid(r.get('symbol')):symbol_rows[r['symbol']].append(r)
    instruments=[]
    metrics={}
    def evidence(frame,q):
        # Preserve raw decimal strings and milliseconds, even when prices round alike.
        return dict(packet=frame['id'],receipt=frame['receipt'],stamp=q['stamp'],
                    until=q['until'],bid=q['bid'],ask=q['ask'])
    for key,member in required.items():
        r=entry[key]
        b,a=o.num(r['bid']),o.num(r['ask'])
        demand((b,a)==(member.bid,member.ask),'entry source mismatch')
        delayed=None
        measured=None
        if key in accepted:
            matches=symbol_rows[key[2]]
            demand(len(matches)==1 and o.identity(matches[0],p.team)==key,'ambiguous later quote')
            q=matches[0]
            e=o.num(q['bid'])
            demand(e==accepted[key] and e<o.num(q['ask']),'mark/source mismatch')
            measured=prices(b,a,e)
            delayed=evidence(later,q)
            metrics[key]=measured
        instruments.append(dict(slot=p.index,team=p.team,symbol=key[2],id=list(key),
            score=member.score,turnover=r['turnover'],minimum=r.get('minimum'),
            entry=evidence(packet,r),exit=delayed,terms=measured))
    return instruments,metrics

def mean_terms(items):
    if not items or any(x is None for x in items):return None
    return {k:sum((v[k] for v in items),F(0))/len(items) for k in COLUMNS}

def arm_members(p):
    single=lambda v:(v,) if v is not None else ()
    return {'10vs9':(p.ten,single(p.nine)), 'nearest':(p.ten,single(p.nearest)),
            'cash':(p.leader,()), 'score10':(p.ten,()), 'score11':(p.eleven,()),
            'score12':(p.twelve,()), 'rank':(p.leader,p.passes),
            'rank_multi':(p.leader,p.passes if len(p.passes)>1 else ()),
            'draw':(p.leader,single(p.draw)), 'family':(p.leader,p.family)}

def arm_row(p,arm,x,controls,metrics):
    cash=arm in CASH
    focal=metrics.get(x.key) if x else None
    reference=(ZERO if x else None) if cash else mean_terms([metrics.get(e.key) for e in controls])
    if p.err:status='invalid_entry'
    elif x is None:status='no_focal'
    elif not cash and not controls:
        if arm=='draw' and p.mode=='key-unavailable':status='unknown_draw'
        elif arm=='rank_multi':status='singleton_excluded'
        else:status='no_peer'
    elif focal is None and reference is None:status='missing_both'
    elif focal is None:status='missing_focal'
    elif reference is None:status='missing_peer'
    else:status='priced'
    delta=None
    if status=='priced':
        delta={k:focal[k]-reference[k] for k in COLUMNS}
        demand(delta['drift']-delta['spread_effect']-delta['allowance']==delta['net'],
               'paired attribution')
    return dict(slot=p.index,team=p.team,arm=arm,status=status,entry_error=p.err,
                focal_key=list(x.key) if x else None,reference_keys=[list(y.key) for y in controls],
                cash=cash,focal=focal,control=reference,paired=delta)

def numeric(a,k):
    return a['paired'][k] if a['paired'] is not None else None

def compare_legacy(arms,record):
    # Confirmation against the original synthetic observer, independent of declarations.
    ref={'10vs9':'primary','cash':'leader','score11':'exact11','score12':'exact12'}
    for tag,a in arms.items():
        if tag=='score10':continue
        key=ref.get(tag,tag)
        demand(numeric(a,'net')==record['values'][key],'neutral net disagreement '+tag)
        if tag in ('10vs9','cash'):
            for source,name in [('gross','gross'),('drift','bid'),('stress','stress')]:
                demand(numeric(a,source)==record['values'][key+'_'+name],
                       'neutral price disagreement '+key+'_'+name)

def ledgers(doc,plans):
    legs=[]
    pairs=[]
    categories=[]
    seen=set()
    for i,packet in enumerate(doc['exits']):
        marks,issues=o.followup(packet,i,seen)
        for p in plans[i*9:(i+1)*9]:
            raw,terms=leg_rows(p,doc['entries'][i],packet,marks)
            legs.extend(raw)
            arms={k:arm_row(p,k,x,rest,terms) for k,(x,rest) in arm_members(p).items()}
            old=o.score(p,marks,issues.get(p.team,[]))
            compare_legacy(arms,old)
            pairs.extend(arms.values())
            categories.append(dict(slot=i,team=p.team,eligibility=old['original_keys'],
                primary_status=old['primary_status'],entry_error=p.err,exit_errors=old['exit_errors'],
                draw_mode=p.mode,draw_index=old['draw_index'],self_draw=old['self_draw'],
                missing_keys=old['unavailable'],entry_floor=old['entry_floor'],resale_floor=old['resale_floor']))
    demand(len(pairs)==len(plans)*len(ARMS) and len(categories)==9*doc['n'],'lost rows')
    return dict(legs=legs,arms=pairs,decisions=categories)

def coverage(records,n,asof):
    primary=Counter(r['primary_status'] for r in records)
    q=sum(primary[k] for k in ('missing_both','missing_ten','missing_nine','priced'))
    offers=q+primary['quote_mismatch']+primary['no_nine']
    demand(offers+primary['invalid_entry']+primary['no_ten']==9*n,'coverage reconciliation')
    priced={r['slot'] for r in records if r['primary_status']=='priced'}
    half=[]
    # Pending is only a clock classification. No packet is requested for a pending slot.
    for h in (0,30):
        grid=range(h,h+30)
        elapsed=sum(i<n for i in grid)
        observed=sum(i in priced for i in grid)
        pending=sum(i>=n and o.TS(i)-20000<=asof for i in grid)
        half.append(dict(elapsed=elapsed,priced=observed,elapsed_unpriced=elapsed-observed,
                         pending=pending,future=30-elapsed-pending))
    return dict(scheduled_slots=60,elapsed_slots=n,elapsed_team_slots=n*9,
       pending_slots=sum(x['pending'] for x in half),future_slots=sum(x['future'] for x in half),
       not_yet_closed_team_slots=9*(60-n),priced_starts=len(priced),
       elapsed_unpriced_starts=n-len(priced),primary_offers=offers,primary_qualified=q,
       primary_priced=primary['priced'],primary_counts=dict(primary),halves=half)

def aggregate(ledger,n):
    report={}
    vectors={}
    for kind in ARMS:
        rows=[a for a in ledger['arms'] if a['arm']==kind]
        by_slot=[[] for _ in range(n)]
        focal=set()
        for a in rows:
            if a['paired'] is not None:
                by_slot[a['slot']].append(a['paired'])
                focal.add(a['focal_key'][3])
        # Empty starts are excluded from the estimate, retained in counts and timelines.
        means=[mean_terms(items) for items in by_slot]
        nonempty=[x for x in means if x is not None]
        totals=mean_terms(nonempty)
        v=[r['net'] if r is not None else None for r in means]
        vectors[kind]=v
        threshold=None
        if totals is not None:
            g=totals['gross']
            if kind in CASH and g>-100:threshold=100*g/(100+g)
            demand(totals['drift']-totals['spread_effect']-totals['allowance']==totals['net'],
                   'aggregate attribution')
        report[kind]=dict(counts=dict(Counter(x['status'] for x in rows)),
             distinct_priced_bases=len(focal),common_sale_breakeven_pct=threshold,
             paired_means=totals,slot_net=v,**o.stability(v))
    return report,vectors

def wire(data):
    # Canonical exact rationals, including integers as decimal strings.
    if isinstance(data,F):return str(data)
    if type(data) in (list,tuple):return [wire(v) for v in data]
    if type(data) is dict:return {k:wire(v) for k,v in data.items()}
    return data

def verify(expected,claim):
    """Reconcile identities, raw prices and all fields. Arithmetic self-consistency is insufficient."""
    demand(type(claim) is dict and set(expected)==set(claim),'declared sections')
    def index(rows,fields):
        demand(type(rows) is list,'expected rows')
        out={}
        for r in rows:
            demand(type(r) is dict and all(k in r for k in fields),'row key missing')
            key=o.encode([r[k] for k in fields])
            demand(key not in out,'duplicate declaration key '+key.decode())
            out[key]=r
        return out
    for table,fields in (('decisions',('slot','team')),('legs',('slot','team','symbol')),
                         ('arms',('slot','team','arm'))):
        a=index(expected[table],fields)
        b=index(claim[table],fields)
        demand(set(a)==set(b),table+' row identities')
        for key,row in a.items():
            got=b[key]
            demand(set(row)==set(got),table+' declared fields')
            for col in row:
                if o.encode(row[col])!=o.encode(got[col]):
                    raise o.Invalid('declaration mismatch '+table+' '+key.decode()+' '+col)
    demand(o.encode(expected['aggregates'])==o.encode(claim['aggregates']),'declared aggregates')
    return True

def audit(doc):
    n,t=boundary(doc)
    checkpoint=commitments(doc)
    planned=lock(doc['entries'],doc.get('draw'))
    ledger=ledgers(doc,planned)
    counts=coverage(ledger['decisions'],n,t)
    totals,vectors=aggregate(ledger,n)
    ledger['aggregates']=totals
    demand(len(ledger['decisions'])==9*n and counts['priced_starts']==totals['10vs9']['priced_starts'],
           'elapsed denominator')
    exact=wire(ledger)
    verified=verify(exact,doc['declared']) if 'declared' in doc else None
    if n==60:
        resample=o.bootstrap(vectors,totals['10vs9']['distinct_priced_bases'],doc.get('bootstrap_seed'))
    else:resample={'status':'withheld until the 60-slot grid closes'}
    return dict(schema=SCHEMA,scope='neutral offline reconstruction',checkpoint=checkpoint,
                previous_verified='previous' in doc,declared_verified=verified,
                coverage=counts,ledger=exact,bootstrap=resample)

if __name__=='__main__':
    print(json.dumps(audit(o.loads(sys.stdin.buffer.read())),sort_keys=True,allow_nan=False))
