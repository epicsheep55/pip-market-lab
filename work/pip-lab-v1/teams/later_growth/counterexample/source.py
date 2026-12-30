"""PIP-201 price reader with separate prior-only and released entry points."""
from pathlib import Path
from datetime import datetime,timezone
from hashlib import sha256
from collections import Counter,defaultdict
import csv, io, json, math, struct, sys, zipfile

HERE=Path(__file__).resolve().parent
LEAD=HERE.parent
LAB=LEAD.parent.parent
PAST=LAB/'teams/growing_book'
OLD_PLAN='e8548e1e84a382c024571dd185978025eec28f07e956b308b1f4bde34ef526c0'
OLD_FILE='39b82412f7a772bcc2426010a7119276cd0bee3e1d571bfc2490bbe755f8ef55'
OLD_ARCH='761391255516741359daed3bdceb84a03d897089060fac157ae9127a4e9ec078'
PROTOCOL='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
RECEIPT='d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e'
DESIGN='1cd800d6f04584b2c99c27a2f121f011abafae5c1f85b8a0c4b70a55f623fc3b'
SCOPE='f12f799b3e130d48ede9f4bad132133883b11f6f7527fa37333ea73694d40a83'
SYMS=tuple(x+'USDT' for x in 'BNB BTC ETH SOL TAO XRP ZEC'.split())
ROLES=tuple(range(1,13))
HOLD=(24,12,24,12,48,12,24,24,12,96,24,24)
TERMS={'standard':(20,3100),'stress':(50,6200),'lower':(10,310)}
POLICIES=('Monthly','Role11','Matched11')
SIZES=('Growth','Flat')
START=8_000_000
H=3600
DAY=24*H
BAR=struct.Struct('<7d')

def ts(label):
    return int(datetime.fromisoformat(label+'-01').replace(tzinfo=timezone.utc).timestamp())

def month(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m')

def shift(m,n):
    y,a=map(int,m.split('-'))
    y,x=divmod(12*y+a-1+n,12)
    return f'{y:04d}-{x+1:02d}'

L=ts('2026-08')
R=ts('2026-12')

def need(condition,why='historical comparison'):
    if not condition:
        raise ValueError(why)

def digest(raw):
    return sha256(raw).hexdigest()

def read(path,pin=None):
    need(path==path.resolve() and path.is_relative_to(LAB.parent) and path.is_file(),path.name)
    body=path.read_bytes()
    if pin is not None:
        need(pin==digest(body),'fingerprint '+path.name)
    return body

def hashed(path):
    return digest(read(path))

def pack(x):
    return (json.dumps(x,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()

def once(name,obj):
    path=HERE/name
    need(path.parent==HERE and path.resolve()==path,'target')
    raw=pack(obj)
    if not path.exists():
        with path.open('xb') as out:
            out.write(raw)
    need(read(path)==raw,'preserve first result '+name)
    return digest(raw)

def runtime():
    need(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)

def check_name(symbol,m):
    need(symbol in SYMS and len(m)==7 and ts(shift(m,1))>ts(m))
    return f'{symbol}-1h-{m}.zip'

def decode(meta,data,sidecar):
    label=meta['month']
    name=check_name(meta['symbol'],label)
    a,b=ts(label),ts(shift(label,1))
    length=(b-a)//H
    need(name==meta['file'] and len(data)<=250_000 and len(sidecar)<=220,'archive metadata')
    need(digest(data)==meta['sha256'] and digest(sidecar)==meta['checksum_sha256'],'archive hash')
    need(sidecar.decode('ascii').split()==[digest(data),name],'sidecar')
    need(meta['hours']==meta['bars']==length and not meta['inactive'],'coverage')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        entry,=z.infolist()
        need(entry.filename==name[:-4]+'.csv' and 0<entry.file_size<=350_000,'member')
        lines=z.read(entry).decode('ascii').splitlines()
    need(len(lines)==length,'row count')
    out={}
    for t,q in zip(range(a,b,H),csv.reader(lines),strict=True):
        need(len(q)==12 and int(q[0])==t*1_000_000 and int(q[6])==(t+H)*1_000_000-1,'clock')
        o,hi,lo,c,vol,usd,base,taker=[float(q[k]) for k in (1,2,3,4,5,7,9,10)]
        trades=int(q[8])
        need(all(math.isfinite(x) for x in (o,hi,lo,c,vol,usd,base,taker)))
        need(0<lo<=min(o,c)<=max(o,c)<=hi and min(trades,vol,usd)>0,'active OHLC')
        need(0<=base<=vol and 0<=taker<=usd and .999*lo*vol<=usd<=1.001*hi*vol,'activity')
        out[t]=(o,hi,lo,c,usd,float(trades),taker)
    return out

def prior():
    # The prior path never probes the new archive. It returns only the broad basket.
    read(HERE/'Plan.md',SCOPE)
    read(LEAD/'Plan.md',DESIGN)
    read(PAST/'Plan.md',OLD_PLAN)
    proto=json.loads(read(LAB/'protocol.json',PROTOCOL))['data']
    rec=json.loads(read(LAB/'run01/receipt.json',RECEIPT))
    need(rec['plan']==PROTOCOL and tuple(proto['hours'])==HOLD)
    need(proto['scenarios']==[[k,*v] for k,v in TERMS.items()])
    for name in ('sim.py','features.py','rules.py','tape.py'):
        read(LAB/'engine'/name,proto['rules'][name])
    pins=proto['sources']['majors']
    m=json.loads(read(LAB/'inputs/majors.json',pins['json']))
    raw=read(LAB/'inputs/majors.bin',pins['bin'])
    need(tuple(m['symbols'])==SYMS and m['end']==L and m['sha']==pins['bin'])
    need(m['hours']*7*BAR.size==len(raw) and m['end']-m['start']==H*m['hours'])
    tape={}
    for j,s in enumerate(SYMS):
        tape[s]={m['start']+i*H:BAR.unpack_from(raw,(j*m['hours']+i)*BAR.size) for i in range(m['hours'])}
    need(m['source']==OLD_ARCH)
    old=LAB.parent/'pip-leap/architecture'
    archive=json.loads(read(old/'manifest.json',OLD_ARCH))['sources']
    july={}
    for s in SYMS:
        name=check_name(s,'2026-07')
        obj,=[e for e in archive if e['file']==name]
        folder=old/'archive' if s!='BTCUSDT' else LAB.parent/'pip-eight-evidence/macro-archive'
        zipped=read(folder/name)
        sidecar=read(folder/(name+'.CHECKSUM'))
        rows=decode(dict(obj,checksum_sha256=digest(sidecar)),zipped,sidecar)
        need(len(rows)==744 and all(tape[s][k]==r for k,r in rows.items()),'July archive')
        july[s]={'hours':len(rows),'zip':digest(zipped),'sidecar':digest(sidecar)}
    moodrows=csv.reader(read(LAB/'teams/mood/daily.csv',proto['mood']).decode('ascii').splitlines())
    need(next(moodrows)==['t','value'])
    mood={}
    for t,v in moodrows:
        d=int(t)
        need(d%DAY==0 and d not in mood and 0<=int(v)<=100)
        mood[d]=int(v)
    need(all(t in mood for t in range(L-DAY,R-DAY,DAY)) and len(mood)==882)
    arms={}
    for record in rec['records']:
        i=record['worker']
        prior_book=json.loads(read(LAB/'run01'/f'arm-{i:02d}.json',record['sha']))['books']['majors']
        need(prior_book['id']==i and prior_book['duration']==HOLD[i-1])
        arms[i]={o['phase']:o for o in prior_book['outcomes'] if o['scenario']=='standard'}
        need(all(ts(o['end'])<=L for o in arms[i].values()))
    need(set(arms)==set(ROLES))
    return tape,mood,arms,july

def released(manifest_digest):
    # Called only from the explicitly released mode after checking the code seal.
    need(len(manifest_digest)==64 and all(x in '0123456789abcdef' for x in manifest_digest),'release digest')
    folder=LAB/'later_archive'
    doc=json.loads(read(folder/'Manifest.json',manifest_digest))
    need(doc['complete'] is True and len(doc['sources'])==28,'archive completeness')
    pairs={(x['symbol'],x['month']):x for x in doc['sources']}
    expected={(s,shift('2026-08',i)) for s in SYMS for i in range(4)}
    need(set(pairs)==expected,'market roster')
    extension={s:{} for s in SYMS}
    for s,m in sorted(expected):
        key=check_name(s,m)
        body=read(folder/key)
        receipt=read(folder/(key+'.CHECKSUM'))
        new=decode(pairs[s,m],body,receipt)
        need(not (new.keys() & extension[s].keys()),'date collision')
        extension[s].update(new)
    need(all(sorted(t)==list(range(L,R,H)) for t in extension.values()),'hour coverage')
    return extension
