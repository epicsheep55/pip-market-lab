"""Point-in-time membership and vetted hourly spot input for an isolated study."""
from pathlib import Path
import calendar,collections,csv,datetime,decimal,hashlib,io,json,math,os,re,sys,time,zipfile
from decimal import Decimal as D
ROOT=Path(__file__).resolve().parent
LAB=ROOT.parent
TEAM=LAB/'teams/extension_transfer'
CACHE=ROOT/'archive'
HERE=LAB.parent
OLD={'macro':HERE/'pip-eight-evidence/macro-archive','classic':HERE/'pip-leap/architecture/archive','origins':HERE/'pip-leap/architecture/origins'}
LOCK=ROOT/'Source-design.json'
PLAN='28be4888afd8c1e7af1cd8148ab0b5c0926e64b3799873b71a0b31233762f917'
GROUPS={'upper':['ADA','AVAX','BNB','BTC','ETH','SOL','XRP'],'next':['DOGE','DOT','ICP','LINK','MATIC','TON','TRX']}
LISTS={k:tuple(t+'USDT'for t in v)for k,v in GROUPS.items()}
SYMS=sorted(sum(GROUPS.values(),[]))
PAIRS=sorted(LISTS['upper']+LISTS['next'])
DATES=[f'{y}-{m:02d}'for y in (2024,2025,2026)for m in range(1,13) if (y,m)<=(2026,11)]
HOUR=3600
def ok(condition,msg='bad research input'):
    if not condition:raise ValueError(msg)
def sha(blob):return hashlib.sha256(blob).hexdigest()
def canon(doc):return (json.dumps(doc,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode()
def read(p,limit=8_000_000):
    ok(p.resolve()==p and p.is_relative_to(HERE)and not p.is_symlink()and p.is_file()and 0<p.stat().st_size<=limit,'path '+p.name)
    return p.read_bytes()
def once(p,blob):
    ok(p.resolve()==p and not p.is_symlink()and p.parent in (ROOT,CACHE))
    if not p.exists():
        with p.open('xb')as f:f.write(blob)
    ok(read(p,55_000_000)==blob,'immutable '+p.name)
    return sha(blob)
def bounds(month):
    y,m=map(int,month.split('-'))
    lo=calendar.timegm((y,m,1,0,0,0))
    return lo,lo+24*HOUR*calendar.monthrange(y,m)[1],1000 if y==2024 else 1000000
def label(sym,month):
    ok(sym in PAIRS and month in DATES)
    return f'{sym}-1h-{month}.zip'
def golden(x):
    ok(type(x)is str and re.fullmatch('[0-9]{1,20}(?:[.][0-9]{1,24})?',x),'decimal')
    return D(x)
def admissible(r):
    op,hi,lo,cl,v,q,t,tq=(golden(r[x])for x in (1,2,3,4,5,7,9,10))
    if not 0<lo<=min(op,cl)<=max(op,cl)<=hi:return 'price'
    if not int(r[8])or not v or not q:return 'inactive'
    with decimal.localcontext(prec=96):
        if t>v or tq>q or bool(t)!=bool(tq):return 'takers'
        if not lo*v*D('.999')<=q<=hi*v*D('1.001'):return 'turnover'
        if t and not lo*t*D('.999')<=tq<=hi*t*D('1.001'):return 'taker_turnover'
    return 'ok'
def decode(sym,month,blob,proof):
    name=label(sym,month)
    ok(60<=len(blob)<=250000 and 70<=len(proof)<=256,'limits')
    ok(proof.decode('ascii').strip().split()==[sha(blob),name],'checksum '+name)
    with zipfile.ZipFile(io.BytesIO(blob))as z:
        ok(len(z.infolist())==1,'member count')
        f=z.infolist()[0]
        ok(f.filename==f.orig_filename==name[:-4]+'.csv'and not(f.flag_bits&1)and 0<f.file_size<=350000,'member')
        raw=z.read(f)
        ok(len(raw)==f.file_size)
        rows=list(csv.reader(io.StringIO(raw.decode('ascii'),newline=''),strict=True))
    start,end,unit=bounds(month)
    count=(end-start)//HOUR
    ok(1<=len(rows)<=count,'rows')
    last=-1
    for r in rows:
        ok(len(r)==12 and all(re.fullmatch('[0-9]{1,18}',r[n]) for n in (0,6,8)),'columns')
        b,e=map(int,[r[0],r[6]])
        ok(start*unit<=b<end*unit and last<b and b<=e<min(end*unit,b+HOUR*unit),'time range / sequence '+name)
        last=b
    latest=-1
    drops=collections.Counter()
    keep=[]
    for i,r in enumerate(rows):
        a,b=int(r[0]),int(r[6])
        overlap=latest>=a or (i+1<len(rows)and int(rows[i+1][0])<=b)
        latest=max(b,latest)
        reason=admissible(r)
        if overlap:reason='overlap'
        elif a%(HOUR*unit):reason='off_hour'
        elif b!=a+HOUR*unit-1:reason='truncated'
        if reason!='ok':drops[reason]+=1;continue
        keep.append([sym,a//unit,*r[1:5]])
    ok(len(keep)+sum(drops.values())==len(rows))
    info=dict(file=name,sha256=sha(blob),zip_bytes=len(blob),proof_sha256=sha(proof),member_sha256=sha(raw),expected=count,
         bars=len(rows),usable=len(keep),missing=count-len(keep),discarded=dict(drops),first_open=int(rows[0][0]),last_close=int(rows[-1][6]),unit=unit)
    return keep,info
def inventories():
    cache={}
    for pair in PAIRS:
        for month in DATES:
            name=label(pair,month)
            found=[]
            for key,folder in OLD.items():
                z=folder/name;c=folder/(name+'.CHECKSUM')
                if not z.exists() or not c.exists():continue
                h=sha(read(z,250000))
                proof=read(c,256)
                ok(proof.decode('ascii').strip().split()==[h,name])
                found.append(dict(folder=key,sha256=h,proof=sha(proof)))
            if found:
                ok(len({k['sha256']for k in found})==1)
                cache[name]=found[0]
    return cache
def spec(code):
    ok(len(PAIRS)==len(set(PAIRS))==14 and len(DATES)==35)
    ok(sys.version_info[:2]==(3,12),'Python version')
    ok(sha(read(TEAM/'plan.json'))==PLAN,'method invalid')
    ok(re.fullmatch('[a-f0-9]{64}',code)and sha(read(TEAM/'code.json'))==code,'method not locked')
    freeze=json.loads(read(TEAM/'code.json'))['sealed']
    ok(freeze['plan']==PLAN and set(freeze['code'])=={'transfer.py','preflight.py'})
    ok(all(sha(read(TEAM/k))==v for k,v in freeze['code'].items()),'changed replay')
    return dict(plan=PLAN,code=code,dates=DATES,groups=LISTS,found=inventories(),sources={name:sha(read(ROOT/name))for name in ['matrix.py','Sources.md','collect.py','test_matrix.py']})
def seal(code):
    ok(not CACHE.exists()and not LOCK.exists()and not (ROOT/'Downloads.json').exists())
    definition=spec(code)
    print(once(LOCK,canon(dict(at=time.time_ns(),data=definition))),len(definition['found']))
def locked(h):
    b=read(LOCK)
    ok(sha(b)==h,'source lock')
    x=json.loads(b)['data']
    ok(canon(x)==canon(spec(x['code'])),'input state changed')
    return x
def sources(record):
    key=record['folder']
    folder=CACHE if key=='new'else OLD[key]
    name=label(record['symbol'],record['month'])
    a=read(folder/name,250000);b=read(folder/(name+'.CHECKSUM'),256)
    rows,meta=decode(record['symbol'],record['month'],a,b)
    ok(record['info']==meta)
    return rows
def prepare(pin,data):
    sc=locked(pin)
    raw=read(ROOT/'Downloads.json')
    ok(sha(raw)==data)
    doc=json.loads(raw);ok(doc['pin']==pin and doc['count']==len(doc['files'])==490)
    idx={(v['symbol'],v['month']):v for v in doc['files']}
    ok(len(idx)==490)
    out={}
    for key,pairs in LISTS.items():
        stream=io.StringIO(newline='')
        writer=csv.writer(stream,lineterminator='\n')
        writer.writerow(['symbol','utc','open','high','low','close'])
        summaries={}
        for sym in pairs:
            coverage=collections.Counter()
            last_close=-1
            for m in DATES:
                v=idx[sym,m];a,b,unit=bounds(m)
                expected=(b-a)//3600
                coverage['hours']+=expected
                if v['status']=='missing':
                    ok(v['http']==404 and v['folder']=='new' and label(sym,m)not in sc['found'] and v.get('missing')in ('checksum','archive'))
                    coverage['missing_months']+=1
                    continue
                ok(v['status']=='verified')
                name=label(sym,m)
                ok(v['folder']==sc['found'].get(name,{}).get('folder','new'))
                valid=sources(v)
                info=v['info']
                ok(info['unit']==unit and last_close<info['first_open']*(1000000//unit),'month overlap')
                last_close=(info['last_close']+1)*(1000000//unit)-1
                coverage['files']+=1
                coverage['active']+=len(valid)
                coverage['dropped']+=info['bars']-len(valid)
                writer.writerows(valid)
            summaries[sym]=dict(coverage)
        b=stream.getvalue().encode('ascii')
        h=once(ROOT/(key+'.csv'),b)
        out[key]=dict(file=key+'.csv',sha256=h,length=len(b),coverage=summaries)
        print(key,h,len(b),sum(u.get('active',0)for u in summaries.values()))
    print('prepared',once(ROOT/'Prepared.json',canon(dict(source=pin,downloads=data,plan=PLAN,code=sc['code'],groups=out))))
if __name__=='__main__':
    if sys.argv[1]=='seal':seal(sys.argv[2])
    elif sys.argv[1]=='prepare':prepare(*sys.argv[2:])
    else:raise SystemExit(2)
