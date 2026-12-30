"""Compare exits on each earlier, fixed purchase. Inputs come only from the sealed public study."""
from pathlib import Path
import time,json,sys,hashlib
from collections import Counter
from economics import *
from separate import compare,audit
D=Path(__file__).resolve().parent
SRC=D.parents[2]/'pip-forward-lab'
APP=D.parents[2]/'pip-marks'
LOCK=D/'Frozen.json'
START=1798307100
MID=1798345500
END=1798383900
PINS={'locked.json':'6fa3a42c27d85102f116b4d10eab45aa34f10830a88892226ef3111eb1cb4578',
  'prices-a.json':'3c9d6cd34c69a00725dbcb07a21d0f5c06bcd86728211b3e890df65548fd4e60',
  'plan.md':'b0d945fd39c11304a914c65cacbede4b7f2291d045023d9bca2d6239d994006a',
  'forward.py':'9c57b72941a66757a619291d20fb1abc2a71609cb62d7e41117c3f56b01d3f15'}
BOOK='0d35292618d5a30d3de7cd9fa10b7f8e83935c589ce457b6f190cefecbab5d6b'
def grab(p):
    require(p.resolve()==p and p.is_file()and p.stat().st_size<20_000_000,'wrong path')
    return p.read_bytes()
def digest(p):return hashlib.sha256(grab(p)).hexdigest()
def encode(z):return (json.dumps(z,indent=2,allow_nan=False,sort_keys=True)+'\n').encode()
def put(p,z):
    require(p.resolve()==p and p.parent==D,'destination')
    b=encode(z)
    if p.exists():require(grab(p)==b,'different result')
    else:
        with p.open('xb')as f:f.write(b)
    return digest(p)
def verify_earlier():
    require(all(digest(SRC/p)==h for p,h in PINS.items()),'prior design')
    require(digest(APP/'live/book.py')==BOOK,'exit criteria changed')
def inputs():
    return {n:digest(D/n)for n in ('Design.md','economics.py','separate.py','evaluate.py','test_exits.py')}
def freeze():
    now=time.time()
    require(MID<now<END and not LOCK.exists()and not (SRC/'prices-b.json').exists(),'window')
    require(not any((SRC/'b').glob('*.json')),'second half present')
    verify_earlier()
    print(put(LOCK,dict(at=now,files=inputs(),forward=PINS,book=BOOK)))
def check_lock(pin):
    require(digest(LOCK)==pin,'seal')
    s=json.loads(grab(LOCK))
    require(MID<s['at']<END and s['files']==inputs()and s['forward']==PINS and s['book']==BOOK,'wrong study')
def case(entry,series,cut):
    start=entry['start']
    require(start==entry['at']+300 and start%300==0 and start+900<=cut,'purchase')
    raw=prices(series,start,3)
    require(raw is not None,'original candles')
    sample=simulate(entry,'original',raw)
    method=audit(entry,[series[t]for t in range(start,start+900,300)],'original',False)
    require(sample==method,'15 min independent replay')
    rec=sample['sales'][0]
    require(entry['end']==start+(rec['bar']+1)*300 and entry['amount_out']==rec['usd'],'15 min price')
    require(abs(entry['net']-dollars(sample['net']))<1e-11 and entry['exit']=={'hard':'stop','time':'time'}[sample['why']],'15 min amount')
    out=dict(original=sample)
    if start+3600>cut:return out|{'status':'late'}
    curve=prices(series,start,12)
    if curve is None:return out|{'status':'missing'}
    raw=[series[t]for t in range(start,start+3600,300)]
    out.update(status='ready')
    for key,stress in (('standard',False),('stress',True)):
        z=compare_one(entry,curve,stress)
        compare(entry,raw,z,stress)
        out[key]=z
    require(out['standard']['results']['original']==sample,'control')
    return out
def release(digest_lock,period):
    check_lock(digest_lock)
    require(period in ('a','b'),'period')
    through='a'if period=='a'else'ab'
    sets={}
    status={}
    ledgers={}
    for part in through:
        snap='prices-'+part+'.json'
        rec=json.loads(grab(D/snap)if (D/snap).is_file()else grab(SRC/snap))
        sets[snap]=rec
        if part=='a':
            require(hashlib.sha256(encode(rec)).hexdigest()==PINS[snap],'period a')
        require(rec['start']==START and rec['until']==(MID if part=='a'else END),'cut')
        data={}
        for r in rec['ledgers']:
            if r['stress']or r['rule']=='cash':continue
            key=r['existing'],r['rule']
            require(type(key[0])is bool and key[1]in NAMES and key not in data,'selector')
            require(r['exits']==len(r['trades']),'counts')
            data[key]=r
        require(len(data)==10,'missing selector')
        ledgers[part]=data
    anchor=sets['prices-'+period+'.json']
    need_data={(h,k) for h in (False,True)for k in NAMES}
    require(set(ledgers[period])==need_data,'arms')
    for tag in through:
        cut=MID if tag=='a'else END
        for name in ('JOB','SOLC','TAPP','Freenet'):
            on_disk=D/(tag+'-'+name+'.json')
            if not on_disk.exists():on_disk=SRC/tag/(name+'.json')
            expected=anchor['sources'][tag+name]
            if expected['status']!='ok':
                require(expected['status']=='unavailable','source failure')
                status[tag,name]={}
                continue
            raw=json.loads(grab(on_disk))
            require(digest(on_disk)==expected['sha256'],'price source')
            require(raw['symbol']==name and raw['cut']==cut and raw['block']==tag,'source key')
            require(hashlib.sha256(encode(raw['data'])).hexdigest()==raw['hash'],'price data')
            by={}
            for t,*q in raw['data']['bars']:
                require(type(t)is int and t%300==0 and t+300<=cut and t not in by and len(q)==5,'source time')
                by[t]=q
            status[tag,name]=by
    rows=[]
    for (existing,name),track in sorted(ledgers[period].items()):
        require([r for r in track['trades']if r['at']<MID]==ledgers['a'][existing,name]['trades'],'different first half entries')
        for ix,t in enumerate(track['trades']):
            tag='a' if t['at']<MID else 'b'
            cut=MID if tag=='a' else END
            require((START if tag=='a'else MID)<=t['at']<cut and (t['at']-START)%1200==0,'timing')
            require(anchor['rows'][(t['at']-START)//1200]['pick'][name]==t['asset'],'original selection')
            info=case(t,status[tag,t['asset']],cut)
            rows.append(dict(rule=name,existing=existing,part=tag,id=ix,entry=t,**info))
    groups=[]
    for tag in (list(through)+(['both']if period=='b'else[])):
        for (existing,name),track in sorted(ledgers[period].items()):
            subset=[r for r in rows if (r['existing'],r['rule'])==(existing,name)and(tag=='both'or r['part']==tag)]
            ready=[r for r in subset if r['status']=='ready']
            unresolved=track['unresolved']
            held=bool(unresolved and (tag=='both'or (tag=='a')==(unresolved['at']<MID)))
            groups.append(dict(rule=name,existing=existing,part=tag,original=len(subset),unresolved=held,
              status=dict(Counter(v['status']for v in subset)),common=len(ready),
              standard=describe(ready,False),stress=describe(ready,True)))
    return dict(lock=digest_lock,through=period,records=rows,summary=groups,source={n:hashlib.sha256(encode(v)).hexdigest() for n,v in sets.items()})
def command(period,lock):
    verify_earlier()
    require(time.time()>=(MID if period=='a'else END))
    r=release(lock,period)
    print(put(D/('exits-'+period+'.json'),r),len(r['records']))
    for g in r['summary']:
        if g['existing']or g['part']!=period:continue
        p=g['standard']
        print(g['rule'],g['status'],[p[k]['wins']for k in METHODS+('ideal','ideal_without_storage')],p['staged']['ends'],p['staged']['first'])
if __name__=='__main__':
    if sys.argv[1:]==['lock']:freeze()
    elif len(sys.argv)==3:command(*sys.argv[1:])
    else:raise ValueError('mode')
