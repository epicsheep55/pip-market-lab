"""Independent denominator challenge. No price fields, account, ranking or network."""
from pathlib import Path
from datetime import date, timedelta
from hashlib import sha256
from zipfile import ZipFile
from io import BytesIO
import json, sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[3] / 'pip-eight-evidence'
BEGIN = date(2025,1,1)
END = date(2026,12,1)
STEP = timedelta(days=1)
DAY = 24*12
PERIODS = {'early':(date(2024,2,1),date(2025,8,1)),
           'later':(date(2025,8,1),END)}

def need(ok, label):
    if not ok:raise ValueError(label)

def check(path,digest):
    b=path.read_bytes()
    need(sha256(b).hexdigest()==digest,path.name)
    return b

def history(name, refs):
    target=b'USDT'
    active=bytearray()
    for file, (digest,count) in sorted(refs.items()):
        if not file.startswith(name+'USDT-'):continue
        blob=check(BASE/'sibling-archive'/file,digest)
        before=len(active)
        with ZipFile(BytesIO(blob)) as z:
            rows=z.read(z.namelist()[0]).splitlines()
        for row in rows:
            r=row.split(b',')
            need(int(r[0])==(1735689600+300*len(active))*1000000,'grid')
            # Counts corroborated against zero quantity checks in the independent audit.
            active.append(int(r[8])>0)
        need(sum(active[before:])==count,'active count')
    need(len(active)==(END-BEGIN).days*DAY,'coverage')
    five=set()
    hour=set()
    for k in range(0,len(active),DAY):
        d=BEGIN+k//DAY*STEP
        if all(active[k:k+DAY]):five.add(d)
        if all(any(active[i:i+12]) for i in range(k,k+DAY,12)):hour.add(d)
    return five,hour

def calendars():
    calendars={}
    for period,(first,stop) in PERIODS.items():
        test=first+(-first.weekday())%7*STEP
        spans=[]
        while test+6*STEP<stop:
            days={test-k*STEP for k in range(2,31)}
            need(len(days)==29 and max(days)==test-2*STEP,'lookback')
            spans.append(days)
            test+=7*STEP
        calendars[period]=spans
    return calendars

def run():
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'use Python 3.12 -B')
    coverage=json.loads(check(HERE/'Coverage.json','69197ad7d19ff7904a675bfdeae6178ae831df63a509f5af47cb077797eafa92'))
    scope='cbbb5fc7d29362237ec88b7d9cb9908c3977ae09a14746f0221a2a93ece304ab'
    check(HERE/'Resolution.md',scope)
    refs=json.loads(check(BASE/'sibling-index.json',coverage['pinned_receipts']['pip-eight-evidence/sibling-index.json']))
    observed={}
    windows=calendars()
    for name in ('BONK','ORCA','WIF','JUP','PYTH','RAY'):
        five,hour=history(name,refs)
        rec=coverage['cross_checks'].get(name+' cadence',coverage['per_source'][name])
        need(len(five)==rec['days_complete'] and len(hour)==rec['active_in_all_hours_days'],'day agreement')
        observed[name]={p:{'mondays':len(spans),
                           'lookback_in_range':sum(min(w)>=BEGIN and max(w)<END for w in spans),
                           'five_minute_history':sum(w<=five for w in spans),
                           'hourly_history':sum(w<=hour for w in spans)}
                        for p,spans in windows.items()}
    out={'periods_end_exclusive':{k:list(map(str,v)) for k,v in PERIODS.items()},
         'scope':scope, 'script':sha256(Path(__file__).read_bytes()).hexdigest(),
         'history_only':observed}
    result=(json.dumps(out,indent=2,sort_keys=True)+'\n').encode()
    target=HERE/'Resolution.json'
    if sys.argv[1:]==['--record']:
        with target.open('xb')as f:f.write(result)
    else:need(sys.argv[1:]==[] and result==target.read_bytes(),'check failed')
    print(result.decode())

if __name__=='__main__':run()
