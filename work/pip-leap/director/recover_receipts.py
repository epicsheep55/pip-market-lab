"""Reconcile individually preserved outcome receipts after the interruption."""
from hashlib import sha256
from roster import LEADS,HERE
from collections import Counter
import json

def validate(lead,file,rounds,people,answers):
    raw=(HERE.parent/lead/file).read_bytes()
    obj=json.loads(raw.decode('utf-8-sig'))
    tasks={}
    for stage in rounds:
        names=set()
        titles=set()
        for item in obj[stage]:
            name=item['name']
            assert name in people and name not in names,(lead,stage,name)
            names.add(name)
            assert set(item)=={'name','task','outcome'}
            title=item['task'].strip()
            ans=item['outcome'].strip()
            assert 8<=len(title)<=190 and title not in titles,(lead,name,stage,'title',title)
            assert not any(ord(c) in (10,13,60,62,92,96)for c in title) and title[0]not in '=+-@',(lead,name,stage,'unsafe')
            assert not any(s in title.lower()for s in ('http:','https:','www.',']('))
            titles.add(title)
            key=' '.join(ans.casefold().split())
            assert key not in ('','n/a','pending','done','reply received before the interruption')
            assert key not in answers,(lead,stage,name,'repeated')
            answers.add(key)
            tasks.setdefault(name,{})[stage]=dict(task=title,outcome=ans)
    for name,fields in tasks.items():
        if len(fields)==2:
            assert len({v['task']for v in fields.values()})==2,(lead,name)
    return tasks,sha256(raw).hexdigest()

def reconcile(n,files,times,dest,scope):
    stages=[f'r{n}',f'r{n+1}']
    answers=set()
    teams={}
    count=Counter()
    for k,path in files.items():
        data,h=validate(k,path,stages,set(LEADS[k].split()),answers)
        per={s:sum(s in individual for individual in data.values())for s in stages}
        count.update(per)
        a,b=times[k]
        assert a<b
        teams[k]=dict(lead=f'/root/research_director/{k}',lead_assignment_utc=a,
            completion_receipt_utc=b,per_round=per,report=f'../{k}/{path}',
            report_sha256=h,receipts=data)
    workers=sum(len(v['receipts'])for v in teams.values())
    paired=sum(len(z)==2 for v in teams.values()for z in v['receipts'].values())
    out=dict(counts=dict(lead_reports=len(teams),workers=workers,roster=119,paired=paired,
                 per_round=dict(count),completed=sum(count.values())),note=scope,teams=teams)
    blob=(json.dumps(out,indent=2,ensure_ascii=False)+'\n').encode()
    target=HERE/dest
    if target.exists():assert target.read_bytes()==blob
    else:
        with target.open('xb')as f:f.write(blob)
    print(target.name,out['counts'],sha256(blob).hexdigest())
