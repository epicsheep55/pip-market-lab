"""One saved, public, local screen per request. No scheduling, signing, accounts or live orders."""
from rules import *
from pathlib import Path
import sys,json,hashlib,time,gzip,io
HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'comparison'
SUPPORT=HERE.parent/'delay'
OUT=HERE/'packets'
SEAL=HERE/'Frozen.json'
DEPS={'comparison/compare.py':'65535469e5b086bba1dc8c0168b172e7e2be5acde22bf363778fc877e32ed2a9',
'comparison/sample.py':'c11efa8b0fbb0e74157a95c98db192e327a09616b0a597f10f7ba5de699b8325',
'delay/rule.py':'958d26aa528236c1c139337bec1ab14556b0692567105622e62f5f81c79204b9',
'delay/sample_one.py':'2fd2cb2d9e21cebf0905852e6cc2635c28a66b4b15c0a0d3df9703d9f72bbed0'}
PROGRAM=('rules.py','capture.py','Plan.md','test_periods.py','release.py')
def enc(o):
    return json.dumps(o,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(p):
    need(p.resolve()==p and p.is_file() and not p.is_symlink()and p.stat().st_size<=5000000,'path')
    return p.read_bytes()
def put(p,b):
    need(p.resolve()==p and p.parent.resolve()==p.parent and not p.is_symlink(),'unsafe')
    with p.open('xb')as f:f.write(b)
    need(raw(p)==b,'readback')
    return sha(b)
def schema():
    files={k:sha(raw(HERE/k))for k in PROGRAM}
    need(all(sha(raw(HERE.parent/k))==s for k,s in DEPS.items()),'dependency')
    return dict(files=files,deps=DEPS,times=[[list(allowed(i,j)) for j in range(4)] for i in range(4)])
def dependencies():
    for k,s in DEPS.items():
        need(sha(raw(HERE.parent/k))==s,'reader')
    sys.path[:0]=[str(SOURCE),str(SUPPORT)]
    import sample_one as witness
    import compare as original
    import sample
    need(all(Path(m.__file__).resolve()==p for m,p in [(witness,SUPPORT/'sample_one.py'),(original,SOURCE/'compare.py'),(sample,SOURCE/'sample.py')]))
    need(tuple(original.TEAMS)==TEAMS)
    return witness,original
def freeze():
    now=time.time()
    need(now<FIRST-60 and not SEAL.exists()and not OUT.exists())
    schema()
    witness,c=dependencies()
    witness.sources()
    rec=dict(frozen_at=now,terms=schema())
    OUT.mkdir()
    print('lock',put(SEAL,enc(rec)))
def locked(pin):
    b=raw(SEAL)
    need(sha(b)==pin and OUT.is_dir() and OUT.resolve()==OUT,'study')
    x=json.loads(b)
    need(x['terms']==schema() and number(x['frozen_at']) and x['frozen_at']<FIRST-60)
    return dependencies()
def file(i,j):
    allowed(i,j)
    return OUT/f'{i}-{j}.json.gz'
def prepare(packet):
    result={k:packet[k]for k in ('started','cycle','as_of','fresh_for','ticket','deduction','coins','saved','state','research','trading')}
    rows=[]
    fields='base quote team symbol bid ask at valid_until min_order yes waiting passed volume'.split()
    for team in packet['teams']:
        need(type(team.get('key'))is str)
        group=dict(key=team['key'],tracking=team['tracking'],count=team['count'],rounds=team['rounds'],faults=team['faults'],error=bool(team.get('error')),rows=[])
        for row in team['rows']:
            z={k:row[k]for k in fields if k in row}
            z['vetoes']=[1] if row.get('vetoes') else []
            if type(row.get('vetoes'))is not list:z['vetoes']=None
            votes=row.get('votes')
            z['votes']=[dict(agent=t.get('agent'),vote=t.get('vote'))if type(t)is dict else {} for t in votes] if type(votes)is list and len(votes)<=20 else None
            need(len(enc(z))<=3600)
            group['rows'].append(z)
        rows.append(group)
    result['teams']=rows
    return result
def validate(rec,i,j,stamp,pin,w,c):
    need(rec['seal']==pin and rec['i']==i and rec['j']==j and rec['state']=='ready')
    a,b=allowed(i,j)
    x=rec['health'];sent=rec['sent'];end=rec['received'];p=rec['packet'];now=rec['checked']
    need(a<=x['checked_at']<=now<=sent<=end<=b and 0<=end-sent<8 and end<=stamp,'clock')
    need(number(p['started']) and 0<p['started']<=p['as_of'],'run')
    w.check_before_read(x,now,sent,p['started'])
    c.header(p,end)
    need(sha(enc(p))==rec['digest'],'packet')
def take(i,j,pin,mode):
    w,c=locked(pin)
    path=file(i,j);begin,finish=allowed(i,j);now=time.time()
    need(not path.exists() and begin<=now,'outside or duplicate')
    meta=dict(i=i,j=j,seal=pin,checked=now,state='missing')
    try:
        need(valid_time(i,j,now),'missed')
        need(len(mode)<1200 and mode!='skip','health')
        h=c.uns(bytes.fromhex(mode))
        w.health_check(h,now)
        need(valid_time(i,j,h['checked_at']),'health')
        w.sources()
        need(valid_time(i,j,time.time())and time.time()-h['checked_at']<=15,'clock')
        start,end,packet=c.readlocal()
        small=prepare(packet)
        obj=dict(meta,health=h,sent=start,received=end,digest=sha(enc(small)),packet=small,state='ready')
        validate(obj,i,j,time.time(),pin,w,c)
    except Exception as e:
        label=str(e) if type(e)is ValueError and str(e)in ('health','missed','clock','run','unavailable','response','version','expired','health_timing') else type(e).__name__
        obj=dict(meta,cause=label)
    payload=gzip.compress(enc(obj),compresslevel=4,mtime=0)
    print('receipt',i,j,obj['state'],obj.get('cause','saved'),put(path,payload))
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze()
    elif len(sys.argv)==6 and sys.argv[1]=='take':take(int(sys.argv[2]),int(sys.argv[3]),sys.argv[4],sys.argv[5])
    else: raise SystemExit(2)
