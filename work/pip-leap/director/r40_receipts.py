"""Validate the R40 and R41 team evidence independently of previous reports."""
from hashlib import sha256
from roster import LEADS,HERE
import json
TIMES={
  "engineering": [
    "22:47:13",
    "22:57:28"
  ],
  "critics": [
    "22:47:18",
    "22:59:25"
  ],
  "signals": [
    "22:47:24",
    "22:54:44"
  ],
  "edge": [
    "22:47:29",
    "22:55:22"
  ],
  "execution": [
    "22:47:35",
    "22:55:51"
  ],
  "product": [
    "22:47:40",
    "22:56:38"
  ],
  "creatives": [
    "22:47:46",
    "22:55:58"
  ],
  "research": [
    "22:47:50",
    "22:58:48"
  ]
}
def stamp(value):
    return '2026-12-26T'+value+'Z'
def reconcile():
    rounds=('r40','r41')
    totals={stage:0 for stage in rounds}
    assert set(LEADS)==set(TIMES)
    lead_index={}
    answers=set()
    for lead,people in LEADS.items():
        path=HERE.parent/lead/'r40-41.json'
        binary=path.read_bytes()
        obj=json.loads(binary.decode('utf-8-sig'))
        roster=people.split()
        assert set(obj)==set(rounds)
        tasks={name:{} for name in roster}
        for stage in rounds:
            seen=set()
            titles=set()
            for record in obj[stage]:
                name=record['name'].rsplit('/',1)[-1]
                assert name in roster and name not in seen,(lead,stage,name)
                assert record['name']==name and set(record)=={'name','task','outcome'}
                seen.add(name)
                info={f:record[f].strip() for f in ('task','outcome')}
                assert all(v.lower() not in ('','n/a','tbd','pending','done')for v in info.values())
                title=info['task']
                assert 8<=len(title)<=190 and title not in titles,(lead,name,stage,'title',len(title))
                titles.add(title)
                assert not any(ord(ch)in (10,13,60,62,92,96) for ch in title) and title[0]not in '=+-@',(lead,name,stage,'unsafe')
                assert not any(x in title.lower() for x in ['http:', 'https:', 'www.','](']),(lead,name,stage,'links')
                outcome=' '.join(info['outcome'].casefold().split())
                assert outcome not in answers,(lead,name,stage,'duplicate answer')
                answers.add(outcome)
                tasks[name][stage]=info
            assert len(seen)==len(roster)
            totals[stage]+=len(seen)
        for name,x in tasks.items():
            assert all(x['r40'][f]!=x['r41'][f] for f in ('task','outcome')),(lead,name)
        a,c=TIMES[lead]
        assert a<c
        lead_index[lead]=dict(lead=f'/root/research_director/{lead}',lead_assignment_utc=stamp(a),
            completion_receipt_utc=stamp(c),each_round=len(roster),report=f'../{lead}/r40-41.json',
            report_sha256=sha256(binary).hexdigest(),receipts=tasks)
    assert totals=={'r40':119,'r41':119}
    out=dict(counts=dict(lead_reports=len(lead_index),workers=119,per_round=totals,completed=sum(totals.values())),
             note='Assignment and receipt times are UTC director message boundaries or first direct report verification. These are cumulative contributions, not a measurement of simultaneous activity.',
             teams=lead_index)
    data=(json.dumps(out,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    p=HERE/'mobilization-r40-41.json'
    if p.exists():assert data==p.read_bytes()
    else:
        with p.open('xb')as f:f.write(data)
    print(out['counts'],sha256(data).hexdigest())
if __name__=='__main__':reconcile()
