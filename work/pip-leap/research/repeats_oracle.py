"""Exact synthetic cooldown controls. No input files or external data.
One row is a published decision for nine teams. An unknown exit leaves
decision history intact. A missing decision invalidates three scores.
"""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations, product
from math import comb, prod
import json
import random
import sys

TEAMS=('majors','networks','scaling','team4','team5','team6','team7','team8','team9')
SEED,DRAWS=17281,10000
TOL=F(1,10**12)
EMPTY=(None,)*9
BLIND={
  7:'A:0 B0 .', 8:'A0 B0 .', 9:'A-1 B0 C1', 10:'A? B1 .',
  11:'A0 . .', 12:'. . .', 13:'B0 C0 .', 14:'C0 B0 .',
  15:'X', 16:'A0 B0 .', 17:'A0 B0 .', 18:'A1 D-2 E0.5'
}

@dataclass(frozen=True)
class Lead:
    base:str
    quote:str
    gross:object
    def net(self):
        if self.gross is None:
            raise ValueError('Unknown exit')
        return F(499,500)*self.gross-F(1,5)

def decode(text):
    if text=='X':
        return None
    leaders=[]
    for x in text.split():
        if x=='.':
            leaders.append(None)
            continue
        quote='USDC' if x[1:2]==':' else 'USDT'
        s=x[2:] if quote=='USDC' else x[1:]
        leaders.append(Lead(x[0],quote,None if s=='?' else F(s)))
    assert len(leaders)==3
    return tuple(leaders)+(None,)*6

def valid(obs):
    if not isinstance(obs,tuple) or len(obs)!=9:
        return False
    seen=set()
    for x in obs:
        if x is None:
            continue
        if (not isinstance(x,Lead) or not x.base or x.base!=x.base.strip()
                or x.base in seen or x.quote not in ('USDC','USDT')):
            return False
        if x.gross is not None and (not isinstance(x.gross,F) or x.gross < -100):
            return False
        seen.add(x.base)
    return True

def avg(seq):
    seq=tuple(seq)
    return sum(seq,F())/len(seq) if seq else None

@dataclass(frozen=True)
class Scored:
    i:int
    leaders:tuple
    repeat:tuple
    @property
    def values(self):
        return tuple(x.net() for x in self.leaders)
    @property
    def k(self):
        return len(self.leaders)
    @property
    def m(self):
        return sum(self.repeat)
    @property
    def original(self):
        return avg(self.values)
    @property
    def skip(self):
        return avg(F() if b else v for v,b in zip(self.values,self.repeat))
    @property
    def effect(self):
        return self.skip-self.original
    @property
    def mixed(self):
        if self.m in (0,self.k):
            return None
        return (avg(v for v,b in zip(self.values,self.repeat) if not b)
                -avg(v for v,b in zip(self.values,self.repeat) if b))
    @property
    def expected(self):
        return -self.original*F(self.m,self.k)
    def part(self,base=None):
        return -sum((v for x,v,b in zip(self.leaders,self.values,self.repeat)
                     if b and (base is None or x.base==base)),F())/self.k

def classify(tape,stop):
    assert 9<=stop<=60
    scored=[]
    trace=[]
    for i in range(9,stop+1):
        bad=[j for j in (i-2,i-1,i) if not valid(tape.get(j))]
        row={'start':i}
        trace.append(row)
        if bad:
            row.update(status='invalid_current' if i in bad else 'invalid_history',invalid=bad)
            continue
        leaders=[]
        repeat=[]
        tags=[]
        changes=Counter()
        for team,x in enumerate(tape[i]):
            if x is None:
                tags.append('.')
                continue
            linked=[(j,tape[j][team]) for j in (i-1,i-2)
                    if tape[j][team] is not None and tape[j][team].base==x.base]
            leaders.append(x)
            repeat.append(bool(linked))
            tags.append(('R' if linked else 'F')+':'+x.base)
            if linked:
                changed=[y.quote!=x.quote for j,y in linked]
                changes['nearest_match']+=changed[0]
                changes['any_match']+=any(changed)
                changes['different_links']+=sum(changed)
                changes['adjacent']+=bool(linked[0][0]==i-1 and changed[0])
        row.update(team_masks=tags,k=len(leaders),m=sum(repeat),quote_change=dict(changes))
        if not leaders:
            row.update(status='valid_empty')
            continue
        unknown=[x.base for x in leaders if x.gross is None]
        if unknown:
            row.update(status='missing_exit',missing_exit=unknown)
            continue
        s=Scored(i,tuple(leaders),tuple(repeat))
        assert s.effect==s.part()
        term=F() if s.mixed is None else F(s.m*(s.k-s.m),s.k**2)*s.mixed
        assert s.effect-s.expected==term
        row.update(status='scored',original=s.original,skip=s.skip,delta=s.effect,
                   random_mean=s.expected,adjusted=s.effect-s.expected,mixed=s.mixed)
        scored.append(s)
    return trace,scored

def summarize(rows):
    # The sampling unit is a complete, populated decision.
    delta=avg(s.effect for s in rows)
    original=avg(s.original for s in rows)
    skip=avg(s.skip for s in rows)
    expected=avg(s.expected for s in rows)
    mix=[s.mixed for s in rows if s.mixed is not None]
    rr=[(x.base,x.net()) for s in rows for x,b in zip(s.leaders,s.repeat) if b]
    base_set=sorted({x.base for s in rows for x in s.leaders})
    repeats=sorted({x for x,_ in rr})
    pos=lambda values:sum(v>0 for v in values)
    out=dict(starts=len(rows),ids=[s.i for s in rows],leaders=sum(s.k for s in rows),
             repeats=len(rr),bases=base_set,repeat_bases=repeats,
             avoided_losses=pos(-r for _,r in rr),missed_gains=pos(r for _,r in rr),
             skipped_zero=sum(r==0 for _,r in rr),
             improved_starts=pos(s.effect for s in rows),
             tied_starts=sum(s.effect==0 for s in rows),
             worse_starts=pos(-s.effect for s in rows),
             positive_original=pos(s.original for s in rows),
             positive_skip=pos(s.skip for s in rows),
             original=original,skip=skip,effect=delta,expected_equal_count_effect=expected,
             mixed_starts=len(mix),fresh_less_repeat=avg(mix),
             adjusted=None,mean_skipped_weight=None,pre_fee_effect=None,
             best_starts=[],without_one_best=None,muted_base={},base_contribution={})
    if not rows:
        return out
    exposure=avg(F(s.m,s.k) for s in rows)
    gross=avg(-sum((x.gross for x,b in zip(s.leaders,s.repeat) if b),F())/s.k for s in rows)
    assert delta==skip-original==F(499,500)*gross+exposure/5
    parts={a:avg(s.part(a) for s in rows) for a in repeats}
    assert sum(parts.values(),F())==delta
    highest=max(s.effect for s in rows)
    out.update(adjusted=delta-expected,mean_skipped_weight=exposure,pre_fee_effect=gross,
               best_starts=[s.i for s in rows if s.effect==highest],
               without_one_best=(delta*len(rows)-highest)/(len(rows)-1) if len(rows)>1 else None,
               muted_base={a:delta-v for a,v in parts.items()},base_contribution=parts)
    return out

def equal_count(rows,limit=50000):
    if not rows:
        return None
    specs=[(s.k,s.m,s.values) for s in rows]
    target=avg(s.effect for s in rows)
    exp=avg(s.expected for s in rows)
    def bucket(score):
        if abs(score-target)<=TOL:
            return 'tie'
        return 'above' if score>target else 'below'
    def tally(freq):
        n=sum(freq.values())
        return dict(n=n,above=freq['above'],tie=freq['tie'],below=freq['below'],
                    inclusive_share=F(freq['above']+freq['tie'],n))
    options=prod(comb(k,m) for k,m,v in specs)
    result={'assignments':options,'exact':None}
    if options<=limit:
        # Preserve equal outcomes from different masks as separate assignments.
        support=[[-sum((v[j] for j in idx),F())/k for idx in combinations(range(k),m)]
                 for k,m,v in specs]
        scores=Counter(avg(d) for d in product(*support))
        assert sum(scores.values())==options
        assert sum(s*n for s,n in scores.items())/options==exp
        freq=Counter()
        for score,n in scores.items():
            freq[bucket(score)]+=n
        result.update(exact=tally(freq),distribution=[(x,scores[x]) for x in sorted(scores)],
                      variance=sum((x-exp)**2*n for x,n in scores.items())/options)
    # Draw-major. Chronological starts. Ordered team indices. Include deterministic groups.
    rng=random.Random(SEED)
    freq=Counter()
    for _ in range(DRAWS):
        trial=[]
        for k,m,v in specs:
            idx=rng.sample(range(k),m)
            trial.append(-sum((v[j] for j in idx),F())/k)
        freq[bucket(avg(trial))]+=1
    result.update(simulated=tally(freq),seed=SEED,python=sys.version.split()[0],
            convention='Draw-major, chronological starts, Random.sample(range(K), m) in team order including m=K and m=0. Absolute tie tolerance 1e-12 pp.')
    return result

def coverage_distribution():
    # Independent enumeration by dynamic programming. State retains scheduled history, not surviving rows.
    counts=Counter({(0,0,0,0):1})
    for i in range(7,61):
        nxt=Counter()
        for (fail,run,left,right),ways in counts.items():
            if fail<5:
                nxt[fail+1,0,left,right]+=ways
            eligible=(run==2)
            nxt[fail,min(2,run+1),left+int(i<=34 and eligible),right+int(i>=35 and eligible)]+=ways
        counts=nxt
    summaries=[]
    for k in range(6):
        hist=Counter()
        pairs=set()
        for (fail,_,left,right),n in counts.items():
            if fail==k:
                hist[left+right]+=n
                pairs.add((left,right))
        assert sum(hist.values())==comb(54,k)
        assert sorted(hist)==list(range(52-3*k,53-k))
        summaries.append(dict(invalid_decisions=k,configurations=sum(hist.values()),
                              eligible_counts=dict(sorted(hist.items())),half_pairs=len(pairs)))
    halves={}
    for a,b in combinations(range(33,37),2):
        keep=[i for i in range(9,61) if not {a,b}.intersection((i-2,i-1,i))]
        halves[f'{a},{b}']=[sum(i<=34 for i in keep),sum(i>=35 for i in keep)]
    assert halves['33,34']==[24,24] and halves['35,36']==[26,22]
    return dict(assumption='Decision completeness only. Each cell is one scheduled decision among 54.',
                all_positions=summaries,near_split=halves)

def missing_bounds():
    # Identical missing count, marked totals and start means. Missing exit locations differ.
    def lead(base,net):
        gross=None if net is None else (F(net)+F(1,5))/F(499,500)
        return Lead(base,'USDT',gross)
    witnesses=[]
    for gap in (9,10):
        tape={}
        for i in range(7,61):
            x={9:3,10:-3}.get(i,0)
            tape[i]=(lead('A',x),lead('B'+str(i),-x),lead('C',None if gap==i else 0))+(None,)*6
        trace,rows=classify(tape,60)
        s=summarize(rows)
        assert len(rows)==51 and s['original']==0 and s['effect']==(F(1,51) if gap==9 else F(-1,51))
        witnesses.append(dict(missing=gap,complete_starts=len(rows),original=s['original'],effect=s['effect']))
    # Two independently constructed mixed examples with converse signs.
    cross=[]
    for sign in (-1,1):
        tape={}
        for i in range(7,61):
            stage=(i-11)//3%4 if 11<=i<=58 else 3
            letters=['AFGE','ABCE','AFGD','ABCD'][stage]
            prev=tape.get(i-1,EMPTY)
            switching=11<=i<=58 and (i-11)%3==0
            rate=(F(5,4) if stage%2==0 else F(-1))*sign
            tape[i]=tuple(lead(x,rate if switching and prev[k].base!=x else F()) for k,x in enumerate(letters))+(None,)*5
        _,rows=classify(tape,60)
        s=summarize(rows)
        assert (s['effect'],s['fresh_less_repeat'],s['adjusted'])==(0,F(sign,8),F(-sign,416))
        cross.append(dict(mixed=s['fresh_less_repeat'],adjusted=s['adjusted'],effect=s['effect']))
    return dict(missing_placement=witnesses,
                bounded_missing_if_unknown_net_between_minus3_and_plus3=[F(-1,52),F(1,52)],
                mixed_composition=cross)

def verify(tape,trace,rows,stats,null):
    by={t['start']:t for t in trace}
    assert [s.i for s in rows]==[9,11,13,14,18]
    assert [s.m for s in rows]==[2,1,0,0,1]
    assert by[9]['quote_change']['any_match']==1 and by[9]['quote_change']['nearest_match']==0
    assert by[10]['status']=='missing_exit' and by[10]['m']==2
    assert by[12]['status']=='valid_empty'
    assert by[14]['team_masks'][:3]==['F:C','F:B','.']
    assert all(by[i]['invalid']==[15] for i in (15,16,17))
    assert stats['effect']==F(2,25) and stats['without_one_best']==F(-33,2000)
    assert stats['muted_base']=={'A':F(1,75),'B':F(1,15)}
    assert stats['fresh_less_repeat']==F(-499,4000) and stats['pre_fee_effect']==0
    assert null['exact']==dict(n=9,above=4,tie=1,below=4,inclusive_share=F(5,9))
    assert null['variance']==F(499,500)**2*F(43,4050)
    assert stats['expected_equal_count_effect']==F(4099,45000)
    assert stats['adjusted']==F(-499,45000)
    assert (stats['original'],stats['skip'])==(F(-3499,15000),F(-2299,15000))
    # No sampled row may convert missing returns or invalid decisions to zero.
    assert stats['mean_skipped_weight']==F(2,5) and stats['avoided_losses']==3
    assert stats['missed_gains']==1 and stats['mixed_starts']==2
    # Missing exit versus invalid decision, same base in another team, repeated skips, and stale lookback.
    for bad in (None,(),decode('A0 A0 .'),(None,)*8):
        z=dict(tape)
        z[10]=bad
        altered,_=classify(z,18)
        assert [t['status'] for t in altered[1:4]]==['invalid_current','invalid_history','invalid_history']
    alt={i:EMPTY for i in range(7,61)}
    assert summarize([])['effect'] is None and equal_count([]) is None
    for i in (7,9,10,12,15):
        alt[i]=decode('A0 . .')
    t,r=classify(alt,60)
    assert [(s.i,s.m) for s in r]==[(9,1),(10,1),(12,1),(15,0)]
    assert summarize(r[:1])['without_one_best'] is None
    # A valid but unpriced leader remains history. A whole missing packet changes the next two decisions.
    alt[10]=decode('A? . .')
    _,r=classify(alt,60)
    assert [(s.i,s.m) for s in r]==[(9,1),(12,1),(15,0)]
    alt[10]=None
    _,r=classify(alt,60)
    assert [(s.i,s.m) for s in r]==[(9,1),(15,0)]

def tiny_cases():
    # Exhaust all three-slot histories over a miniature grammar. Independent
    # reference uses sets of (team,base) identities, including missing exits.
    states=[None,EMPTY,decode('A? . .'),decode('A:0 . .'),decode('A1 . .'),
            decode('B0 . .'),decode('A0 B1 .'),decode('B1 A0 .'),decode('A0 A0 .')]
    tally=Counter()
    for a,b,c in product(range(len(states)),repeat=3):
        tape={7:states[a],8:states[b],9:states[c]}
        trace,scored=classify(tape,9)
        row=trace[0]
        if c in (0,8):
            tag='invalid_current'
        elif a in (0,8) or b in (0,8):
            tag='invalid_history'
        elif c==1:
            tag='valid_empty'
        else:
            keys={(team,v.base) for j in (7,8) for team,v in enumerate(tape[j]) if v}
            picks=[(team,v) for team,v in enumerate(tape[9]) if v]
            repeated=[(team,v.base) in keys for team,v in picks]
            assert row['m']==sum(repeated)
            tag='missing_exit' if c==2 else 'scored'
            if tag=='scored':
                net=[((100+v.gross)*998-100000)/1000 for _,v in picks]
                counterpart=-sum((v for v,b in zip(net,repeated) if b),F())/len(net)
                assert len(scored)==1 and scored[0].effect==counterpart
        assert row['status']==tag and bool(scored)==(tag=='scored')
        tally[tag]+=1
    assert sum(tally.values())==729
    return dict(tally)

def main():
    tape={i:decode(text) for i,text in BLIND.items()}
    trace,rows=classify(tape,18)
    stats=summarize(rows)
    null=equal_count(rows)
    verify(tape,trace,rows,stats,null)
    return dict(scope='Synthetic starts 7 to 18 only. No starts 19 to 60 supplied. Other six teams verified empty in this example.',
        units='Percentage points unless a share or count. Fractions printed as exact strings.',
        original_tape=BLIND,team_order=TEAMS,status_counts=Counter(t['status'] for t in trace),
        trace=trace,summary=stats,control=null,
        partial_first_half=summarize([r for r in rows if r.i<=34]),
        second_half=summarize([r for r in rows if r.i>=35]),
        miniature_cases=tiny_cases(),additional_synthetic_tests=missing_bounds(),coverage=coverage_distribution())

if __name__=='__main__':
    print(json.dumps(main(),default=str,indent=2))
