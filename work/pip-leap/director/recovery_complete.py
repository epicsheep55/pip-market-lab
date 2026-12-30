"""Count distinct people represented in saved restoration evidence.
The ledger counts accepted asynchronous assignments only.
"""
from roster import HERE,LEADS
from datetime import datetime,timezone
from hashlib import sha256
import json

def load(p,digests):
    raw=p.read_bytes()
    digests[p.relative_to(HERE.parent).as_posix()]=sha256(raw).hexdigest()
    return json.loads(raw.decode('utf-8-sig'))


def checked(row,threshold):
    mem=next((row[k]for k in ('available_mib','readingsMiB','readings_mib','mib','checks_mib','availableMiB','MiB')if k in row),None)
    assert type(mem)is list and len(mem)==2 and all(type(x)is int for x in mem),row
    accepted=any(row.get(k)is True for k in ['restored','success','accepted','followupAccepted','confirmed'])or row.get('status')=='accepted' or row.get('launch')=='followup_task confirmed'
    assert accepted==(min(mem)>threshold),(threshold,row)
    return mem,accepted


def collect():
    digests={}
    roster={k:set(v.split())for k,v in LEADS.items()}
    initial=load(HERE/'recovery-02.json',digests)
    events={k:{}for k in roster}
    refused=[]
    for item in initial['members']:
        k,n=item['name'].split('/')
        assert n in roster[k]
        assert min(item['checks_mib'])>1600
        assert n not in events[k]
        events[k][n]=[dict(confirmed_by_utc=item['confirmed_by_utc'],measured=item['checks_mib'])]
    assert all(len(v)==4 for v in events.values())
    for k in events:
        for p in sorted((HERE.parent/k).glob('recovery-70*.json')):
            limit=1800 if k in ('product','research')or 'resumed'in p.name else 2800
            rows=load(p,digests)
            if isinstance(rows,dict):
                assert k=='product' and rows['minimumExclusiveMiB']==limit
                rows=[dict(v,utc=v['sampleUTC'])for v in rows['restored']]
            for entry in rows:
                n=entry['name']
                assert n in roster[k],(k,n)
                values,ok=checked(entry,limit)
                if not ok:
                    refused.append(dict(team=k,person=n,low_mib=min(values),file=p.name))
                    continue
                events[k].setdefault(n,[]).append(dict(recorded_utc=entry['utc'],measured=values,file=p.name))
    absent={k:sorted(roster[k]-set(v))for k,v in events.items()}
    return dict(members=events,attempts_without_activation=refused,missing=absent,
        distinct=sum(len(x)for x in events.values()),
        restorations=sum(len(y)for x in events.values()for y in x.values()),
        evidence=digests,
        scope='Cumulative accepted assignments since restoration. One name may be restarted after completing a prior stage. No designation of CPU or simultaneous activity.')


if __name__=='__main__':
    x=collect()
    print('distinct',x['distinct'],'restorations',x['restorations'],'missing',x['missing'])
    if x['distinct']==119:
        raw=(json.dumps(x,indent=2)+'\n').encode()
        p=HERE/'recovery-roster-70.json'
        if p.exists():assert p.read_bytes()==raw
        else:
            with p.open('xb')as f:f.write(raw)
        print(p.name,sha256(raw).hexdigest())
