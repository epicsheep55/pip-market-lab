"""Reconcile sixteen rounds without editing earlier point-in-time reports."""
from hashlib import sha256
from collections import defaultdict
from roster import LEADS,HERE
import json
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def verify():
    result=read(HERE/'mobilization.json')
    for label,first in (('r18-19',18),('r20-21',20),('r22-23',22),('r24-25',24)):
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
    distinct=defaultdict(set)
    byname=defaultdict(list)
    all_outcomes=set()
    checks={}
    digests={}
    for i in range(10,26):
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
            if i>=18:
                for row,name in zip(rows,ids):
                    title=' '.join(row['task'].lower().split())
                    outcome=' '.join(row['outcome'].lower().split())
                    assert outcome not in distinct[team],(team,stage,name,'repeated outcome in team')
                    assert outcome not in all_outcomes,(team,stage,name,'repeated outcome')
                    distinct[team].add(outcome)
                    all_outcomes.add(outcome)
                    byname[team,name,title].append(stage)
            assert len(rows)==s[f'{stage}_verified_reports']
            total+=len(rows)
        assert total==119
        checks[stage]=total
        result['counts'][stage+'_verified_reports']=total
    result['verified_by_round']=checks
    result['verified_receipts']=sum(checks.values())
    result['source_sha256']=digests
    assert result['verified_receipts']==1904
    result['r18_25_unique_reports']=sum(len(x)for x in distinct.values())
    result['r18_25_global_unique_outcomes']=len(all_outcomes)
    result['r18_25_repeated_task_labels']=[dict(team=t,worker=w,title=name,stages=ss)
                for (t,w,name),ss in byname.items() if len(ss)>1]
    result['r18_25_receipt_indexes']=['mobilization-r18-19.json','mobilization-r20-21.json','mobilization-r22-23.json','mobilization-r24-25.json']
    result['comparison_method']='All roster names checked in each round. Comparison across R18–25 folds case and whitespace. Repeated generic peer-review titles are listed separately from unique outcomes.'
    assert result['r18_25_unique_reports']==952
    print('Named round reports',checks,'total',result['verified_receipts'])
    data=(json.dumps(result,indent=2)+'\n').encode()
    dest=HERE/'mobilization-r10-25.json'
    if dest.exists():assert dest.read_bytes()==data
    else:
        with dest.open('xb')as f:f.write(data)
if __name__=='__main__':verify()
