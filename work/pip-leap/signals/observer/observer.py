"""Independent neutral observer. Standard library only. Reads a neutral object on stdin.
No provider, wallet, app, archive or production adapter is imported.
"""
from collections import Counter, namedtuple
from datetime import datetime, timezone
from fractions import Fraction as F
from hashlib import sha256
from math import floor
from random import Random
import json, re, sys

UTC0=int(datetime(2026,12,26,21,tzinfo=timezone.utc).timestamp()*1000)
SLOTS=60
TEAMS=tuple('G'+str(i) for i in range(9))
ROLES=('RISK','LIQUIDITY')+tuple('R'+str(i) for i in range(10))
SCHEMA='paired-neutral-v1'
COST=F(998,1000)
STRESS=F(995,1000)
NAMES=('primary','nearest','primary_gross','primary_stress','primary_bid',
       'leader','leader_gross','leader_stress','leader_bid',
       'exact11','exact12','rank','rank_multi','draw','family')
Entry=namedtuple('Entry','key base quote ask bid turnover score floor cleared')
Plan=namedtuple('Plan','index team err all_rows ten nine nearest leader eleven twelve passes family draw mode')
Frozen=namedtuple('Frozen','plans entry_ids fingerprint')
TS=lambda i:UTC0+1200000*i

class Invalid(ValueError): pass

def demand(test,why):
    if not test: raise Invalid(why)

def strictint(x):return type(x) is int

def textid(s):
    return type(s) is str and re.fullmatch(r'[A-Z0-9_-]{1,32}',s) is not None

def num(x):
    # Input decimal text stays exact through ranking and all comparisons.
    demand(type(x) is str and re.fullmatch(r'(?:0|[1-9][0-9]{0,23})(?:[.][0-9]{1,24})?',x),'invalid decimal')
    v=F(x)
    demand(v>0,'nonpositive decimal')
    return v

def encode(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def unique(pairs):
    result={}
    for k,v in pairs:
        demand(k not in result,'duplicate JSON key')
        result[k]=v
    return result

def invalid_number(_):raise Invalid('floats or nonfinite numeric literals are outside the schema')

def loads(s):
    return json.loads(s,object_pairs_hook=unique,parse_constant=invalid_number,parse_float=invalid_number)

def envelope(packet,i,phase,seen):
    demand(type(packet) is dict,'missing packet')
    pid=packet.get('id')
    demand(textid(pid) and pid.startswith('E' if phase=='entry' else 'X')
           and pid not in seen,'invalid or repeated packet ID')
    seen.add(pid)
    demand(packet.get('phase')==phase and strictint(packet.get('slot')) and packet['slot']==i,'slot or phase')
    demand(packet.get('first') is True and packet.get('mode')=='research'
           and packet.get('ready') is True and packet.get('saved') is True,'packet state')
    t=TS(i)
    rec=packet.get('receipt')
    demand(strictint(rec),'receipt')
    if phase=='entry':demand(t-20000<=rec<t,'entry receipt')
    else:demand(t+900000<=rec<=t+1080000,'exit receipt')
    teams=packet.get('teams')
    demand(type(teams) is dict and set(teams)<=set(TEAMS),'team map')
    return teams,rec

def team_rows(teams,name,entry):
    team=teams.get(name)
    demand(type(team) is dict and team.get('fault') is False,'missing or faulted team')
    if entry:demand(team.get('roster_complete') is True,'incomplete roster')
    demand(type(team.get('rows')) is list,'missing rows')
    return team['rows']

def identity(row,team):
    demand(type(row) is dict and row.get('team')==team,'team mismatch')
    venue,base,quote,symbol=(row.get(k) for k in ('venue','base','quote','symbol'))
    demand(all(textid(v) for v in (venue,base,quote,symbol)) and symbol==base+quote
           and base!=quote and venue=='SYN','identity mismatch')
    return (venue,team,symbol,base,quote)

def book(row,t,rec,entry):
    stamp,expiry=row.get('stamp'),row.get('until')
    demand(strictint(stamp) and strictint(expiry),'source clock')
    if entry:demand(t-120000<=stamp<=rec<t<expiry,'entry source')
    else:demand(t+900000<=stamp<=rec<=t+1080000 and rec<expiry,'exit source')
    bid,ask=num(row.get('bid')),num(row.get('ask'))
    demand(bid<ask,'crossed book')
    return bid,ask

def ballot(row):
    pairs=row.get('votes')
    demand(type(pairs) is list and len(pairs)==12 and all(type(v) is list and len(v)==2
        and type(v[0]) is str and v[1] in ('YES','NO','WAIT') for v in pairs),'vote format')
    demand(Counter(v[0] for v in pairs)==Counter(ROLES),'role identities')
    votes=dict(pairs)
    yes=sum(v=='YES' for v in votes.values())
    wait=sum(v=='WAIT' for v in votes.values())
    veto=[k for k in ROLES[:2] if votes[k]!='YES']
    demand(strictint(row.get('yes')) and row['yes']==yes and strictint(row.get('wait'))
           and row['wait']==wait,'tally mismatch')
    declared=row.get('vetoes')
    demand(type(declared) is list and all(type(v) is str for v in declared)
           and sorted(declared)==sorted(veto),'veto mismatch')
    cleared=not wait and not veto
    demand(row.get('flag') is (cleared and yes>=10),'flag mismatch')
    return yes,cleared

def entries(rows,t,rec,team):
    out=[]
    symbols=set()
    for r in rows:
        key=identity(r,team)
        demand(key[2] not in symbols,'duplicate entry symbol')
        symbols.add(key[2])
        bid,ask=book(r,t,rec,True)
        yes,clear=ballot(r)
        minimum=num(r['minimum']) if r.get('minimum') is not None else None
        out.append(Entry(key,key[3],key[4],ask,bid,num(r.get('turnover')),yes,minimum,clear))
    return tuple(sorted(out,key=lambda e:(-e.score,-e.turnover,e.key[2])))

def random_peer(family,config,i,team):
    if not family:return None,'no-leader'
    if len(family)==1:return family[0],'forced-singleton'
    if config is None:return None,'key-unavailable'
    demand(type(config) is dict and config.get('profile')=='neutral-utf8-v1'
        and type(config.get('phrase')) is str and bool(config['phrase']),'unknown neutral draw profile')
    key=encode([config['phrase'],TS(i),team,family[0].quote])
    j=int.from_bytes(sha256(key).digest(),'big')%len(family)
    return sorted(family,key=lambda v:v.key[2])[j],'neutral-utf8-v1'

def select(i,team,all_rows,config,err=None):
    eligible=tuple(v for v in all_rows if v.cleared)
    def first(n):return next((v for v in eligible if v.score==n),None)
    ten=first(10)
    options=tuple(v for v in eligible if ten and v.score==9 and v.quote==ten.quote)
    nine=options[0] if options else None
    nearest=min(options,key=lambda v:(max(v.turnover,ten.turnover)/min(v.turnover,ten.turnover),
                                       v.key[2]),default=None)
    leader=next((v for v in eligible if v.score>=10),None)
    family=tuple(v for v in eligible if leader and v.quote==leader.quote)
    passes=tuple(v for v in family if v.score>=10)
    drawn,mode=random_peer(family,config,i,team)
    return Plan(i,team,err,all_rows,ten,nine,nearest,leader,first(11),first(12),passes,family,drawn,mode)

def freeze(frames,draw=None):
    """Function deliberately has no parameter containing later prices."""
    demand(type(frames) is list and len(frames)==SLOTS,'60 entry slots required')
    if draw is not None:
        demand(type(draw) is dict and draw.get('profile')=='neutral-utf8-v1'
               and type(draw.get('phrase')) is str and bool(draw.get('phrase')),'unknown draw contract')
    result=[]
    seen=set()
    ids=[]
    for i,packet in enumerate(frames):
        ids.append(packet.get('id') if type(packet) is dict and textid(packet.get('id')) else None)
        try:teams,rec=envelope(packet,i,'entry',seen)
        except Invalid as error:
            result.extend(select(i,g,(),draw,str(error)) for g in TEAMS)
            continue
        for g in TEAMS:
            try:rows=entries(team_rows(teams,g,True),TS(i),rec,g)
            except Invalid as error:
                result.append(select(i,g,(),draw,str(error)))
                continue
            result.append(select(i,g,rows,draw))
    return Frozen(tuple(result),tuple(ids),sha256(encode([frames,draw])).hexdigest())

def followup(packet,i,seen):
    """No vote-based requalification. Invalid exits stay unavailable by original key."""
    marks={}
    errors={}
    try:teams,rec=envelope(packet,i,'exit',seen)
    except Invalid as error:return {},{g:[str(error)] for g in TEAMS}
    for g in TEAMS:
        try:rows=team_rows(teams,g,False)
        except Invalid as error:
            errors[g]=[str(error)]
            continue
        # The declared symbol must be unique within the team, just as at entry.
        # Index before parsing base/quote or prices so even a malformed conflicting
        # row quarantines every copy, independent of order and multiplicity.
        counts=Counter(r['symbol'] for r in rows
                       if type(r) is dict and textid(r.get('symbol')))
        disputed={s for s,n in counts.items() if n>1}
        if disputed:
            errors.setdefault(g,[]).extend('duplicate '+s for s in sorted(disputed))
        for r in rows:
            if type(r) is dict and textid(r.get('symbol')) and r['symbol'] in disputed:
                continue
            try:key=identity(r,g)
            except Invalid as error:
                errors.setdefault(g,[]).append(str(error))
                continue
            try:marks[key]=book(r,TS(i),rec,False)[0]
            except Invalid as error:errors.setdefault(g,[]).append(key[2]+' '+str(error))
    return marks,errors

def avg(xs):
    vals=[x for x in xs if x is not None]
    return sum(vals,F(0))/len(vals) if vals else None

def change(e,marks,m=COST,bid=False):
    if e is None or e.key not in marks:return None
    return 100*(m*marks[e.key]/(e.bid if bid else e.ask)-1)

def minus(x,y):
    return None if x is None or y is None else x-y

def full_mean(es,marks):
    if not es or any(v.key not in marks for v in es):return None
    return avg(change(e,marks) for e in es)

def coverage(p,marks):
    if p.err:return 'invalid_entry'
    if not p.ten:return 'no_ten'
    if not p.nine:
        return 'quote_mismatch' if any(v.cleared and v.score==9 for v in p.all_rows) else 'no_nine'
    a=p.ten.key in marks
    b=p.nine.key in marks
    return {(True,True):'priced',(False,False):'missing_both',
            (False,True):'missing_ten',(True,False):'missing_nine'}[a,b]

def key_of(v):return v.key if v else None

def score(p,marks,issues):
    def pair(control,mult=COST,bid=False):
        return minus(change(p.ten,marks,mult,bid),change(control,marks,mult,bid))
    lead=change(p.leader,marks)
    rank=minus(lead,full_mean(p.passes,marks))
    values=dict(primary=pair(p.nine),nearest=pair(p.nearest),
        primary_gross=pair(p.nine,F(1)),primary_stress=pair(p.nine,STRESS),
        primary_bid=pair(p.nine,F(1),True),
        leader=lead,leader_gross=change(p.leader,marks,F(1)),
        leader_stress=change(p.leader,marks,STRESS),leader_bid=change(p.leader,marks,F(1),True),
        exact11=change(p.eleven,marks),exact12=change(p.twelve,marks),
        rank=rank,rank_multi=rank if len(p.passes)>1 else None,
        draw=minus(lead,change(p.draw,marks)),family=minus(lead,full_mean(p.family,marks)))
    if values['primary'] is not None:
        demand(values['primary']==COST*values['primary_gross']
               and values['primary_stress']==STRESS*values['primary_gross'],'cost identity')
    if rank is not None:
        demand(rank*len(p.passes)==sum(lead-change(v,marks) for v in p.passes),'rank identity')
    known=p.leader is not None and p.leader.floor is not None
    # Expose individual arm prices and outcomes, including unresolved endpoints.
    leg_evidence=[dict(key=e.key,turnover=e.turnover,ask=e.ask,initial_bid=e.bid,
                       observed_bid=marks.get(e.key),net_pct=change(e,marks))
                  for e in p.all_rows if e.cleared]
    lexical=tuple(sorted(p.family,key=lambda v:v.key[2]))
    return dict(slot=p.index,team=p.team,entry_error=p.err,exit_errors=issues,
        primary_status=coverage(p,marks),draw_mode=p.mode,leg_evidence=leg_evidence,
        focal=key_of(p.ten),control=key_of(p.nine),nearest=key_of(p.nearest),
        leader=key_of(p.leader),eleven=key_of(p.eleven),twelve=key_of(p.twelve),
        draw_index=lexical.index(p.draw) if p.draw else None,
        draw=key_of(p.draw),self_draw=(p.draw==p.leader) if p.draw else None,
        passing_pool=tuple(key_of(x) for x in p.passes),cleared_pool=tuple(key_of(x) for x in p.family),
        original_keys=tuple((e.key,e.score,e.cleared) for e in p.all_rows),
        unavailable=tuple(e.key for e in p.all_rows if e.cleared and e.key not in marks),
        minimum_known=known,
        entry_floor=p.leader.floor<=F(82,100) if known else None,
        resale_floor=p.leader.floor<=F(82,100)*F(85,100)*COST if known else None,
        values=values)

def evaluate(frozen,exits):
    demand(type(exits) is list and len(exits)==SLOTS,'60 exit slots required')
    records=[]
    seen=set()
    for i,packet in enumerate(exits):
        # A repeated ID cannot provide a second snapshot. No future entry is consulted.
        if frozen.entry_ids[i]:seen.add(frozen.entry_ids[i])
        marks,errors=followup(packet,i,seen)
        plans=frozen.plans[len(TEAMS)*i:len(TEAMS)*(i+1)]
        for p in plans:
            records.append(score(p,marks,errors.get(p.team,[])))
    demand(len(records)==540,'lost slots')
    return records

def grid(records,name,omit=None):
    focal='focal' if name.startswith('primary') or name=='nearest' else 'leader'
    if name in ('exact11','exact12'):focal='eleven' if name=='exact11' else 'twelve'
    cells=[[] for _ in range(SLOTS)]
    bases=set()
    for r in records:
        x=r['values'][name]
        if x is None:continue
        base=r[focal][3]
        if omit is not None and base==omit:continue
        cells[r['slot']].append(x)
        bases.add(base)
    return [avg(c) for c in cells],bases,sum(map(len,cells))

def stability(values):
    priced=[i for i,x in enumerate(values) if x is not None]
    best=max(priced,key=lambda i:values[i]) if priced else None
    return dict(priced_starts=len(priced),empty_starts=len(values)-len(priced),
        mean=avg(values),first_half=avg(values[:30]),last_half=avg(values[30:]),
        n_first=sum(i<30 for i in priced),n_last=sum(i>=30 for i in priced),
        best_slot=best,without_best=avg(values[i] for i in priced if i!=best))

def summarize(records):
    c=Counter(r['primary_status'] for r in records)
    q=sum(c[k] for k in ('priced','missing_nine','missing_ten','missing_both'))
    offers=sum(r['focal'] is not None for r in records)
    demand(len(records)==540 and 540==c['invalid_entry']+c['no_ten']+offers
        and offers==q+c['quote_mismatch']+c['no_nine'],'coverage mismatch')
    hist={}
    vectors={}
    for k in NAMES:
        v,bases,n=grid(records,k)
        vectors[k]=v
        hist[k]=dict(**stability(v),pairs=n,focal_bases=sorted(bases),slot_means=v)
        if k in ('primary','leader','rank','nearest','draw','family'):
            hist[k]['focal_exclusions']={}
            for base in sorted(bases):
                omitted,_,kept=grid(records,k,base)
                hist[k]['focal_exclusions'][base]=dict(pairs=kept,**stability(omitted))
    demand(hist['primary']['pairs']==c['priced'],'priced total')
    practical=dict(leaders=sum(r['leader'] is not None for r in records),
        known_minimum=sum(r['minimum_known'] for r in records),
        entry_floor_clears=sum(r['entry_floor'] is True for r in records),
        resale_floor_clears=sum(r['resale_floor'] is True for r in records),
        rank_singletons=sum(len(r['passing_pool'])==1 for r in records),
        rank_multi_offers=sum(len(r['passing_pool'])>1 for r in records),
        available_draws=sum(r['draw'] is not None for r in records),
        self_draws=sum(r['self_draw'] is True for r in records),
        priced_self_draws=sum(r['self_draw'] is True and r['values']['draw'] is not None for r in records))
    for k in ('leader','leader_stress'):
        vals=[r['values'][k] for r in records if r['values'][k] is not None]
        practical[k]=dict(priced=len(vals),positive=sum(v>0 for v in vals),ties=sum(v==0 for v in vals))
    for label,get in (
        ('entry_minimum',lambda r:r['entry_floor']),
        ('resale_minimum',lambda r:r['resale_floor']),
        ('beats_cash',lambda r:None if r['values']['leader'] is None else r['values']['leader']>0),
        ('beats_cash_stress',lambda r:None if r['values']['leader_stress'] is None else r['values']['leader_stress']>0)):
        slot_rates=[avg(get(r) for r in records[j:j+9]) for j in range(0,540,9)]
        practical[label+'_frequency']=dict(nonempty_starts=sum(v is not None for v in slot_rates),
                                          equal_start_fraction=avg(slot_rates))
    return dict(team_slots=540,primary_offers=offers,primary_qualified=q,primary_priced=c['priced'],
                primary_reasons=dict(c),comparisons=hist,practical=practical),vectors

def gate(starts,focal,nonempty):
    return starts>=20 and focal>=10 and nonempty>=9900

def wrap(start,b):
    return tuple((start+j)%SLOTS for j in range(b))

def blocks(grid_values,b):
    demand(len(grid_values)==60 and b in (3,6),'bad block definition')
    table=[]
    for start in range(60):
        values=[float(grid_values[i]) for i in wrap(start,b) if grid_values[i] is not None]
        table.append((sum(values),len(values)))
    return table

def draw_mean(table,indices):
    total=0.0
    count=0
    for start in indices:
        v,c=table[start]
        total+=v
        count+=c
    return total/count if count else None

def quantile(sorted_values,prob):
    at=prob*(len(sorted_values)-1)
    i=floor(at)
    return sorted_values[i]+(at-i)*(sorted_values[min(i+1,len(sorted_values)-1)]-sorted_values[i])

def bootstrap(vectors,n_primary,seed):
    if seed is None:return {'status':'unspecified bootstrap seed; ranges unavailable'}
    demand(strictint(seed),'integer resample seed required')
    out={'profile':'observer-only Python Random with string block tag, linear quantiles',
         'seed':seed,'trials':10000,'distinct_priced_primary_bases':n_primary}
    for b in (3,6):
        rng=Random('neutral-block-v1:'+str(seed)+':'+str(b))
        # Common index sequence for all comparisons, missing slots and both legs.
        indices=[bytes(rng.randrange(60) for _ in range(60//b)) for trial in range(10000)]
        result={'index_sha256':sha256(b''.join(indices)).hexdigest(),'comparisons':{}}
        for name,values in vectors.items():
            table=blocks(values,b)
            means=[]
            for sample in indices:
                v=draw_mean(table,sample)
                if v is not None:means.append(v)
            n=sum(x is not None for x in values)
            limits=None
            if gate(n,n_primary,len(means)):
                means.sort()
                limits=[quantile(means,0.025),quantile(means,0.975)]
            blanks=sum(k==0 for _,k in table)
            result['comparisons'][name]=dict(n_starts=n,nonempty=len(means),
                expected_empty_trials=10000*(blanks/60)**(60//b),central95=limits,
                status='exploratory' if limits is not None else 'insufficient coverage')
        out[str(b)]=result
    return out

def audit(document):
    demand(type(document) is dict and document.get('schema')==SCHEMA,'unknown schema')
    locked=freeze(document['entries'],document.get('draw'))
    rows=evaluate(locked,document['exits'])
    report,vectors=summarize(rows)
    basecount=len(report['comparisons']['primary']['focal_bases'])
    fields=('slot','team','entry_error','focal','control','nearest','leader','eleven','twelve',
            'original_keys','passing_pool','cleared_pool','draw','draw_index','draw_mode')
    membership=encode([[r[k] for k in fields] for r in rows])
    return dict(membership_sha256=sha256(membership).hexdigest(),schema=SCHEMA,scope='offline neutral reconstruction only',
                entry_sha256=locked.fingerprint,exit_sha256=sha256(encode(document['exits'])).hexdigest(),
                draw_profile=(document.get('draw') or {}).get('profile'),
                summary=report,records=rows,
                bootstrap=bootstrap(vectors,basecount,document.get('bootstrap_seed')))

def output(obj):
    if isinstance(obj,F):return float(obj)
    raise TypeError(type(obj).__name__)

if __name__=='__main__':
    document=loads(sys.stdin.buffer.read())
    print(json.dumps(audit(document),default=output,sort_keys=True,allow_nan=False))
