"""Independent final checks on the immutable public discovery experiment."""
from pathlib import Path
from hashlib import sha256
import json,runpy,sys
from collections import Counter
HERE=Path(__file__).resolve().parent
ONE=HERE/'first'
def h(p):return sha256(p.read_bytes()).hexdigest()
def need(ok):
    if not ok:raise ValueError('incomplete or inconsistent stream')
def unique(pairs):
    need(len(pairs)==len(dict(pairs)))
    return dict(pairs)
def read(name):return json.loads((ONE/name).read_bytes(),object_pairs_hook=unique)
def inspect():
    config=read('Research.json')
    controls=json.loads((HERE/'Preflight.json').read_bytes())
    need(controls['pass'] is True and controls['normal']==12 and controls['before_DENY']==1)
    need(config==dict(controls['config'],start_us=config['sealed_us']+4_000_000,
        sealed_us=config['sealed_us'],until_us=config['sealed_us']+604_000_000))
    need(config['reader']==h(HERE.parent/'study/release.py') and
         config['universe']==h(HERE/'headroom.py') and config['chooser']==h(HERE/'allocation.py')
         and config['registered']==h(HERE/'Hypothesis.md'))
    data=read('Discovery.json')
    prior=h(ONE/'Research.json')
    cases=[]
    for i in range(1,4):
        k='Block%d.json'%i
        r=read(k)
        need(r['previous']==prior and len(r['events'])==4)
        cases.extend(r['events'])
        prior=h(ONE/k)
    need(len(cases)==12 and data['events']==cases and prior==data['end'])
    counts=data['activity']
    need(set(counts)<={'listing','dex_quotes','gecko_lists'} and sum(counts.values())<=120)
    ok_transport=(data['http']=={k+'_200':v for k,v in counts.items()} and not data['rejections']
                  and not data['issues'] and data['halt'] is None)
    last=0;last_ns=0;old=set();research=set();reserved=set();advancements=[];clips=[]
    flags={'coin','pool','valid','tier','canonical','direct','ready','surge'}
    all_valid=True; absent=False
    calls=0
    for p,c in enumerate(cases,1):
        need(type(c['position']) is int and c['position']==p)
        if c['rows'] is None:
            absent=True;all_valid=False;continue
        need(not absent and set(c)=={'position','state','health','start_us','start_ns','finish_us','finish_ns','rows','baseline','chosen','edges'})
        need(all(type(c[k])is int for k in ('start_us','start_ns','finish_us','finish_ns','edges')))
        need(last<c['start_us']<=c['finish_us']<config['until_us'] and config['start_us']<=c['start_us'])
        need(last_ns<c['start_ns']<=c['finish_ns'] and c['finish_ns']-c['start_ns']<30_000_000_000)
        need(c['finish_us']-c['start_us']<30_000_000)
        last,last_ns=c['finish_us'],c['finish_ns']
        status=c['health']
        need(c['state']==status['state'] and c['state'] in ('selected','partial','empty') and status['invalid']==0)
        calls+=status['reads']
        b,a,rows=c['baseline'],c['chosen'],c['rows']
        need(len(b)==len(a)==status['ranked']==status['selected']<=3 and
             len(set(a))==len(a) and len(set(b))==len(b) and (c['state']=='empty')==(not b))
        need(all(type(i)is int for i in b+a) and status['slots']==','.join(str(z+1) for z in range(len(b))))
        need(all(set(r)==flags and r['valid'] is True for r in rows))
        tokens={r['coin']:r for r in rows}
        need(len(tokens)==len(rows)==len({r['pool']for r in rows}))
        need(set(a+b)<=set(tokens))
        changes=[i for i in range(len(b)) if a[i]!=b[i]]
        need(len(changes)<=1)
        if changes:
            i=changes[0]
            v,t=tokens[b[i]],tokens[a[i]]
            need(i>0 and b[i] in old and b[i] not in reserved and a[i] not in research and a[i] not in b)
            need(not (v['surge'] or v['ready'] or v['tier']==3) and
                t['valid'] and t['canonical'] and t['tier']>=max(1,v['tier']) and (t['direct'] or not v['direct']))
            advancements.append(dict(position=p,source=c['state'],coin=a[i],slot=i+1))
        reserved.update(k for k in b if tokens[k]['surge'] or tokens[k]['ready'] or tokens[k]['tier']==3)
        old.update(b);research.update(a)
        need(old<=research)
        clips.append(dict(position=p,full=c['state']!='partial',slots=len(b),n=len(rows),base_ready=sum(tokens[k]['ready'] for k in b),
                     test_ready=sum(tokens[k]['ready'] for k in a),base_canonical=sum(tokens[k]['canonical']for k in b),
                     test_canonical=sum(tokens[k]['canonical']for k in a)))
    outcome=runpy.run_path(str(HERE/'allocation.py'))['evaluate'](cases)
    observed=[dict(position=r['position'],slot=r['slot'],source=r['source']) for r in advancements if r['coin'] not in old]
    need(len(observed)==outcome['additional']==len(research-old) and outcome['control_lost']==0)
    complete=all_valid and ok_transport and calls==sum(counts.values()) and len(clips)==12
    outcome.update(complete_paired_stream=complete,no_extra_screen_reads=bool(ok_transport and calls==sum(counts.values())),
        added_by_position=observed,full_source=sum(c['full']for c in clips),quality=clips,actual_calls=counts,
        unique_pass=bool(complete and len(observed)>=2),market_credit=0,profit_estimate=None,
        hashes={p.name:h(p) for p in ONE.glob('*.json')})
    return outcome
if __name__=='__main__':
    data=inspect()
    path=HERE/'Outcome.json'
    raw=(json.dumps(data,ensure_ascii=True,indent=1,sort_keys=True)+'\n').encode()
    if sys.argv[1]=='seal':
        with path.open('xb')as f:f.write(raw)
    need(path.read_bytes()==raw)
    print({k:v for k,v in data.items() if k not in ('positions_by_case','quality','hashes')})
    print(h(path))
