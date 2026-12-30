"""Only anonymous public counters. Never import or run the operator's collector."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import sys,json

HERE=Path(__file__).resolve().parent
OP=HERE.parents[1]/'operator'
START=17738
PINS={
    'observe.py':'acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d',
    'Protocol.md':'61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb',
    'First.json':'ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517',
    'screens/17738.json':'060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d',
}


def pack(data):
    return (json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def module(path):
    return run_path(str(HERE/(path+'.py')))


def controls(m):
    checks={}
    for part,f,n in (('critic/challenge','bounds',166),('critic/window','window',31),
                     ('reversal/witness',None,6),('reversal/sparse','read',61)):
        test=module(part)['tests']
        checks[part]=test(m[f]) if f else test()
        assert checks[part]==n
    return checks


def summarize(m,rows,start,count):
    group=m['window'](rows,start,count)
    observations=[m['read'](x) for x in rows]
    by_cycle={}
    totals={k:0 for k in m['KEYS']}
    for cycle,*v in observations:
        tags=dict(zip(m['KEYS'],v,strict=True))
        for k,val in tags.items():
            totals[k]+=val
        by_cycle[cycle]=dict(**tags,unmarked_50=m['bounds'](*v))
    return dict(observed_slots=len(observations),totals=totals if observations else None,
                cycles={str(i):by_cycle.get(i) for i in range(start,start+count)},
                unmarked_50=dict(raw=group['raw'],unique=group['unique']),
                gaps=group['gaps'],price_feasibility_observed=None,
                reverse_minimum=None,fees=None,rent=None,realized_profit=None)


def first(m):
    for k,h in PINS.items():
        assert digest(OP/k)==h,k
    summary=json.loads((OP/'First.json').read_bytes())
    assert type(summary['cycle']) is int and summary['cycle']==START
    try:
        m['read'](summary)
    except ValueError:
        assert 'row_counts' not in summary
    else:
        raise AssertionError('Different summary accepted as a screen')
    screen=json.loads((OP/f'screens/{START}.json').read_bytes())
    assert m['read'](screen)==(START,3,0,0,0)
    return summarize(m,[screen],START,1)


def final_window(m,rows):
    original=first(m)
    assert pack(original)==(HERE/'First.json').read_bytes()
    result=summarize(m,rows,START,12)
    assert result['cycles'][str(START)]==original['cycles'][str(START)]
    # Reconstruct tight summed intervals from independent row assignments.
    table=module('critic/challenge')['_possibilities']()
    totals=[{0},{0}]
    for screen in rows:
        _,matched,h,e,v=m['read'](screen)
        # Above 3 marks unique assignment is impossible and the raw
        # occupancy possibilities stabilize once all three rows can be hit.
        local=table[matched,h,e,min(v,6)]
        for i,options in enumerate(local):
            totals[i]={a+b for a in totals[i] for b in options}
    for key,options in zip(('raw','unique'),totals,strict=True):
        expected=(min(options),max(options)) if options else None
        assert expected==result['unmarked_50'][key]
    result['possible_after_warning_and_further_checks']={
        k:(0,interval[1]) if interval else None for k,interval in result['unmarked_50'].items()}
    return result


def release_rows(m):
    receipt=HERE.parent/'dataset/Receipt.json'
    assert digest(receipt)=='3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f'
    stamps=json.loads(receipt.read_bytes())['files']
    rows=[]
    for cycle in range(START,START+12):
        path=f'screens/{cycle}.json'
        blob=(OP/path).read_bytes()
        assert sha256(blob).hexdigest()==stamps[path]
        i,*counts=m['read'](json.loads(blob))
        assert i==cycle
        rows.append(dict(cycle=i,row_counts=dict(zip(m['KEYS'],counts,strict=True))))
    return rows


def no_denominator(totals):
    # The warning rate among half-USDC price comparisons has no denominator.
    if totals['pair_50'] or totals['pair_82'] or totals['cost_veto']:
        raise ValueError('A covered size or warning needs a new interpretation')
    return dict(matched_without_either_size_count=totals['matched'],
                covered_50_warning_fraction=None,covered_50_price_pass_fraction=None,
                attempted_50=None,attempted_82=None,distinct_assets=None)


def build():
    m=module('bounds')
    checks=controls(m)
    rows=release_rows(m)
    projected=[m['read'](r) for r in rows]
    result=final_window(m,rows)
    assert result['totals']==dict(matched=31,pair_50=0,pair_82=0,cost_veto=0)
    assert result['observed_slots']==12 and result['gaps']==[]
    assert result['unmarked_50']==dict(raw=(0,0),unique=(0,0))
    witness=module('critic/witness')['tests'](projected,result['unmarked_50'])
    capacity=module('reversal/capacity')['tests'](projected)
    assert (witness,capacity)==(15,1)
    return dict(period=[START,START+11],observed=result,
                missing=no_denominator(result['totals']),synthetic_checks=checks,
                release_checks=dict(witness=witness,capacity=capacity),
                study='release counters only',live_authority=False)


FILES=('Owners.json','Plan.md','Handoffs.md','Method.md','First-check.md','First.json',
       'bounds.py','verify.py','Review.md','Result.json',
       'critic/challenge.py','critic/witness.py','critic/window.py',
       'reversal/capacity.py','reversal/Source.md','reversal/sparse.py','reversal/witness.py')


def release():
    return dict(files={k:digest(HERE/k) for k in FILES},
                receipt=digest(HERE.parent/'dataset/Receipt.json'))


if __name__=='__main__':
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site
            and sys.flags.isolated and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S, no arguments')
    assert pack(release())==(HERE/'Release.json').read_bytes()
    result=build()
    assert pack(result)==(HERE/'Result.json').read_bytes()
    print('PASS',result['period'],result['observed']['totals'],
          'synthetic checks',sum(result['synthetic_checks'].values()),
          'release checks',sum(result['release_checks'].values()))
