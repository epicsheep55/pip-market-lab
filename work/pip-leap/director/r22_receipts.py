"""Validate the R22 and R23 team evidence independently of previous reports."""
from hashlib import sha256
from roster import LEADS,HERE
import json
TIMES={
  "edge": [
    "21:49:07",
    "21:52:47"
  ],
  "critics": [
    "21:49:12",
    "21:52:36"
  ],
  "signals": [
    "21:49:17",
    "21:54:40"
  ],
  "execution": [
    "21:49:22",
    "21:52:11"
  ],
  "engineering": [
    "21:49:26",
    "21:53:47"
  ],
  "research": [
    "21:49:30",
    "21:54:40"
  ],
  "creatives": [
    "21:49:35",
    "21:53:01"
  ],
  "product": [
    "21:49:39",
    "21:53:38"
  ]
}
def stamp(value):
    return '2026-12-26T'+value+'Z'
def reconcile():
    rounds=('r22','r23')
    totals={stage:0 for stage in rounds}
    assert set(LEADS)==set(TIMES)
    lead_index={}
    for lead,people in LEADS.items():
        path=HERE.parent/lead/'r22-23.json'
        binary=path.read_bytes()
        obj=json.loads(binary.decode('utf-8-sig'))
        roster=people.split()
        tasks={name:{} for name in roster}
        for stage in rounds:
            seen=set()
            for record in obj[stage]:
                name=record['name'].rsplit('/',1)[-1]
                assert name in roster and name not in seen,(lead,stage,name)
                seen.add(name)
                info={f:record[f].strip() for f in ('task','outcome')}
                assert all(v.lower() not in ('','n/a','tbd','pending','done')for v in info.values())
                tasks[name][stage]=info
            assert len(seen)==len(roster)
            totals[stage]+=len(seen)
        for name,x in tasks.items():
            assert all(x['r22'][f]!=x['r23'][f] for f in ('task','outcome')),(lead,name)
        a,c=TIMES[lead]
        assert a<c
        lead_index[lead]=dict(lead=f'/root/research_director/{lead}',lead_assignment_utc=stamp(a),
            completion_receipt_utc=stamp(c),each_round=len(roster),report=f'../{lead}/r22-23.json',
            report_sha256=sha256(binary).hexdigest(),receipts=tasks)
    assert totals=={'r22':119,'r23':119}
    out=dict(counts=dict(lead_reports=len(lead_index),workers=119,per_round=totals,completed=sum(totals.values())),
             note='Assignment and receipt times are UTC director message boundaries. These are cumulative contributions, not a measurement of simultaneous activity.',
             teams=lead_index)
    data=(json.dumps(out,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    p=HERE/'mobilization-r22-23.json'
    if p.exists():assert data==p.read_bytes()
    else:
        with p.open('xb')as f:f.write(data)
    print(out['counts'],sha256(data).hexdigest())
if __name__=='__main__':reconcile()
