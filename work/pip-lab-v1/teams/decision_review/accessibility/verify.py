"""Read each PIP-183 record, keep both HTML versions distinct and summarize the retest."""
from hashlib import sha256
from pathlib import Path
import json

here=Path(__file__).resolve().parent
report={}
def restore(stage,name):
    raw=(here/(name+stage+'.json')).read_bytes()
    data=json.loads(raw)
    assert data['sha256']==report[stage]['html'] and data['panels']
    report[stage]['receipts'][name]=sha256(raw).hexdigest()
    return data

for stage,short in [('01','893d5b5a5415'),('02','e1a569fbae0f')]:
    source=(here.parents[2]/'decision_lab'/('Lab-'+short+'.html')).read_bytes()
    record=report[stage]={'html':sha256(source).hexdigest(),'receipts':{}}
    assert record['html'].startswith(short)
    sweep=restore(stage,'Sweep')
    assert sweep['checks']==3200 and not any(sweep['events'].values())
    assert [p['panel'] for p in sweep['panels']]==['pools','hold']
    for p,n in zip(sweep['panels'],[32,48]):
        assert len(p['rows'])==40
        assert all(r['states']==n and r['minTarget']>=24 and not r['overflow'] and not r['issues'] for r in p['rows'])
    record['layouts']=sweep['checks']
    record['minimumSignalGap']=min(r['markerClearance']for r in sweep['panels'][0]['rows'])
    cues=restore(stage,'Cues')
    record['switchEdge']=cues['profiles'][0]['checks'][0]['contrast']['edge']
    record['rowEdge']=cues['profiles'][0]['checks'][-1]['contrast']['edge']
    focus=restore(stage,'Focus')
    orig=[x for x in focus['rows'] if not x['trial']]
    assert len(orig)==8 and all(row['focusVisible']for row in orig)
    record['visibleFocus']=sum(row['before']!=row['after']for row in orig)
    controls=restore(stage,'Controls')
    assert len(controls['profiles'])==4 and not controls['failures']
    assert all(not any(p['events'].values())for p in controls['profiles'])
    record['buttonActivations']=sum(len(group['rows'])for p in controls['profiles']for group in p['activations'])
    for mode in controls['profiles'][0]['ranges']:
        assert [s['value']for s in mode['samples']]==list(range(76))
        assert all(s['stated']==s['meets'] and s['cells']==6 for s in mode['samples'])
    for mode in controls['profiles'][1]['ranges']:
        a,b,c=mode['samples']
        assert a['value']==0 and 35<=b['value']<=40 and c['value']==75
    record['sliderReadings']=sum(len(mode['samples'])for p in controls['profiles']for mode in p['ranges'])
assert report['01']['visibleFocus']==1 and report['02']['visibleFocus']==8
text=restore('02','Text')
assert all(not r['intersections'] and not r['contrastFailures']for r in text['profiles'])
rest=restore('02','Rest')
assert all(not r['skipped']and not r['lowCount'] for r in rest['profiles'])
report['02']['sampledLines']=sum(r['sampled']for r in rest['profiles'])
report['02']['minimumTextContrast']=min(r['worst']['ratio']for r in rest['profiles'])
with (here/'Verified02.json').open('x',encoding='utf-8')as f:
    json.dump(report,f,indent=2)
    f.write('\n')
print({s:{k:v for k,v in r.items()if k!='receipts'}for s,r in report.items()})
