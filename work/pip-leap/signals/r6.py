"""Sealed synthetic threshold and rank diagnostic. No live or executable instruments."""
from dataclasses import dataclass, replace
from decimal import Decimal as D
from statistics import mean
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
import json,sys

HERE=Path(__file__).resolve().parent
MAX_AGE=120_000
LAG=17*60_000
START=5_000_000
ROLES=('MARKET_RISK','LIQUIDITY_DATA','TURNOVER','ACTIVITY','DIRECTION','RANGE_POSITION',
       'VWAP','OVEREXTENSION','BEST_BID','BEST_ASK','CHANGE_5M','CHANGE_15M')

@dataclass(frozen=True,slots=True)
class Asset:
    symbol:str
    team:str
    quote:str
    venue:str='FIXTURE'

# Sealed, anonymous nontradable labels. No other markets can be loaded.
POOL=tuple(Asset(x,'group1','Q') for x in 'ABCDE')+(
    Asset('F','group2','Q'),Asset('G','group1','R'))

@dataclass(frozen=True,slots=True)
class Source:
    quoted:int
    received:int
    expires:int

@dataclass(frozen=True,slots=True)
class Vote:
    key:Asset
    at:int
    role:str
    choice:str

@dataclass(frozen=True,slots=True)
class Row:
    key:Asset
    source:Source
    ask:D
    turnover:D
    votes:tuple

@dataclass(frozen=True,slots=True)
class Bid:
    key:Asset
    source:Source
    price:D

@dataclass(frozen=True,slots=True)
class Membership:
    group:tuple
    eligible:tuple
    qualified:tuple
    top_score_peers:tuple
    tens:tuple
    nines:tuple

@dataclass(frozen=True,slots=True)
class Frozen:
    at:int
    rows:tuple
    selections:tuple
    digest:str

def require(condition,why):
    if not condition: raise ValueError(why)

def fresh(s,at):
    return (type(s) is Source and all(type(t) is int for t in (s.quoted,s.received,s.expires))
            and 0<=s.quoted<=s.received<=at<s.expires and at-s.quoted<=MAX_AGE)

def pos(x):
    return type(x) is D and x.is_finite() and 0<x<D('1e20')

def vote_count(row,at):
    vs=row.votes
    require(type(vs) is tuple and len(vs)==12 and all(
        type(v) is Vote and type(v.at) is int and v.at==at and v.key==row.key
        and type(v.choice) is str and v.choice in ('YES','NO','WAIT') for v in vs),
        'invalid or mismatched votes')
    require(Counter(v.role for v in vs)==Counter(ROLES),'incorrect voter identities')
    table={v.role:v.choice for v in vs}
    if 'WAIT' in table.values() or any(table[x]!='YES' for x in ROLES[:2]): return None
    return sum(v=='YES' for v in table.values())

def index(rows,kind):
    require(type(rows) is tuple and all(type(r) is kind and type(r.key) is Asset
            and r.key in POOL for r in rows),'unsealed identity or mutable rows')
    out={r.key:r for r in rows}
    require(len(out)==len(rows),'duplicate market')
    return out

def group(key): return (key.venue,key.team,key.quote)

def freeze(at,rows):
    require(type(at) is int and at>0,'bad decision clock')
    by_key=index(rows,Row)
    require(set(by_key)==set(POOL),'missing original market')
    ordered=tuple(by_key[k] for k in POOL)
    scores={}
    for r in ordered:
        require(pos(r.ask) and pos(r.turnover),'bad price or turnover')
        require(fresh(r.source,at),'expired or unavailable source')
        scores[r.key]=vote_count(r,at)
    selections=[]
    for g in sorted({group(k) for k in POOL}):
        keys=[k for k in POOL if group(k)==g and scores[k] is not None]
        eligible=tuple(sorted(keys,key=lambda k:(-scores[k],by_key[k].turnover.copy_negate(),k.symbol)))
        qualifiers=tuple(k for k in eligible if scores[k]>=10)
        same=lambda n:tuple(k for k in eligible if scores[k]==n)
        peers=same(scores[qualifiers[0]]) if qualifiers else ()
        selections.append(Membership(g,eligible,qualifiers,peers,same(10),same(9)))
    payload=(at,ordered,tuple(selections))
    return Frozen(*payload,sha256(repr(payload).encode()).hexdigest())

def evaluate(frozen,snapshot,bids):
    require(type(frozen) is Frozen and freeze(frozen.at,frozen.rows)==frozen,'membership integrity failure')
    require(type(snapshot) is int and snapshot==frozen.at+LAG,'wrong snapshot time')
    marked=index(bids,Bid)
    values={}
    missing={}
    for r in frozen.rows:
        k=r.key
        b=marked.get(k)
        if b is None: missing[k.symbol]='missing'
        elif not fresh(b.source,snapshot): missing[k.symbol]='stale, expired or unavailable'
        elif not pos(b.price): missing[k.symbol]='invalid bid'
        else: values[k]=D(100)*(D('.998')*b.price/r.ask-1)
    def spread(left,right):
        if not left or not right: return dict(status='unsupported',difference_pp=None)
        if any(k not in values for k in left+right): return dict(status='unresolved',difference_pp=None)
        return dict(status='measured',difference_pp=str(mean(values[k] for k in left)-mean(values[k] for k in right)))
    def average(peers):
        if not peers or any(x not in values for x in peers): return None
        return str(mean(values[x] for x in peers))
    def names(peers):return [k.symbol for k in peers]
    groups=[]
    for s in frozen.selections:
        top=s.qualified[:1]
        groups.append(dict(group=s.group,eligible=names(s.eligible),qualifiers=names(s.qualified),
            nines=names(s.nines),tens=names(s.tens),top_score_peers=names(s.top_score_peers),
            top_score_mean_pct=average(s.top_score_peers),qualifier_mean_pct=average(s.qualified),
            ten_minus_nine=spread(s.tens[:1],s.nines[:1]),
            all_tens_minus_all_nines=spread(s.tens,s.nines),
            leader_minus_all_tied=spread(top,s.top_score_peers),
            leader_minus_all_qualified=spread(top,s.qualified),
            leader_minus_all_eligible=spread(top,s.eligible)))
    return dict(seal=frozen.digest,groups=groups,missing=missing)

def fixture():
    def fresh_source(t):return Source(t-1500,t-10,t+60_000)
    def row(k,n,vol,override):
        votes=tuple(Vote(k,START,role,override.get(i,'YES' if i<n else 'NO'))
                    for i,role in enumerate(ROLES))
        return Row(k,fresh_source(START),D(100),D(vol),votes)
    rows=tuple(row(k,n,v,o) for k,(n,v,o) in zip(POOL,[
        (10,1000000,{}),(10,1000000,{}),(9,1000000,{}),
        (12,3000000,{1:'NO'}),(12,3000000,{11:'WAIT'}),
        (12,5000000,{}),(12,5000000,{})],strict=True))
    bids=tuple(Bid(k,fresh_source(START+LAG),D(b)) for k,b in zip(POOL,[99,102,100,120,120,125,125],strict=True))
    return rows,bids

def update(items,i,**changes):
    return items[:i]+(replace(items[i],**changes),)+items[i+1:]

def exercise():
    rows,bids=fixture()
    original=freeze(START,rows)
    mark=START+LAG
    tested=[]
    def check(label,condition):
        require(condition,'test failed: '+label)
        tested.append(label)
    def reject(label,cmd):
        try:cmd()
        except ValueError:tested.append(label)
        else:raise AssertionError(label)
    base=evaluate(original,mark,bids)
    full=base['groups'][0]
    check('same team and currency only',full['eligible']==['A','B','C'])
    check('tie order',full['qualifiers']==['A','B'] and full['nines']==['C'])
    check('membership independent of arrival order',freeze(START,rows[::-1])==original)
    check('bid order irrelevant',evaluate(original,mark,bids[::-1])==base)
    check('singleton cannot supply 9',base['groups'][1]['ten_minus_nine']['status']=='unsupported')
    check('explicit benchmark',D(full['top_score_mean_pct'])==D('.299'))
    check('rank spread negative',D(full['leader_minus_all_tied']['difference_pp'])==D('-1.497'))
    altered=freeze(START,update(rows,1,turnover=D('1000000.01')))
    stress=evaluate(altered,mark,bids)
    changed=stress['groups'][0]
    check('turnover perturbation flips',changed['qualifiers']==['B','A'])
    check('rank sign flips',D(changed['leader_minus_all_tied']['difference_pp'])==D('1.497'))
    check('pooled benchmark stable',full['top_score_mean_pct']==changed['top_score_mean_pct'])
    shift=D(changed['ten_minus_nine']['difference_pp'])-D(full['ten_minus_nine']['difference_pp'])
    check('selection swing',shift==D('2.994'))
    reject('leader vanished from source',lambda:freeze(START,rows[1:]))
    reject('duplicate source',lambda:freeze(START,rows+rows[:1]))
    reject('duplicate bid',lambda:evaluate(original,mark,bids+bids[:1]))
    reject('late decision source',lambda:freeze(START,update(rows,0,source=Source(START,START+1,START+1000))))
    reject('expired decision source',lambda:freeze(START,update(rows,0,source=Source(START-1,START-1,START))))
    reject('stale despite TTL',lambda:freeze(START,update(rows,0,source=Source(START-MAX_AGE-1,START,START+500))))
    reject('nonfinite ask',lambda:freeze(START,update(rows,0,ask=D('NaN'))))
    reject('off-clock snapshot',lambda:evaluate(original,mark-1,bids))
    reject('future snapshot',lambda:evaluate(original,mark+1,bids))
    reject('foreign category',lambda:evaluate(original,mark,update(bids,0,key=replace(POOL[0],team='group2'))))
    reject('foreign quote',lambda:evaluate(original,mark,update(bids,0,key=replace(POOL[0],quote='R'))))
    reject('foreign venue',lambda:evaluate(original,mark,update(bids,0,key=replace(POOL[0],venue='other'))))
    reject('modified membership',lambda:evaluate(replace(original,selections=altered.selections),mark,bids))
    reject('substituted decision rows',lambda:evaluate(replace(original,rows=altered.rows),mark,bids))
    reject('non-tuple votes',lambda:freeze(START,update(rows,0,votes=list(rows[0].votes))))
    v=rows[0].votes
    for label,bad in [('missing role',v[:-1]),('extra role',v+v[:1]),('duplicate role',v[:11]+v[:1]),
                      ('unknown role',update(v,0,role='UNLISTED')),('unrecognized choice',update(v,0,choice='Y')),
                      ('different market',update(v,0,key=POOL[1])),('other review',update(v,0,at=START-1))]:
        reject(label,lambda:freeze(START,update(rows,0,votes=bad)))
    for label,bad in [('absent',bids[1:]),('expired',update(bids,0,source=Source(mark-500,mark-5,mark-1))),
                      ('future',update(bids,0,source=Source(mark-10,mark+1,mark+200))),
                      ('old',update(bids,0,source=Source(mark-120001,mark,mark+500))),
                      ('invalid',update(bids,0,price=D(0)))]:
        result=evaluate(original,mark,bad)
        f=result['groups'][0]
        check(label+' preserves selection',f['qualifiers']==['A','B'] and 'A' in result['missing']
            and f['ten_minus_nine']['status']=='unresolved' and f['top_score_mean_pct'] is None)
    thin=evaluate(original,mark,bids[:1]+bids[2:])['groups'][0]
    check('missing second tied peer',thin['leader_minus_all_tied']['status']=='unresolved'
            and thin['ten_minus_nine']['status']=='measured')
    # Separate exact-10 challenge from a higher leader. No synthetic expansion of the universe.
    all_yes=lambda k,n:tuple(Vote(k,START,role,'YES' if j<n else 'NO') for j,role in enumerate(ROLES))
    extra=update(rows,3,votes=all_yes(POOL[3],11))
    extra=update(extra,4,votes=all_yes(POOL[4],9),turnover=D('1000000'))
    f=evaluate(freeze(START,extra),mark,bids)['groups'][0]
    check('higher leader cannot replace ten',f['qualifiers']==['D','A','B'] and f['nines']==['C','E']
       and f['ten_minus_nine']==full['ten_minus_nine'] and f['top_score_peers']==['D'])
    check('equal 9 tie independent from averaged peer comparison',f['all_tens_minus_all_nines']!=full['all_tens_minus_all_nines'])
    count=Counter()
    for xs in product(('YES','NO'),repeat=12):
        row=replace(rows[0],votes=tuple(replace(b,choice=x) for x,b in zip(xs,v)))
        score=vote_count(row,START)
        if score is not None:
            count['ge10']+=score>=10
            count['ge9']+=score>=9
            count['eq9']+=score==9
    check('binary veto identities exhaustive',count=={'ge10':56,'ge9':176,'eq9':120})
    for j in range(12):
        xs=update(all_yes(POOL[0],12),j,choice='WAIT')
        check('WAIT '+ROLES[j],vote_count(replace(rows[0],votes=xs),START) is None)
    return dict(tests=tested,complete_ballots=4096,passes=count,original=base,
                stress=stress,shift_pp=str(shift),missing_leader=evaluate(original,mark,bids[1:]),
                higher_leader=f)

def support():
    # Observation-only. Never create fictitious role-level votes, ranks or delayed marks.
    raw=(HERE.parents[2]/'work/pip-market-qa/check-c2.json').read_bytes()
    checksum=sha256(raw).hexdigest()
    require(checksum=='9480fcd304a24fc6ee41468462ddc38bd0a0b4bac14e1f64c726b2be7ff78398','archive mismatch')
    events=json.loads(raw)['events']
    observed=[r for r in events if r['state']=='measured']
    pairs=[(a,b) for a,b in combinations(observed,2) if a['at']==b['at']]
    same=[(a,b) for a,b in pairs if a['team']==b['team']]
    ties=[(a,b) for a,b in pairs if a['team']!=b['team'] and a['yes']==b['yes']]
    require(len(events)==23 and len(observed)==20 and not same and len(ties)==3,'unexpected coverage')
    require(not any('votes' in r or 'turnover' in r or 'venue' in r for r in events),'review archive fields')
    require(all(r['symbol'].endswith('USDT') for r in events),'quote mismatch')
    return dict(sha256=checksum,logged=len(events),measured=len(observed),
        nine_rows=sum(r['yes']==9 for r in events),same_team_start_pairs=len(same),
        same_start_pairs=len(pairs),same_score_cross_team_pairs=len(ties),
        same_score_pairs=[[a['symbol'],b['symbol'],a['yes']] for a,b in ties],
        exact_17_minute_marks=sum(r['mark']==r['at']+LAG/1000 for r in observed),
        venue_labels=0,individual_vote_vectors=0,turnover_records=0,
        threshold_estimate=None,rank_estimate=None,venue_estimate=None,status='unsupported')

def main():
    out=dict(archive=support(),synthetic=exercise())
    b=(json.dumps(out,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
    path=HERE/'r6.json'
    if sys.argv[1:]==['--save']:
        with path.open('xb') as f:f.write(b)
    elif sys.argv[1:]==['--verify']:
        require(path.read_bytes()==b,'unexpected output')
        print('Verified',len(out['synthetic']['tests']),'tests and 4096 binary patterns.')
        print('Synthetic selection swing in pp:',out['synthetic']['shift_pp'])
        print('Observed support:',out['archive'])
    elif not sys.argv[1:]:sys.stdout.buffer.write(b)
    else:raise ValueError('Use --save, --verify or no argument')

if __name__=='__main__':main()
