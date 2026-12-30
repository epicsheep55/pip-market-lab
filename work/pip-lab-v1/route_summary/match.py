"""Reconcile the independent fee counts and mean changes with the final study, offline."""
from pathlib import Path
import sys
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parent))
from zero import *
def review(save):
    preview='e8488fa2da0d1534d16a1ba157afa22e2d9f6f8304e8694dee912e072241e5bd'
    full=pin(LAB/'router_clock/Final-22.csv')
    if full==preview:
        assert pin(LAB/'router_clock/Preview-22.csv')==preview
        source=LAB/'progress50/costs/round14/Preview-22-summary.csv'
    else:
        source=LAB/'progress50/costs/round14/Final-22-summary.csv'
    network=HERE/'Network.json'
    record=json.loads(network.read_bytes())
    decisions=json.loads((LAB/'router_clock/Final-22.json').read_bytes())
    agreement=json.loads((LAB/'teams/new_route_review/Final-agreement.json').read_bytes())
    names=(LAB/'router_clock/Final-22.json',LAB/'teams/new_route_review/Final-agreement.json')
    assert record['pins']==list(map(pin,names)) and agreement['operator']==record['pins'][0]
    assert agreement['csv']==pin(LAB/'router_clock/Final-22.csv')
    assert record['code']==pin(HERE/'zero.py') and record['plan']==pin(HERE/'Question.md')
    assert record['counts']==complete('Final-22.json')
    items=dict(record['counts'])
    matched=[]
    for z in csv.DictReader(io.StringIO(source.read_text(encoding='ascii')),strict=True):
        if z['asset']!='ALL' or z['subset']!='coverage':continue
        key='.'.join(z[f] for f in ('hours','lot','sale'))
        g=decisions['groups'][key]['noncontrol']
        item=items.pop(key)
        for name,col in zip(('planned','complete','incomplete','before','after','restored'),
                         ('cases','complete','missing','delayed_before','delayed_after','delayed_rescued'),strict=True):
            assert item[name]==int(z[col])
        wait=g['immediate_vs_delayed']
        for name,col in zip(('positive','negative','zero'),('wait_improved','wait_worse','wait_tied'),strict=True):
            assert wait[name]==int(z[col])
        for name,sgn,col in (('immediate',-1,'mean_immediate_shortfall_cents'),('waiting',1,'mean_wait_change_cents'),
                             ('net',1,'mean_delayed_net_cents')):
            if item['complete']:
                expected=sgn*D(item[name])/(10000*item['complete'])
                assert format(expected,'.8f')==z[col]
            else:assert z[col]==''
        matched.append(key)
    assert len(matched)==12 and not items
    evidence=dict(equal_table=(full==preview),final_table=full,file=pin(source),record=pin(network),comparisons=sorted(matched),program=pin(HERE/'match.py'))
    out=(json.dumps(evidence,indent=2,sort_keys=True)+'\n').encode()
    doc=HERE/'Checked.json'
    if save:
        with doc.open('xb') as f:f.write(out)
    assert doc.read_bytes()==out
    print(pin(doc),len(matched),'matched panels')
if __name__=='__main__':
    mode,=sys.argv[1:]
    assert mode in ('save','verify')
    review(mode=='save')
