"""Evidence files for manual price readings. No HTTP or wallet dependencies."""
from pathlib import Path
from terms import *
import os,time
HERE=Path(__file__).resolve().parent
OBS=HERE/'observations'
SEAL=HERE/'Freeze.json'
IMPLEMENTATION=('Plan.md','terms.py','records.py','quote_once.py','examine.py','test_quotes.py')
FIXED='7e6e8409db39d4d1c8c09edc020ad58218a14a8ec49a08f32124dca7d541b986'
ISSUERS='34ad9cbe7d7550b8b2ea05405485df9faa2f7be65f1ec4ffc91736baa233a180'
HALTS={'session changed','order seen','json depth','provider restriction','account or transaction field',
       'access restricted','unknown response','size','local error'}
REASONS=HALTS|{'priced','no scanner attestation','no eligible purchase','no idle interval','idle interval ended',
   'connection failed','amount','action','quantity','parameters','route','shape','impact','fields','input','tolerance',
   'range','floor','cap','venue','identity','slippage','window too short','pair spacing','unavailable','elapsed','date',
   'stale','pair expired','impact above cap'}
def safe(path,cap=524288):
    check(path.resolve()==path and path.is_file()and path.stat().st_size<=cap,'input')
    b=path.read_bytes()
    check(len(b)<=cap,'overflow')
    return b
def once(path,value):
    check(path.resolve()==path and path.parent.resolve()==path.parent and not path.is_symlink(),'unsafe')
    payload=enc(value)
    with path.open('xb')as f:
        f.write(payload);f.flush();os.fsync(f.fileno())
    check(safe(path)==payload,'short write')
    return sha(payload)
def terms():
    return dict(files={f:sha(safe(HERE/f))for f in IMPLEMENTATION},issuers=ISSUERS,delayed=FIXED,
          symbols=list(COINS),principal=PRINCIPAL,slippage=BPS,utc=[[slot(i,s)for s in STAGES]for i in range(12)])
RENTS={165:('31b19d980621c6131577803c2d9206e70af4479fb1707759a992f6d23d28c75f',754475),
       170:('6cefdc7d84cfbc87a3144210e21096634ead890bacdcee50290ded31963aae0a',767350)}
def check_dependencies():
    for size,(digest,value)in RENTS.items():
        data=safe(HERE.parent/f'ticket/reading-{size}.json')
        check(sha(data)==digest and parse(data)['result']['result']==value,'account cost')
    raw=safe(HERE.parent/'delay/Design.json')
    check(sha(raw)==FIXED,'study')
    other=parse(raw)
    check(all(slot(i,'open')==other['terms']['captures'][4*i+2]+180 and
              slot(i,'later')==other['terms']['captures'][4*i+3]+180 for i in range(12)),'clock')
    src=safe(HERE.parent/'access/discover.py')
    check(sha(src)==ISSUERS and all(("'"+k+"':'"+v+"'").encode()in src for k,v in MINTS.items()),'public mints')
def freeze():
    check_dependencies()
    check(not SEAL.exists()and time.time()<T0,'too late')
    OBS.mkdir(exist_ok=True)
    check(OBS.resolve()==OBS and not any(OBS.iterdir()),'not empty')
    print('frozen',once(SEAL,dict(when=time.time(),terms=terms())))
def verify(pin):
    raw=safe(SEAL)
    check(sha(raw)==pin,'pin')
    data=parse(raw)
    check(data['terms']==terms() and finite(data['when'])and data['when']<T0,'changed')
    check_dependencies()
def indices():
    return [(i,stage)for i in range(12)for stage in STAGES]
def filename(i,stage,mark=False):
    slot(i,stage)
    return OBS/(f'{i:02d}-{stage}'+('.start'if mark else '.json'))
def load(i,stage,pin):
    t=slot(i,stage)
    start=filename(i,stage,True);p=filename(i,stage)
    check(not start.is_symlink()and not p.is_symlink(),'path')
    if not start.exists():
        check(not p.exists(),'orphan')
        return None
    check(p.exists(),'unfinished')
    a=safe(start);d=parse(a)
    check(set(d)=={'index','stage','started','pin'}and type(d['index'])is int and d['index']==i and d['stage']==stage and d['pin']==pin
         and finite(d['started'])and t<=d['started']<t+120,'receipt')
    raw=safe(p);z=parse(raw)
    check(raw==enc(z)and set(z)=={'start','when','state','reason','legs','sent','attested'},'shape')
    check(z['start']==sha(a)and finite(z['when'])and d['started']<=z['when'],'binding')
    check(type(z['attested'])is bool and type(z['sent'])is list and type(z['legs'])is list,'tape')
    check(z['state']in ('closed','missing','halted')and type(z['reason'])is str and z['reason']in REASONS,'state')
    check((z['state']=='halted')==(z['reason']in HALTS)and (z['state']=='closed')==(z['reason']=='priced'),'reason')
    check(z['attested'] and z['reason']!='no scanner attestation'or not z['attested']and z['reason']in ('no scanner attestation','session changed'),'attestation')
    actions=('buy','initial')if stage=='open'else ('later',)
    sent=z['sent']
    check(len(z['legs'])<=len(sent)<=len(actions),'attempts')
    if sent:check(z['attested'],'not attested')
    lot=PRINCIPAL
    if stage=='later'and sent:
        parent=load(i,'open',pin)
        check(parent and parent['state']!='halted' and parent['legs']and parent['legs'][0]['q']['eligible'],'missing buy')
        lot=parent['legs'][0]['q']['floor']
    for j,when in enumerate(sent):
        check(finite(when)and d['started']<=when<=z['when'] and when<t+120,'request clock')
        if j:
            check(z['legs']and z['legs'][0]['q']['eligible']and when-sent[0]<=13 and when-z['legs'][0]['end']>=3,'spacing')
            lot=z['legs'][0]['q']['floor']
        if j>=len(z['legs']):continue
        leg=z['legs'][j]
        check(set(leg)=={'q','end','date','hash'}and re.fullmatch('[0-9a-f]{64}',leg['hash']),'schema')
        end=leg['end'];date=leg['date']
        check(finite(end)and finite(date)and when<=end<=z['when']and end<t+120 and end-when<=5 and -4<=end-date<=8,'stale')
        if j:check(end-sent[0]<=18,'pair expired')
        check_saved(leg['q'],i,actions[j],lot)
    if z['state']=='missing':check((z['reason']=='impact above cap')==any(not leg['q']['eligible']for leg in z['legs']),'cap state')
    if z['state']=='closed':check(len(sent)==len(z['legs'])==len(actions)and all(r['q']['eligible']for r in z['legs']),'not clear')
    if z['state']=='missing':check(len(z['legs'])!=len(actions)or any(not r['q']['eligible']for r in z['legs']),'missing error')
    return z
def permitted(i,stage,pin):
    verify(pin)
    check(OBS.resolve()==OBS,'dir')
    marker=filename(i,stage,True)
    check(not marker.exists()and not filename(i,stage).exists(),'already measured')
    for k,kind in indices():
        if (k,kind)==(i,stage):break
        before=load(k,kind,pin)
        if before:halt(before['state']!='halted','previous halt')
