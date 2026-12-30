"""Cross-check the sealed rule on separately supplied adversarial paths."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import simulate as m
if __name__=='__main__':
    assert __debug__
    src=m.HERE.parent/'teams/channel_critic/Synthetic.json'
    assert m.sha(src.read_bytes())=='e0eb6266d39a023a8a3b759740522d923b9de643cd5f5cce79f13a8f12596883'
    raw=json.loads(src.read_bytes())
    assert raw['plan_sha256']==m.PLAN and len(raw['cases'])==raw['count']==42
    start=raw['start']//m.H
    assert start*m.H==raw['start']
    failed=[]
    for name,q in raw['cases'].items():
        end=start+q['end_hour']
        data={k:{i:m.Bar(*raw['default_bar']) for i in range(start-126,end)}for k in q['names']}
        for sym,h,bar in q['edits']:
            if bar is None:data[sym].pop(start+h,None)
            else:data[sym][start+h]=m.Bar(*bar)
        policy=m.POLICIES[q['cost']]
        bench={k:m.passive(v,policy,start,end)for k,v in data.items()}
        x,y=m.run(data,m.signals(data,start,end),q['rule'],policy,start,end,q['names'],bench)
        expected=q['expected']['comparison']
        if m.encoded(x)!=m.encoded(expected):
            bad=[k for k in x if x[k]!=expected.get(k)]
            failed.append([name,bad])
    print('tested',raw['count'],'failed',failed)
    payload=dict(oracle=m.sha(src.read_bytes()),crosscheck=m.sha(Path(__file__).read_bytes()),
                 implementation=m.sha((m.HERE/'simulate.py').read_bytes()),cases=raw['count'],failed=failed)
    if failed:
        m.keep(m.HERE/'Challenge-diff.json',payload,True)
        raise SystemExit(1)
    print(m.keep(m.HERE/'Challenge.json',payload,True))
