"""Reconcile twelve rounds without editing earlier point-in-time reports."""
from hashlib import sha256
from roster import LEADS,HERE
import json
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def verify():
    result=read(HERE/'mobilization.json')
    for label,first in (('r18-19',18),('r20-21',20)):
        index=read(HERE/f'mobilization-{label}.json')['teams']
        assert set(index)==set(LEADS)
        for team,v in index.items():
            s=result['teams'][team]
            assert v['lead']==s['lead'] and v['each_round']==s['specialists']
            path=HERE/v['report']
            assert sha256(path.read_bytes()).hexdigest()==v['report_sha256']
            s[f'r{first}_r{first+1}_lead_assignment_utc']=v['lead_assignment_utc']
            s[f'r{first}_r{first+1}_completion_receipt_utc']=v['completion_receipt_utc']
            if 'r20_dispatch_receipt_utc' in v:
                s['r20_dispatch_receipt_utc']=v['r20_dispatch_receipt_utc']
            for i in (first, first+1):
                s[f'r{i}_report']=v['report']
                s[f'r{i}_verified_reports']=len(v['receipts'])
                assert all(f'r{i}'in stages for stages in v['receipts'].values())
    checks={}
    digests={}
    for i in range(10,22):
        stage=f'r{i}'
        total=0
        for team,roster in LEADS.items():
            s=result['teams'][team]
            path=HERE/s[f'{stage}_report']
            assert path.resolve().parent==(HERE.parent/team).resolve()
            digests[s[f'{stage}_report']]=sha256(path.read_bytes()).hexdigest()
            panel=read(path)
            rows=panel[stage]if isinstance(panel,dict)else panel
            ids=[r['name'].rsplit('/',1)[-1]for r in rows]
            assert sorted(ids)==sorted(roster.split()),(stage,team,ids)
            assert len(set(r['task'].strip()for r in rows))==len(ids),(team,stage)
            assert all(r['task'].strip()and r['outcome'].strip()for r in rows)
            assert len(rows)==s[f'{stage}_verified_reports']
            total+=len(rows)
        assert total==119
        checks[stage]=total
        result['counts'][stage+'_verified_reports']=total
    result['verified_by_round']=checks
    result['verified_receipts']=sum(checks.values())
    result['source_sha256']=digests
    assert result['verified_receipts']==1428
    print('Named round reports',checks,'total',result['verified_receipts'])
    data=(json.dumps(result,indent=2)+'\n').encode()
    dest=HERE/'mobilization-r10-21.json'
    if dest.exists():assert dest.read_bytes()==data
    else:
        with dest.open('xb')as f:f.write(data)
if __name__=='__main__':verify()
