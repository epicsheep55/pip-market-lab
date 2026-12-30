"""Validate the R62 and R63 team evidence independently of previous reports."""
from hashlib import sha256
from roster import LEADS,HERE
import json
TIMES={
  "signals": [
    "23:50:21",
    "23:58:10"
  ],
  "research": [
    "23:51:06",
    "23:55:56"
  ],
  "execution": [
    "23:51:36",
    "23:55:14"
  ],
  "product": [
    "23:52:06",
    "23:56:15"
  ],
  "edge": [
    "23:53:17",
    "23:58:10"
  ],
  "engineering": [
    "23:53:28",
    "00:04:11"
  ],
  "critics": [
    "23:53:33",
    "23:58:53"
  ],
  "creatives": [
    "23:53:39",
    "00:02:56"
  ]
}
def stamp(value):
    return ('2026-12-27T' if value<'20:00:00' else '2026-12-26T')+value+'Z'
def reconcile():
    rounds=('r62','r63')
    totals={stage:0 for stage in rounds}
    assert set(LEADS)==set(TIMES)
    lead_index={}
    answers=set()
    for lead,people in LEADS.items():
        path=HERE.parent/lead/'r62-63.json'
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
            assert all(x['r62'][f]!=x['r63'][f] for f in ('task','outcome')),(lead,name)
        a,c=TIMES[lead]
        assert stamp(a)<stamp(c)
        lead_index[lead]=dict(lead=f'/root/research_director/{lead}',lead_assignment_utc=stamp(a),
            completion_receipt_utc=stamp(c),per_round={q:len(obj[q]) for q in rounds},report=f'../{lead}/r62-63.json',
            report_sha256=sha256(binary).hexdigest(),receipts=tasks)
    assert totals=={'r62':119,'r63':119}
    out=dict(counts=dict(lead_reports=len(lead_index),workers=119,roster=119,paired=119,per_round=totals,completed=sum(totals.values())),
             note='Assignment and receipt times are UTC director message boundaries or first direct report verification. These are cumulative contributions, not a measurement of simultaneous activity.',
             teams=lead_index)
    data=(json.dumps(out,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    p=HERE/'handoff-r62-63.json'
    if p.exists():assert data==p.read_bytes()
    else:
        with p.open('xb')as f:f.write(data)
    print(out['counts'],sha256(data).hexdigest())
if __name__=='__main__':reconcile()
