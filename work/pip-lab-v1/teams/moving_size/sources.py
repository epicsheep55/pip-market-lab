"""Pinned, public, offline calendars and their original hourly markings. No calendar reselection."""
import csv
import hashlib
import io
import json
import math
import sys
from datetime import datetime, UTC
from pathlib import Path

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
PREVIOUS=LAB/'teams/later_prices'
H=3600
META={
 'teams/scale_question/Receipt.json':'d6e4f9b73dc679c9d219d1abbae5a21798ef2b0f8f03d0369e8891198359ff53',
 'teams/scale_question/Agreement.json':'e82b2befddf21712fd2199092c64e775e26b729e986a11ab69f5bdd7d1b59e21',
 'teams/scale_question/Original.json':'1cba89d95487919a57d7409fc33591fe4449ccda5a6a941fafa0837540550288',
 'teams/scale_question/Sales.csv':'456d7609d8fa4e7b127f733fcff319b47ed6a523facb58377335773ebf026cc3',
 'teams/later_prices/Receipt.json':'2c47b01df465b4a07ba00f9877d59919059ba9e21db4ab5a3fb4fd3ccd147c42',
 'teams/later_prices/Match.json':'8defe733ec741a662bab5eec3d4a76f3f41f917edd5496f9a568fd07e9a4010c',
 'teams/later_prices/Calendar.json':'c67843d28fc3fdb35d997e28778fb335ffd215b926e95f48ba49c3c4145bd1cf',
 'teams/later_prices/Results.json':'a51ad4e0bd77e2e4d11e3499d9983f06027eb005c34bb2eed3a3de15d67e11c2',
 'teams/later_prices/Proof.json':'c3a4b7617e6dea109eb73623bae1d0948b9196eb65471d27322f72f55bc5fd67',
 'teams/later_prices/local.py':'51e513392de14d7093acaf6753f3a090642ef808cdc3da01e7a2072cf8246fda',
 'protocol.json':'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0',
 'inputs/majors.bin':'7f0daa28f075b9fd1d5baba316e68fe18fdf85448f1616b408bcf50882d8c614',
 'inputs/majors.json':'1ad74670e29771cdcafae4ba828b389dac7309f3ef3a6da488ef2c6c653cbe32',
 'later_archive/Manifest.json':'d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6'
}

def check(ok,label='invariant'):
    if not ok:
        raise ValueError(label)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def read(path,want=None):
    check(path.resolve()==path and path.is_relative_to(LAB) and path.is_file(),'path '+path.name)
    data=path.read_bytes()
    check(0<len(data)<25_000_000 and (want is None or digest(data)==want),'digest '+path.name)
    return data


def raw(source):
    return read(LAB/source,META[source])


def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')


def write(file,document,verify=False):
    path=HERE/file
    data=document if isinstance(document,bytes) else encode(document)
    check(path==path.resolve() and path.parent==HERE and not path.is_symlink())
    if not verify and not path.exists():
        with path.open('xb') as stream:
            stream.write(data)
    check(data==read(path),'changed '+file)
    return digest(data)


def when(month):
    return int(datetime.fromisoformat(month+'-01').replace(tzinfo=UTC).timestamp())


def month(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')


BOUNDS=tuple(map(when,['2025-08','2026-02','2026-08','2026-12']))
MONTHS=[month(t) for t in range(BOUNDS[0],BOUNDS[-1],24*H)
        if datetime.fromtimestamp(t,UTC).day==1]
ENDPOINTS={'year':BOUNDS[2],'full':BOUNDS[3]}


def earlier_proof():
    p='teams/scale_question/'
    r='teams/later_prices/'
    for file in META:
        raw(file)
    original=json.loads(raw(p+'Receipt.json'))
    comparison=json.loads(raw(p+'Agreement.json'))
    check(comparison['differences_outside_tolerance']==0)
    for file in ('Original.json','Sales.csv'):
        check(original['sha256'][file]==META[p+file])
    proof=json.loads(raw(r+'Proof.json'))
    score=json.loads(raw(r+'Receipt.json'))
    matches=json.loads(raw(r+'Match.json'))
    check(score['inputs']['manifest']==proof['source']==META['later_archive/Manifest.json'])
    check(proof['documents']['Receipt.json']==matches['lead']==META[r+'Receipt.json'])
    for doc in ['Calendar.json','Results.json']:
        check(matches['checked'][doc]['identical'] and score['records'][doc]==META[r+doc])
    return META


def market():
    raw('teams/later_prices/local.py')
    sys.path.insert(0,str(PREVIOUS))
    try:
        import local
    finally:
        sys.path.pop(0)
    check(Path(local.__file__).resolve()==PREVIOUS/'local.py')
    older=local.earlier_segment(META,BOUNDS[0],BOUNDS[2])
    main,proof=local.extension(META['later_archive/Manifest.json'],{s:v[-168:] for s,v in older.items()})
    check(proof==json.loads(raw('teams/later_prices/Receipt.json'))['inputs'],'archive checks')
    for name,v in main.items():
        older[name].extend(v[168:])
    check(tuple(older)==local.NAMES)
    for name,v in older.items():
        check(len(v)==(BOUNDS[-1]-BOUNDS[0])//H)
        check(all(all(map(math.isfinite,r)) and 0<r[2]<=min(r[0],r[3])<=max(r[0],r[3])<=r[1]
                  and min(r[4],r[5])>0 for r in v),'missing '+name)
    def quote(name,t):
        check(BOUNDS[0]<=t<BOUNDS[-1] and t%H==0,'out of range')
        op,_,lo,*_=older[name][(t-BOUNDS[0])//H]
        return op,lo
    return quote


def scheduled():
    original=json.loads(raw('teams/scale_question/Original.json'))
    extended=json.loads(raw('teams/later_prices/Calendar.json'))['events']
    check(len(original)==248 and len(extended)==83)
    records=[]
    for row in original:
        check(row['window']==('validation' if len(records)<124 else 'later'))
        records.append([row[k] for k in ('decision','symbol','entry','sale','reason','ratio_hex')])
    return records+extended


def verify_event(quote,record,first,end,prior):
    d,s,entry,at,why,ratio=record
    check(d>prior and first<=d and d%(6*H)==0 and entry==d+H and entry+24*H<end,'chronology')
    px=quote(s,entry)[0]
    for t in range(entry,entry+24*H,H):
        op,lo=quote(s,t)
        if lo<=px*.85:
            observed=['stop',t,min(.85,op/px)]
            break
    else:
        expiry=entry+24*H
        observed=['time',expiry,quote(s,expiry)[0]/px]
    check(observed[:2]==[why,at] and observed[2].hex()==ratio,'reason, price or time')


def certify():
    check(earlier_proof()==META)
    tape=market()
    records=scheduled()
    boundaries=[]
    last=BOUNDS[0]-H
    for i,event in enumerate(records):
        k=0 if i<124 else 1 if i<248 else 2
        verify_event(tape,event,BOUNDS[k],BOUNDS[k+1],last)
        if i in (124,248):
            check(last<BOUNDS[k]<=event[0])
            boundaries.append(dict(cutoff=BOUNDS[k],last_sale=last,next_decision=event[0],
                                   next_buy=event[2],idle_hours=(event[2]-last)//H))
        last=event[3]
    purchase=BOUNDS[0]+H
    start=tape('SOLUSDT',purchase)[0]
    holds={}
    for label,t in ENDPOINTS.items():
        finish=tape('SOLUSDT',t-H)[0]
        holds[label]=dict(entry=purchase,end=t-H,entry_hex=start.hex(),sale_hex=finish.hex(),
                          ratio_hex=(finish/start).hex(),hours=(t-purchase)//H)
    return records,dict(verified=len(records),pins=META,record_digest=digest(encode(records)),
                        boundaries=boundaries,sol=holds,asset_hours=7*((BOUNDS[-1]-BOUNDS[0])//H))


def flat_reference(rate):
    lines=raw('teams/scale_question/Sales.csv').decode('ascii')
    historical=[int(r['net']) for r in csv.DictReader(io.StringIO(lines))
                if r['case']=='scaled' and r['rate']==rate]
    extra=json.loads(raw('teams/later_prices/Results.json'))['scaled|'+rate]['changes']
    check(len(historical)==248 and len(extra)==83)
    return historical+extra
