"""Recheck the actual registration and immutable event files without market or account access."""
from pathlib import Path
import json,sys,runpy,hashlib,os
from collections import Counter
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
REG='7d3f8b0e2c73f1fa41258b45dc6e964b491fd3e39bb415ebd13525d9bc8372a5'
GATE='3d244019b19c1ac3ab79e67ea5bb35de09833065b2b5dc9f76132d10a03d72fb'
def need(c):
    if not c:raise ValueError('do not count an unreconciled sample')
def digest(b):return hashlib.sha256(b).hexdigest()
def read(path):return json.loads(path.read_bytes())
def encode(x):return (json.dumps(x,sort_keys=True,allow_nan=False,indent=1)+'\n').encode('ascii')
def check():
    p=HERE/'one'
    files={f.name:f.read_bytes()for f in p.glob('*.json')}
    seals=read(HERE/'ObservedHashes.json')
    need(digest((HERE/'Preflight.json').read_bytes())==GATE)
    g=read(HERE/'Preflight.json')
    need(g['trade_permission'] is False and g['cases']==16 and g['wrong_branches']==[])
    need(seals=={n:digest(v)for n,v in files.items()} and seals['Research.json']==REG)
    for item in g['checks'].values():
        for file,expected in item['proof'].items():
            need(digest((ROOT/file).read_bytes())==expected)
    need(digest((HERE/'observe.py').read_bytes())==g['launcher'])
    for file,expected in g['pins'].items():need(digest((HERE/file).read_bytes())==expected)
    research,observed,detail=[json.loads(files[k+'.json']) for k in ('Research','Observations','Detail')]
    need('synthetic' not in research and detail['authorization'] is False)
    first=ROOT/'dataset/sixty'
    exp=runpy.run_path(str(first/'release4.py'))['expected']()
    need(exp==g['release'])
    trace=runpy.run_path(str(first/'audit.py'))['check'](files,exp,seals=seals)
    need(trace['ok'] and not trace['errors'] and trace['seals_verified'])
    second=runpy.run_path(str(ROOT/'evidence50/sixty/second.py'))
    checked=second['calculate'](*[files[k+'.json']for k in ('Research','Observations','Detail')],
          [files['Round'+str(i)+'.json']for i in (1,2,3)],
          [files['Cut%02d.json'%cut['position']]for cut in detail['cuts']])
    schedule=runpy.run_path(str(ROOT/'ideas/sixty/lead/audit.py'))['audit'](observed,detail,research)
    need(not checked['synthetic'] and checked['credit']==0 and checked['live_authority']is False)
    need(checked['assigned']==schedule['assigned'] and len(observed['cycles'])==12)
    legs=Counter(r['kind'] for r in detail['requests'])
    need(legs==checked['requests'])
    seen=set()
    first_rows=[]
    totals=Counter()
    attempts=Counter()
    assignments=0
    for c in observed['cycles']:
        for row in c['rows'] or []:
            j=(c['position'],row['slot'])
            totals['chosen']+=1
            if row['coin']not in seen:
                first_rows.append(j)
                seen.add(row['coin'])
            else:
                totals['repeated']+=1
                need(not row['preflight'])
            if row['preflight'] is True:
                assignments+=1
                need(row['amount']==600000 and j in first_rows)
                attempts[(row.get('attempt') or {}).get('reason','no_result')]+=1
    need(assignments==checked['assigned'])
    first_set=set(first_rows)
    reasons=Counter()
    actual=Counter()
    alternate=Counter()
    for d in detail['diagnostics']:
        if (d['position'],d['slot'])in first_set:
            reasons[d['reason']]+=1
            actual[str(d['target_8'])]+=1
            alternate[str(d['target_10'])]+=1
    statuses=Counter(str(x['status']) for x in detail['requests'])
    stages=Counter(str(s.get('health',{}).get('state'))for s in detail['screens'])
    cuts={k:seals[k]for k in seals if k.startswith('Cut')}
    core=dict(positions=len(observed['cycles']),original_cuts=len(cuts),requests=dict(legs),
        stages=dict(stages),jupiter_status=dict(statuses),first=len(seen),first_causes=dict(reasons),
        targets_eight=dict(actual),targets_reference=dict(alternate),totals=dict(totals),
        assigned=assignments,attempt_labels=dict(attempts),availability=checked['availability'],
        denominator_proof=digest(second['canonical'](checked)),halt=detail['halt'],actual_trades=0,
        roi=None,validated_market_sales=0,live_permission=False)
    return {'TimingAndCuts':trace,'Assignment':schedule,'Reader':checked,'Result':core}
if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    packet=check()
    for name,content in packet.items():
        f=HERE/(name+'.json')
        b=encode(content)
        if sys.argv[1:]==['seal']:
            with f.open('xb') as stream:stream.write(b)
        need(f.read_bytes()==b)
    print(json.dumps(packet['Result'],sort_keys=True))
