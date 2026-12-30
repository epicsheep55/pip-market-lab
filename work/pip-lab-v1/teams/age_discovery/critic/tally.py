"""Summarize the paired frames without silently discarding an empty group or a delayed omission."""
from pathlib import Path
import hashlib,json,sys
assert __debug__ and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2]==(3,12)
HERE=Path(__file__).resolve().parent
sha=lambda b:hashlib.sha256(b).hexdigest()
tag=sys.argv[1]
assert tag.isidentifier()
pins={}
manifest=set()
def read(name):
    raw=(HERE/(name+'.json')).read_bytes()
    pins[name]=sha(raw)
    d=json.loads(raw)
    for key in ('candidate_manifest','manifest'):
        if key in d:manifest.add(d[key])
    return d

core=read('Original')['cases']
candidate=read(tag)
now=candidate['cases']
arms=read('OriginalPressure')['pairs']
results=read(tag+'Pressure')['pairs']
cmp=read(tag+'Diff')
pairings={
    'core':{k:(x,now[k]) for k,x in core.items() if 'groups' in x},
    'pressure':{k+'_'+mode:(x,results[k][mode]) for k,rows in arms.items() for mode,x in rows.items()}
}
for cases in ('Queue','Saturation'):
    doc=read(tag+cases)
    pairings[cases]={k:(x,doc['candidate'][k]) for k,x in doc['original'].items()}
cycles=read(tag+'Cycles')
pairings['repeat']={k+'_'+time:(v,cycles['after'][k][time]) for k,frames in cycles['before'].items()
                    if not k.startswith('clock_') for time,v in frames.items()}
def lengths(record):return record.get('size',list(map(len,record.get('groups',()))))
def follows(a,b):
    # Earlier groups may go away altogether and shift every later index.
    available=iter(a)
    for length in b:
        if not any(length<=prior for prior in available):return False
    return True
def summarize(rows):
    sizes={k:(lengths(a),lengths(b)) for k,(a,b) in rows.items()}
    return dict(frames=len(sizes),before=sum(len(a) for a,b in sizes.values()),
        after=sum(len(b) for a,b in sizes.values()),max_batch=max(n for a,b in sizes.values() for n in b),
        added_calls=[k for k,(a,b) in sizes.items() if len(b)>len(a)],
        more_ids=[k for k,(a,b) in sizes.items() if sum(b)>sum(a)],
        capacity_breach=[k for k,(a,b) in sizes.items() if not follows(a,b)],
        shifted=[k for k,(a,b) in sizes.items() if any(i<j for i,j in zip(a,b))],
        panel_delta=[k for k,(a,b) in rows.items() if b.get('panel_reads')!=a.get('panel_reads')],
        duplicate=[k for k,(a,b) in rows.items() if b.get('duplicate_count')])
combined={s+'_'+k:v for s,rows in pairings.items() for k,v in rows.items()}
sections={k:summarize(pairs) for k,pairs in pairings.items()}
summary=summarize(combined)
assert len(combined)==1209
assert not cmp['pressure']['valid']['changed'] and not cmp['pressure']['remove']['changed']
assert not cycles['unexpected']
supplement={}
if (HERE/(tag+'Lineage.json')).exists():
    lineage=read(tag+'Lineage')
    same=read(tag+'Simultaneous')
    naked=[]
    for k,r in lineage['upgrades'].items():
        gone,source=k.split('_')
        if source=='none':
            expected=[m for m in 'abcdefghi' if m not in gone][:3]
            assert r['groups']==[expected]
            naked.append(gone)
    supplement=dict(rank_combinations=len(lineage['trial']),promotion_arms=len(lineage['upgrades']),
            rank_only=naked,compared_to_no_page={k:len(v) for k,v in lineage['without_page_deltas'].items()},
            concurrent_combinations=len(same['cases']),a_removed_at_selection=same['only_a_removed_delta'])
for f in ('probe','pressure','compare','replay','saturation','cycles','queue','lineage','simultaneous','revised','tally'):
    pins[f+'.py']=sha((HERE/(f+'.py')).read_bytes())
assert len(manifest)==1
doc=dict(manifest=manifest.pop(),pins=pins,sections=sections,summary=summary,
         fractional=candidate['fractional'],supplement=supplement)
packed=(json.dumps(doc,sort_keys=True,indent=1)+'\n').encode()
target=HERE/(tag+'Tally.json')
if sys.argv[2:]==['--record']:
    with target.open('xb') as f:f.write(packed)
assert target.read_bytes()==packed
print(tag,sha(packed),summary,supplement)
