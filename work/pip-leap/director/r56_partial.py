"""Validate the R56 and R57 team evidence independently of previous reports."""
from hashlib import sha256
from roster import LEADS,HERE
import json
TIMES={
  "engineering": [
    "23:29:29",
    "23:37:19"
  ],
  "execution": [
    "23:29:19",
    "23:32:11"
  ],
  "creatives": [
    "23:27:46",
    "23:40:08"
  ],
  "edge": [
    "23:31:02",
    "23:36:01"
  ],
  "signals": [
    "23:32:39",
    "23:36:18"
  ],
  "research": [
    "23:32:52",
    "23:37:26"
  ],
  "critics": [
    "23:33:25",
    "23:38:42"
  ],
  "product": [
    "23:33:49",
    "23:38:19"
  ]
}
def stamp(value):
    return '2026-12-26T'+value+'Z'
def reconcile():
    rounds=('r56','r57')
    totals={stage:0 for stage in rounds}
    assert set(LEADS)==set(TIMES)
    lead_index={}
    answers=set()
    absent={'engineering':'duplicates fresh identity sizing spread timing volume','execution':'capital dust exit solfx tips','edge':'trend'}
    for lead,people in LEADS.items():
        path=HERE.parent/lead/'r56-57.json'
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
            missing=set(absent.get(lead,'').split())
            if lead=='execution' and stage=='r57':missing.add('failure')
            assert seen==set(roster)-missing,(lead,stage,seen.symmetric_difference(set(roster)-missing))
            totals[stage]+=len(seen)
        tasks={name:x for name,x in tasks.items() if x}
        for name,x in tasks.items():
            if len(x)==1:continue
            assert all(x['r56'][f]!=x['r57'][f] for f in ('task','outcome')),(lead,name)
        a,c=TIMES[lead]
        assert a<c
        lead_index[lead]=dict(lead=f'/root/research_director/{lead}',lead_assignment_utc=stamp(a),
            completion_receipt_utc=stamp(c),per_round={q:len(obj[q]) for q in rounds},report=f'../{lead}/r56-57.json',
            report_sha256=sha256(binary).hexdigest(),receipts=tasks)
    assert totals=={'r56':106,'r57':105}
    out=dict(counts=dict(lead_reports=len(lead_index),workers=106,roster=119,paired=105,per_round=totals,completed=sum(totals.values())),
             note='Assignment and receipt times are UTC director message boundaries. Only submitted work is included after limiting reactivations. These are cumulative contributions, not a measurement of simultaneous activity.',
             teams=lead_index)
    data=(json.dumps(out,indent=2,ensure_ascii=False)+'\n').encode('utf-8')
    p=HERE/'handoff-r56-57.json'
    if p.exists():assert data==p.read_bytes()
    else:
        with p.open('xb')as f:f.write(data)
    print(out['counts'],sha256(data).hexdigest())
if __name__=='__main__':reconcile()
