"""Three sources. Validate dimensions, monetary fields and every movement between categories."""
from pathlib import Path
from itertools import product
import json,hashlib
W=Path(__file__).parent
B=W.parent
R=B/'teams'/'dated_replica'
def read(file,expected):
    b=file.read_bytes()
    assert hashlib.sha256(b).hexdigest()==expected
    return json.loads(b)
def test():
    assert __debug__
    now=read(W/'Dated-2.json','3e21ac5868dda20a95e7f0ab222c079a829b9735011fcb285a6da9d0d360248c')
    assert now['rate']==5080 and now['seal']=='19fd515d8868608872bfd130118b78dfa96cde7808eaa76b41c98506acbd1362'
    total=0
    counts={}
    seen=set()
    for k,ori,pin,peer,digest in [
         ('late','pump_trial/Replay.json','d3c9388f5bec702928248188001385fa1f6453d53e192e214ef40b53b638a93a','late','69a2761b8e95de17f14c0124754ce2a1e0c9bd7e84cb2816bb41ecb736fa3625'),
         ('early','opening_trial/Replay-2.json','db622475f436c4e77f9b894ac374541ba134d0ae2a4a73ec4a611f5fda7af864','opening','123dc4e3cedb502e2408dfa6da7b5c34d55d845ecb8d6b24b9bb7b250852ce13')]:
        dec=read(B/ori,pin)['results']
        review=read(R/(peer+'.json'),digest)
        changed=0
        x=now['periods'][k]
        assert x['summary']==dec['summary'] and x['prices']==review['marks_micro']
        all_s=set(product((420000,620000),('reference','standard','stress'),('target','target_bridge','reuse')))
        def idx(c): return c['input'],c['case'],c['accounts']
        assert len(review['scenarios'])==36
        assert len(review['transitions'])==len(x['scenarios'])==len(dec['scenarios'])==18
        for rate,entries in [(2575,dec['scenarios']),(5080,x['scenarios'])]:
            assert {idx(c)for c in entries}==all_s
            for q in entries:
                pair=[z for z in review['scenarios']if z['rent']==rate and idx(q)==idx(z)]
                assert len(pair)==1
                for a in ('single','coverage'):assert q[a]==pair[0][a],(k,idx(q),a)
                n=q['coverage']['opportunities']
                total+=n
                s=q['single']
                assert s['result']=='priced' or ('returned' not in s and 'spendable' not in s)
                if rate==5080:
                    change=next(z for z in review['transitions']if idx(q)==idx(z))
                    assert change['all_outcomes']==q['transitions']
                    assert sum(q['transitions'].values())==n
                    changed+=sum(t for label,t in q['transitions'].items() if label not in ('capacity to capacity',)and label.endswith('to capacity'))
                    base=next(z['single']for z in dec['scenarios']if idx(q)==idx(z))
                    value=base['economic']-s['locked'] if base['result']=='priced' and s['result']=='capacity' else None
                    assert q['hypothetical_if_ignored']==value
                seen.add((k,rate,idx(q)))
        counts[k]=changed
    assert total==85824 and len(seen)==72
    return dict(assumptions=len(seen),modeled_cases=total,periods=2,individual_choices=2,transitions=36,
                additional_capacity_rejections_among_repeated_scenarios=counts,
                comparison='Single outcomes, coverage values and transitions identical to independent reconstruction',
                rate_5080='3e21ac5868dda20a95e7f0ab222c079a829b9735011fcb285a6da9d0d360248c',discrepancies=0)
if __name__=='__main__':
    report=(json.dumps(test(),indent=2)+'\n').encode()
    p=W/'Comparison.json'
    if p.exists():assert p.read_bytes()==report
    else:
        with p.open('xb') as f:f.write(report)
    print(hashlib.sha256(report).hexdigest(),report.decode())
