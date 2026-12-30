"""Frozen dependence reporting schedule. Compare only previously released slot histories."""
from dependence import D,SECOND,read_all,rows,fixed_arm,peers,close
from pathlib import Path
from hashlib import sha256
import json

PUBLIC=(14,16,24,36,48,60)
TICK=(10,12,18,24,30,36)
FROZEN={
    'Dependence.md':'ad7e8b59350f0b9beebf91a806b83bb15f10ea92211b274a8cdc189235685df0',
    'Dependence-continuation.md':'a745fbf67da49e69bf3b4d08e31a16f2a0d5c048a3a8d392b0d7e654444e0563',
    'dependence.py':'245022ad2bb6cfac4ddef9aed999ce722dbbafe6e993f17bc2a3a3cdb749b1f8',
}

def check_history(arm,previous,now):
    def retained(a,b):
        assert a==b[:len(a)],'published history changed'
    if arm=='public':
        for key in ['records','sources']:
            retained(previous['public'][key],now['public'][key])
        retained(previous['floors']['by_slot'],now['floors']['by_slot'])
        retained(previous['repeats']['outcomes'],now['repeats']['outcomes'])
        retained(previous['repeats']['analysis']['records'],now['repeats']['analysis']['records'])
    else:
        retained(previous['flags'],now['flags'])
        retained(previous['tick']['timing_rows'],now['tick']['timing_rows'])


def floors(panel,beg,end):
    data=panel['floors']['by_slot'][beg-1:end]
    assert len(data)==end-beg+1
    observed=sum(k['obs']for k in data)
    above=sum(k['above']for k in data)
    within=sum(k['within']for k in data)
    unknown=sum(k['unknown']for k in data)
    assert above+within+unknown==observed
    return dict(rows=observed,above=above,within=within,unknown=unknown)

def verified(arm,history,cut):
    assert arm in ('public','tick')
    schedule=PUBLIC if arm=='public'else TICK
    assert cut in schedule[1:]
    lower=schedule[schedule.index(cut)-1]
    assert history
    for f,digest in FROZEN.items():assert sha256((D/f).read_bytes()).hexdigest()==digest
    panel=read_all(SECOND)
    for manifest in history:
        assert set(manifest)==({'public','floors','repeats'} if arm=='public'else {'tick','flags'})
        for key,(filename,digest)in manifest.items():
            assert Path(filename).name==filename and filename.startswith(key+'-')
            assert len(digest)==64 and int(digest,16)>=0
        incoming=read_all(manifest)
        check_history(arm,panel,incoming)
        panel.update(incoming)
    ticks,leaders,top=rows(panel)
    observations=panel['public']['starts']if arm=='public'else panel['tick']['slots']
    assert type(observations)is int and observations>=cut
    def view(a,b):
        if arm=='public':
            return dict(public=fixed_arm(leaders,a,b),minimum=floors(panel,a,b))
        return dict(tick=fixed_arm(ticks,a,b),top=fixed_arm(top,a,b),top_vs_other_flags=peers(ticks,top,a,b))
    full=view(1,cut)
    if cut==observations:
        if arm=='public':
            baseline=next(x for x in panel['public']['comparisons']if x['comparison']=='cash')
            close(full['public']['value'],baseline['net'])
        else:
            close(full['tick']['value'],panel['tick']['outcomes']['flags']['overall']['net'])
            close(full['top']['value'],panel['tick']['timing']['all']['all_original']['mean'])
    return dict(study=arm,cutoff=cut,previous=lower,contracts=FROZEN,manifests=[SECOND,*history],
                unit='percentage points',earlier_members_unchanged=True,added=view(lower+1,cut),full=full)

def write(arm,history,cut):
    obj=verified(arm,history,cut)
    blob=(json.dumps(obj,indent=2,default=lambda x:round(float(x),12))+'\n').encode()
    p=D/f'dependence-{arm}-{cut}.json'
    if p.exists():assert p.read_bytes()==blob
    else:
        with p.open('xb')as f:f.write(blob)
    print(p.name,sha256(blob).hexdigest())
    saved=json.loads(blob)
    for stage in ('added','full'):
        for label,item in saved[stage].items():
            if 'last'in item:
                keys=['first','last','scheduled','members','starts','value','pooled','positive_starts','positive_rows','original_minimum_above','unknown_minimum']
                print(stage,label,{k:item[k] for k in keys})
                for dimension in ['base','start']:
                    vals=[v['value']for v in item['drop'][dimension].values()if v['value']is not None]
                    if vals:print('remove',dimension,min(vals),max(vals))
            elif label=='minimum':print(stage,label,item)
            else:print(stage,label,item['n'],item['mean'])
