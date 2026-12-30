"""Validate the R20 and R21 team evidence independently of previous reports."""
from hashlib import sha256
from roster import LEADS,HERE
import json
TIMES={
  "signals": [
    "21:41:27",
    "21:42:47",
    "21:47:21"
  ],
  "critics": [
    "21:41:32",
    "21:42:47",
    "21:45:56"
  ],
  "edge": [
    "21:41:38",
    "21:42:51",
    "21:46:45"
  ],
  "creatives": [
    "21:41:42",
    "21:43:06",
    "21:45:11"
  ],
  "execution": [
    "21:41:48",
    "21:42:47",
    "21:45:24"
  ],
  "research": [
    "21:41:53",
    "21:43:06",
    "21:46:01"
  ],
  "engineering": [
    "21:41:57",
    "21:43:17",
    "21:47:53"
  ],
  "product": [
    "21:42:03",
    "21:43:06",
    "21:45:32"
  ]
}
def stamp(value):
    return '2026-12-26T'+value+'Z'
def reconcile():
    rounds=('r20','r21')
    totals={stage:0 for stage in rounds}
    assert set(LEADS)==set(TIMES)
    lead_index={}
    for lead,people in LEADS.items():
        path=HERE.parent/lead/'r20-21.json'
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
            assert all(x['r20'][f]!=x['r21'][f] for f in ('task','outcome')),(lead,name)
        a,b,c=TIMES[lead]
        assert a<=b<=c
        lead_index[lead]=dict(lead=f'/root/research_director/{lead}',lead_assignment_utc=stamp(a),
            r20_dispatch_receipt_utc=stamp(b),completion_receipt_utc=stamp(c),each_round=len(roster),report=f'../{lead}/r20-21.json',
            report_sha256=sha256(binary).hexdigest(),receipts=tasks)
    assert totals=={'r20':119,'r21':119}
    out=dict(counts=dict(lead_reports=len(lead_index),workers=119,per_round=totals,completed=sum(totals.values())),
             note='Assignment and receipt times are UTC director message boundaries. These are cumulative contributions, not a measurement of simultaneous activity.',
             teams=lead_index)
    data=(json.dumps(out,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    p=HERE/'mobilization-r20-21.json'
    if p.exists():assert data==p.read_bytes()
    else:
        with p.open('xb')as f:f.write(data)
    print(out['counts'],sha256(data).hexdigest())
if __name__=='__main__':reconcile()
