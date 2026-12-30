"""Synthetic stream through the sealed selector. Only pass counts printed."""
import sys
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import later

assert later.freeze('verify')
results=Counter()


def test(sample):
    start,boundary,end,minutes=later.clock(sample)
    zero=later.SOURCES[sample]
    first=boundary+5
    assert end-first==16*60
    streams=[]
    def insert(h,group,comment='ordinary',blocked=False):
        t=NS(ts=h,pool=group,mint=group,token_2022=False,slot=len(streams),idx=0)
        streams.append((t,dict(tag='canonical',comment=comment,blocked=blocked)))
    for group in range(3):
        insert(zero+1,group,'previous')
        insert(start-1,group,'excluded')
        for minute in range(5):
            insert(start+minute*60+59,group,'selection')
        insert(end,group,'excluded')
    # Gap event updates the predecessor even though the buy window has not begun.
    insert(first-1,0,'gap')
    insert(first,0,'bad_first',True)
    insert(first+1,0,'next')
    insert(first+60,0,'window_two')
    # The last included second falls into the first window.
    insert(first+59,1,'last_buy_second')
    insert(first+60,1,'next_minute')
    insert(end-1,1,'last_deadline_second')
    # No purchase reference at all for this pool. A subsequent sale reference
    # cannot be used to invent a buy.
    insert(first+120,2,'after_missing')
    stream=sorted(streams,key=lambda e:e[0].ts)
    expected={'bad_first':'gap','window_two':'next',
              'last_buy_second':'selection','next_minute':'last_buy_second',
              'last_deadline_second':'next_minute','after_missing':'selection'}
    class Point: pass
    def observe(prev,current):
        assert expected.pop(current['comment'])==prev['comment']
        results['matched_expected_predecessors']+=1
        if current['blocked']:
            return 'blocked'
        return Point()
    reader=NS(m=NS(Snapshot=Point),past=NS(canon=lambda row,info:'kept'),observation=observe)
    totals={'attempts':len(stream)}
    archive=dict(summary=dict(all_labels={'canonical':len(stream)}),
                 events=totals,filters={'kept':len(stream)})
    def source(_):
        return stream,totals,lambda row,info:info,archive,zero,None,reader
    standin=NS(bars=lambda:{t:i+1 for i,t in enumerate(minutes)})
    with patch.object(later,'inputs',source),patch.dict(sys.modules,{'track_v2':standin}):
        selected,marks,context,_=later.collect(sample)
    assert not expected
    assert context['quality']=={'blocked':1,'usable':5,'absent':42}
    assert marks==list(range(1,17))
    assert selected[0]['records'][0]==(first,'blocked')
    assert selected[1]['records'][0][0]==first+59
    assert selected[1]['records'][15][0]==end-1
    assert selected[2]['records'][0]==(None,'absent')
    results['first_invalid_preserved']+=1
    results['missing_buy_preserved']+=1
    results['last_included_second_priced']+=1
    results['last_excluded_second_ignored']+=1
    results['expected_sol_keys']+=len(marks)


for sample in ('opening','late'):
    test(sample)
print(json.dumps(dict(results),sort_keys=True,indent=2))
