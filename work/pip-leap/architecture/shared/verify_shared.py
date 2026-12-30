"""Regenerate and verify the shared-balance scenarios offline."""
from pot import *
from recount_pot import verify
import csv,io
CALC='003ece31ea73fe081d5ab9e1d1e72fa459ecbbbad934b4866512bb3a90b934c4'
OWNER=('snapshot.py','test_source.py')
def prove(home=False):
    p=protocol()
    blob=safe(ROOT/'Arithmetic.json')
    need(digest(blob)==CALC,'formula')
    q=load(blob)
    need(q['plan']==LOCK and datetime.fromisoformat(p['frozen'])<datetime.fromisoformat(q['clock']) and
        datetime.fromisoformat(q['clock']).timestamp()<p['start'],'lock')
    need(set(q['files'])==set(('pot.py','test_pot.py','recount_pot.py')+OWNER),'version')
    for f,h in q['files'].items():
        if home or f not in OWNER:need(digest(safe(ROOT/f))==h,'modified formula '+f)
    return p
def evidence(inputs):
    digestlist={}
    for k,b in inputs.items():
        obj=load(b)
        need(k in ('a','b') and set(obj)=={'phase','version','retrieved','digest','protocol','health','events'}
          and b==dump(obj),'source schema')
        digestlist[k]=obj
    r=summary(digestlist)
    r['sessions']=[{k:x[k] for k in ('phase','version','retrieved','health')}for _,x in sorted(digestlist.items())]
    r['verified_events']=verify(r)
    r['calc']=CALC
    return r

def export(d):
    a,b=io.StringIO(newline=''),io.StringIO(newline='')
    record=csv.writer(a)
    totals=csv.writer(b)
    cols=('period','floor','minimum','bps')
    stats=('flags','opened','settled','positive','peak','stopped','cash','net','remove_best')
    reasons=('above size','unknown minimum','cash','votes','already held','three slots','unresolved','reserved','unevaluated')
    head=('period','vote_threshold','minimum_rule','basis_points')
    record.writerow(head+('sequence','utc_decision','category','market','yes','min_order','ask','utc_sale','bid','status',
                    'principal_micros','cash_before_micros','cash_after_micros','in_use','back_micros','net_micros'))
    totals.writerow(head+('flags','entries','exits','positive','peak_slots','gap_at_sequence','cash_micros','net_micros',
                  'excluding_top_gain_micros')+tuple('count_'+s.replace(' ','_')for s in reasons))
    for c in d['cases']:
        group=tuple(c[k]for k in cols)
        totals.writerow(group+tuple(c[k]for k in stats)+tuple(c['count'].get(k,0)for k in reasons))
        for x,r in zip(d['observations'][c['period']],c['events']):
            record.writerow(group+(r['id'],stamp(x['at']),x['team'],x['symbol'],x['yes'],x['minimum'],x['ask'],
              ''if x['mark'] is None else stamp(x['mark']),x['bid'],r['state'],r['size'],r['cash_before'],r['cash_after'],
              r['slots'],r['back'],r['net']))
    return {'Timeline.csv':a.getvalue().encode('utf-8-sig'),'Totals.csv':b.getvalue().encode('utf-8-sig'),
            'Summary.json':dump(d)}

def replay():
    prove()
    seen=set()
    for line in safe(ROOT/'Checksums.txt').decode().splitlines():
        h,k=line.split('  ')
        need(k not in seen and Path(k).name==k and digest(safe(ROOT/k))==h,'input '+k)
        seen.add(k)
    required={'Plan.md','Protocol.json','Arithmetic.json','pot.py','recount_pot.py','test_pot.py','verify_shared.py',
            'Guide.md','snapshot-a.json','Summary.json','Timeline.csv','Totals.csv'}
    need(seen in (required,required|{'snapshot-b.json'}),'archive')
    inputs={k:safe(ROOT/f'snapshot-{k}.json')for k in ('ab' if 'snapshot-b.json'in seen else 'a')}
    z=evidence(inputs)
    for k,v in export(z).items():need(safe(ROOT/k)==v,'reproduction '+k)
    print(len(z['cases']),'cases.',z['verified_events'],'decision checks.',len(z['observations'].get('combined',
           z['observations']['first'])),'public leaders.')

if __name__=='__main__':replay()
