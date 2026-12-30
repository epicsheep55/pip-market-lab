"""Small fake records for the uniqueness report. Offline, no provider data."""
import sys,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from reuse import analyze
def leg(name,amount):
    return dict(id=name,status='matched' if amount!=None else 'unknown',gross=amount,net20=amount,net50=amount)
def account(rows,state='observed'):
    val=str(sum(int(j['gross']) for j in rows))if state in ('idle','observed')else None
    return dict(slots=len(rows),priced=sum(j['status']=='matched'for j in rows),state=state,gross=val,net20=val,net50=val,legs=rows)
def cases():
    slots=list(map(str,range(12)))
    example=dict(independent_agreement=True,attribution='Synthetic inputs, as if from coinlore.com',slots=slots,pairs={},
         paired={'broad_minus_core':dict(pairs=10,excluded=1,difference=dict(gross='2',net20='2',net50='2'),more_after_20=1)})
    for a,b in zip(slots,slots[1:]):
        base=leg('a','1')
        if a=='0':
            record={'core':account([base]),'liquid':account([],'idle'),'broad':account([leg('a','1'),leg('b','2')])}
        elif a=='1':record={k:account([leg('a',None)],'unknown')for k in ('core','broad','liquid')}
        else:record={k:account([leg('a','1')])for k in ('core','broad','liquid')}
        example['pairs'][a+'-'+b]=record
    example['summary']={k:dict(slots=n,matched=n-1)for k,n in zip(('core','broad','liquid'),(11,12,10),strict=True)}
    return example
def must_fail(data):
    try:analyze(data)
    except AssertionError:return
    raise AssertionError('inconsistent example accepted')
if __name__=='__main__':
    demo=cases()
    a=analyze(demo)
    assert a['counts']['references']==33 and a['counts']['distinct']==12 and a['counts']['unique_priced']==11
    assert a['multiplicity']=={1:1,2:1,3:10}
    assert a['counts']['same_sets']==9 and a['counts']['same_picks']==10
    changed=cases()
    changed['pairs']['0-1']['core']['legs'][0]['net20']='-1'
    must_fail(changed)
    changed=cases()
    changed['pairs']['0-1']['broad']['legs'][1]['id']='a'
    must_fail(changed)
    changed=cases()
    changed['paired']['broad_minus_core']['difference']['net50']='2.000002'
    must_fail(changed)
    changed=cases()
    changed['pairs']['1-2']['broad']['legs'][0]['status']='matched'
    must_fail(changed)
    changed=cases()
    changed['independent_agreement']=False
    must_fail(changed)
    print('One shared sample passed. Five contradictory records stopped.')
