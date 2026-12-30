"""Offline matched-control diagnostics. Inputs restricted to the later frozen quote file.
Block formation sees only timestamp, symbol, team and YES count.
--save exclusively creates r3.json, --verify checks reproducibility.
"""
import hashlib, json, sys
from collections import defaultdict, Counter
from datetime import datetime,timezone
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from statistics import mean,median

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[2]/'work/pip-market-qa/check-c2.json'
SHA='9480fcd304a24fc6ee41468462ddc38bd0a0b4bac14e1f64c726b2be7ff78398'

def header(e):
    return {k:e[k] for k in ('at','symbol','team','yes')}

def design(signals, omit=()):
    by_t=defaultdict(list)
    ids=set()
    for e in signals:
        assert set(e)=={'at','symbol','team','yes'}
        assert type(e['yes']) is int and 0<=e['yes']<=12
        key=(e['at'],e['symbol'])
        assert key not in ids
        ids.add(key)
        if e['symbol'] not in omit:
            by_t[e['at']].append(e)
    return {t:sorted(block,key=lambda v:v['symbol']) for t,block in sorted(by_t.items())}

def outcomes(events,asof):
    result={}
    for r in events:
        assert r['at']<=asof
        if r['state']=='waiting':
            assert all(r[k] is None for k in ('mark','change','bid','edge','btc'))
            continue
        assert r['state']=='measured' and r['mark']<=asof
        assert 900<=r['mark']-r['at']<=1080 and r['ask']>0 and r['bid']>0
        val=100*(.998*r['bid']/r['ask']-1)
        assert abs(val-r['change'])<1e-10
        result[r['at'],r['symbol']]=(val,r['mark'],r['btc'])
    return result

def side(e,kind):
    if kind=='score': return e['yes']>=11
    if kind=='flag': return e['yes']>=10
    if kind=='team': return e['team']!='majors'
    raise ValueError(kind)

def compare(blocks,marks,kind):
    out=[]
    denominators=Counter({'starts':len(blocks),'matched':0,'no_support':0,
                          'matched_unresolved':0,'complete_starts':0,'matched_resolved':0})
    def key(e): return (e['at'],e['symbol'])
    for t,block in blocks.items():
        left=[r for r in block if side(r,kind)]
        right=[r for r in block if not side(r,kind)]
        complete=all(key(e) in marks for e in block)
        denominators['complete_starts']+=complete
        if not (left and right):
            denominators['no_support']+=1
            continue
        denominators['matched']+=1
        if not complete:
            denominators['matched_unresolved']+=1
            continue
        denominators['matched_resolved']+=1
        def val(rows): return mean(marks[key(e)][0] for e in rows)
        def syms(rows): return [e['symbol'] for e in rows]
        def edge(rows): return mean(marks[key(e)][0]-marks[key(e)][2] for e in rows)
        stamps=[marks[key(e)][1] for e in block]
        assert len({marks[key(e)][2] for e in block})==1
        assert abs((val(left)-val(right))-(edge(left)-edge(right)))<1e-10
        out.append(dict(start=t,utc=datetime.fromtimestamp(t,timezone.utc).isoformat(),
                        end=max(stamps),exit_spread_seconds=max(stamps)-min(stamps),
                        left=syms(left),right=syms(right),difference_pp=val(left)-val(right),
                        left_mean_pct=val(left),right_mean_pct=val(right),
                        pooled_mean_pct=val(block),left_minus_pooled_pp=val(left)-val(block)))
    diffs=[r['difference_pp'] for r in out]
    valid=bool(out) and not denominators['matched_unresolved']
    return dict(status='observed' if valid else ('unresolved' if denominators['matched_unresolved'] else 'unsupported'),
                counts=denominators,blocks=out,mean_pp=mean(diffs) if valid else None,
                median_pp=median(diffs) if valid else None,
                left_minus_pooled_pp=mean(r['left_minus_pooled_pp'] for r in out) if valid else None,
                positive_starts=sum(d>0 for d in diffs) if valid else None,
                left_count=sum(len(r['left']) for r in out),right_count=sum(len(r['right']) for r in out),
                mutually_disjoint=all(a['end']<=b['start'] for a,b in combinations(out,2)) if valid else None)

def matrix_rank(rows):
    # Exact row reduction, no model fitted.
    pivots={}
    for line in rows:
        a=list(map(Fraction,line))
        for i in sorted(pivots):
            if a[i]:
                a=[x-a[i]*y for x,y in zip(a,pivots[i])]
        k=next((i for i,x in enumerate(a) if x),None)
        if k is not None:
            pivots[k]=[x/a[k] for x in a]
    return len(pivots)

def additive_support(blocks,marks):
    # Omit any unresolved block as a whole from this descriptive design-rank check.
    rows=[e for t,b in blocks.items() if all((t,v['symbol']) in marks for v in b) for e in b]
    syms=sorted({e['symbol'] for e in rows})
    ts=sorted({e['at'] for e in rows})
    base=[[int(e['symbol']==s) for s in syms]+[int(e['at']==t) for t in ts] for e in rows]
    rank=matrix_rank(base)
    return dict(n=len(rows),rank_asset_time=rank,
                rank_adding_yes=matrix_rank([b+[e['yes']] for b,e in zip(base,rows)]),
                rank_adding_high=matrix_rank([b+[int(e['yes']>=11)] for b,e in zip(base,rows)]))

def repeated_pairs(blocks,marks):
    # A repeated pair permits differencing both asset and common start effects.
    pairs=defaultdict(list)
    for t,b in blocks.items():
        for a,c in combinations(b,2):
            key=(a['symbol'],c['symbol'])
            pairs[key].append((t,a['yes']-c['yes'],int(a['yes']>=11)-int(c['yes']>=11)))
    out=[]
    for (a,b),history in pairs.items():
        for (t,score,high),(u,score2,high2) in combinations(history,2):
            if not all((s,x) in marks for s in [t,u] for x in [a,b]): continue
            diff=(marks[u,a][0]-marks[u,b][0])-(marks[t,a][0]-marks[t,b][0])
            out.append(dict(pair=[a,b],first=t,last=u,score_change=score2-score,
                            threshold_change=high2-high,change_in_gap_pp=diff))
    return dict(n=len(out),changes_yes=sum(bool(v['score_change']) for v in out),
                changes_threshold=sum(bool(v['threshold_change']) for v in out),pairs=out)

def ensure_rejected(fn):
    try: fn()
    except AssertionError: return
    raise AssertionError('invalid synthetic fixture accepted')

def tests(headers,events,marks,asof):
    valid=design(headers)
    assert valid==design([header(dict(e,bid=-8,mark=-2,change=999)) for e in reversed(events)])
    ensure_rejected(lambda:design(headers+headers[:1]))
    ensure_rejected(lambda:design(events))
    first=next(e for e in events if e['state']=='measured')
    for bad in (899,1081):
        ensure_rejected(lambda:outcomes([dict(first,mark=first['at']+bad)],asof))
    ensure_rejected(lambda:outcomes([first],first['mark']-1))
    unsupported=compare(valid,marks,'flag')
    assert unsupported['status']=='unsupported' and unsupported['mean_pp'] is None
    normal=compare(valid,marks,'score')
    no_one=marks.copy()
    chosen=normal['blocks'][0]
    del no_one[chosen['start'],chosen['left'][0]]
    censored=compare(valid,no_one,'score')
    assert censored['status']=='unresolved' and censored['mean_pp'] is None
    assert censored['counts']['matched']==normal['counts']['matched']
    assert compare(design(headers,('TAOUSDT','BTCUSDT')),marks,'score')['mean_pp'] is None
    # Even a subsecond mismatch in start keys must not create a match.
    x=dict(at=3.,symbol='X',yes=10,team='a')
    y=dict(at=3.001,symbol='Y',yes=11,team='b')
    assert compare(design([x,y]),{},'score')['status']=='unsupported'

def main():
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest()==SHA
    obj=json.loads(SOURCE.read_bytes())
    events=obj['events']
    headers=[header(e) for e in events]
    plans={'all':design(headers),'BTC_and_TAO':design(headers,('BTCUSDT','TAOUSDT'))}
    for name in sorted({e['symbol'] for e in headers}):
        plans[name]=design(headers,(name,))
    marks=outcomes(events,obj['metrics']['as_of'])
    assert len(headers)==23 and len(marks)==20 and len(plans)==12
    tests(headers,events,marks,obj['metrics']['as_of'])
    out=dict(input_sha256=SHA,events=len(headers),measured=len(marks),
             selected_without_vote_record=0,below_ten=sum(e['yes']<10 for e in headers),
             flag_vs_below_ten=compare(plans['all'],marks,'flag'),omissions={})
    for name,plan in plans.items():
        out['omissions'][name]=dict(score=compare(plan,marks,'score'),
                                    extra_teams=compare(plan,marks,'team'),
                                    support=additive_support(plan,marks),
                                    double_matches=repeated_pairs(plan,marks))
    all_stats=out['omissions']['all']
    assert all_stats['score']['counts']['matched']==3
    assert all_stats['score']['mutually_disjoint'] and all_stats['score']['positive_starts']==3
    assert all_stats['extra_teams']['counts']['matched']==4
    no_tao=out['omissions']['TAOUSDT']
    assert no_tao['score']['positive_starts']==0 and no_tao['score']['mean_pp']<0
    assert no_tao['extra_teams']['mean_pp']<0 and no_tao['double_matches']['changes_yes']==0
    assert no_tao['support']['rank_asset_time']==no_tao['support']['rank_adding_high']
    return out

if __name__=='__main__':
    if not __debug__: raise ValueError('Enable assertions')
    data=main()
    encoded=(json.dumps(data,sort_keys=True,allow_nan=False,indent=2)+'\n').encode()
    dest=HERE/'r3.json'
    if sys.argv[1:]==['--save']:
        with dest.open('xb') as f: f.write(encoded)
    elif sys.argv[1:]==['--verify']:
        assert dest.read_bytes()==encoded
        print('Verified source, matched comparisons, additive support, omissions and censoring tests.')
    elif not sys.argv[1:]: sys.stdout.buffer.write(encoded)
    else: raise ValueError('Use --save, --verify or no argument')
