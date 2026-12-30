"""End-of-study entry point. Inputs are the fourteen explicitly released Depth packets only."""
from depth_contract import bind
from depth_bounds import pair
from path_choice import Entry,Opening,Case,choice,run,require,TIMES,NAMES
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json

NEEDED=tuple(str(i)+side for i in TIMES for side in ('a','b'))
LOCK={"Path-choice.md":"056fff5fac206fd34a17cb65ea8e9f885e943c8f50b184aada2ec66f3d7b10f5","path_choice.py":"3bafe591630f68879b5483fe57e0625e4535223fae78767601a4644cc1d83647","path_choice_test.py":"d1fa74b051ff3c401e9978e82238ac53dc0a137a9aa30b79a9768e1ec9845815","Path-choice-synthetic.md":"c0c1c88b73bfd7cbcef35229acfb75ac63c55203acefdcece3f7a6e76d753c3e","depth_bounds.py":"871dc2f21136fd62659729aa706ddd37e440bdecb8a70f27bab7187958c62c2b","depth_contract.py":"f306347ce56c1b69c3079dc2a8135a1c12b0b9b290f3f72bc105ebe825c9ada9"}

def check_source():
    location=Path(__file__).resolve().parent
    for name,digest in LOCK.items():
        require(sha256((location/name).read_bytes()).hexdigest()==digest,'changed fixed source')

def project(inputs):
    """Receives only validated opening banks."""
    require(set(inputs)=={str(i)+'a'for i in TIMES},'opening-only input expected')
    by_key={}
    for i in TIMES:
        a=inputs[str(i)+'a']
        unobserved=dict(slot=str(i)+'b',clock=None,bank=None)
        for coin in NAMES:
            direct,via=(pair(a,unobserved,coin,v)for v in (False,True))
            opening=Opening(Entry(direct['buy'],direct['same']),Entry(via['buy'],via['same']))
            by_key[i,coin]=opening
    return by_key

def final_rows(packets):
    check_source()
    packets=tuple(packets)
    require(tuple(v[0]for v in packets)==NEEDED,'all expected later releases required in order')
    frames,hashes=bind(packets)
    projected=project({k:v for k,v in frames.items()if k.endswith('a')})
    openings=[Case(i,c,z,(None,None))for(i,c),z in projected.items()]
    commit=run(openings)['opening_digest']
    opening_hashes={k:v for k,v in hashes.items()if k.endswith('a')}
    selection=sha256(json.dumps([opening_hashes,commit],sort_keys=True).encode()).hexdigest()
    events=[]
    count=Counter()
    for i in TIMES:
        a,b=frames[str(i)+'a'],frames[str(i)+'b']
        for coin in NAMES:
            initial=projected[i,coin]
            ends=[]
            for j,entry in enumerate((initial.direct,initial.via)):
                detail=pair(a,b,coin,bool(j))
                require(detail['token']==coin and detail['role']==('via WSOL'if j else 'direct'),'identity')
                require(entry==Entry(detail['buy'],detail['same']),'opening changed with future record')
                count['scheduled']+=1
                if entry.acquired is None:
                    count['purchase_unavailable']+=1
                else:
                    count['entry_measured']+=1
                    if entry.immediate is None:count['reverse_unavailable']+=1
                    else:count['eligible']+=1
                    if detail['later'] is None:count['timed_unavailable_after_buy']+=1
                    else:
                        count['timed_priced_after_buy']+=1
                        if entry.immediate is None:count['timed_without_opening_reverse']+=1
                        else:count['timed_on_eligible']+=1
                ends.append(detail['later'])
            events.append(Case(i,coin,initial,tuple(ends)))
    actual=run(events)
    require(actual['opening_digest']==commit,'noninterference')
    require(count['scheduled']==42 and count['entry_measured']+count['purchase_unavailable']==42,'scope')
    require(count['entry_measured']==count['eligible']+count['reverse_unavailable'],'opening coverage')
    require(count['entry_measured']==count['timed_priced_after_buy']+count['timed_unavailable_after_buy'],'exit coverage')
    require(count['timed_priced_after_buy']==count['timed_on_eligible']+count['timed_without_opening_reverse'],'roll forward')
    actual.update(opening_source_digest=selection,path_coverage=dict(count),
        unavailable_openings=sum(frames[k]['bank']is None for k in NEEDED if k.endswith('a')),
        unavailable_endings=sum(frames[k]['bank']is None for k in NEEDED if k.endswith('b')),
        included_receipts=hashes,
        scope='Seven scheduled times, 21 separate token-time examples and 42 route records. No fills.')
    return actual
