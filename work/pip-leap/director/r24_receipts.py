"""Validate the R24 and R25 team evidence independently of previous reports."""
from hashlib import sha256
from roster import LEADS,HERE
import json
TIMES={
  "engineering": [
    "21:56:55",
    "22:01:21"
  ],
  "execution": [
    "21:57:00",
    "22:00:42"
  ],
  "research": [
    "21:57:05",
    "22:01:12"
  ],
  "edge": [
    "21:57:10",
    "22:01:12"
  ],
  "critics": [
    "21:57:15",
    "22:01:12"
  ],
  "signals": [
    "21:57:20",
    "22:00:50"
  ],
  "product": [
    "21:57:24",
    "22:00:33"
  ],
  "creatives": [
    "21:57:29",
    "22:00:00"
  ]
}
def stamp(value):
    return '2026-12-26T'+value+'Z'
def reconcile():
    rounds=('r24','r25')
    totals={stage:0 for stage in rounds}
    assert set(LEADS)==set(TIMES)
    lead_index={}
    for lead,people in LEADS.items():
        path=HERE.parent/lead/'r24-25.json'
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
            assert all(x['r24'][f]!=x['r25'][f] for f in ('task','outcome')),(lead,name)
        a,c=TIMES[lead]
        assert a<c
        lead_index[lead]=dict(lead=f'/root/research_director/{lead}',lead_assignment_utc=stamp(a),
            completion_receipt_utc=stamp(c),each_round=len(roster),report=f'../{lead}/r24-25.json',
            report_sha256=sha256(binary).hexdigest(),receipts=tasks)
    assert totals=={'r24':119,'r25':119}
    out=dict(counts=dict(lead_reports=len(lead_index),workers=119,per_round=totals,completed=sum(totals.values())),
             note='Assignment and receipt times are UTC director message boundaries. These are cumulative contributions, not a measurement of simultaneous activity.',
             teams=lead_index)
    data=(json.dumps(out,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    p=HERE/'mobilization-r24-25.json'
    if p.exists():assert data==p.read_bytes()
    else:
        with p.open('xb')as f:f.write(data)
    print(out['counts'],sha256(data).hexdigest())
if __name__=='__main__':reconcile()
