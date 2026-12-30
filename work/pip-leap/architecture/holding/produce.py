"""Build the public evidence table. Source data are immutable, released files only."""
from paths import *
from hashlib import sha256
from datetime import datetime,timezone
import json
import wire,reconcile
PIN='cef80539a0bd97d73b3d8eceb97731f4df388f6b72d2bfdaca7204d7d6dfb9ac'
UTC=timezone.utc
D=HERE.parent/'depth'
def read(p):
    check(p.resolve()==p and p.is_file() and p.stat().st_size<12000000,'file')
    return p.read_bytes()
def sha(p):return sha256(read(p)).hexdigest()
def dump(data):
    return (json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def doc(p):
    return wire.decode(read(p))
def verify_protocol(lock):
    spec=HERE/'protocol.json'
    check(sha(spec)==PIN,'protocol')
    settings=doc(spec)
    for f in (HERE/'Study.md',D/'Depth.md',D/'capture-lock.json',D/'formula-lock.json',D/'interior.py',D/'wire.py',D/'reconcile.py',reconcile.E):
        check(sha(f)==settings['inputs'][f.name],'early files')
    mod=HERE/'code.json'
    check(sha(mod)==lock,'code')
    text=doc(mod)
    for f in (HERE/'paths.py',HERE/'produce.py',HERE/'test_holding.py'):
        check(sha(f)==text['inputs'][f.name],'code changed')
    times=doc(D/'capture-lock.json')['due']
    prior=datetime.fromisoformat(settings['locked_utc']).timestamp()
    check(prior<=datetime.fromisoformat(text['sealed_utc']).timestamp()<times['2a'],'locked after opening')
    return times
def seal_code():
    times=doc(D/'capture-lock.json')['due']
    check(datetime.now(UTC).timestamp()<times['2a'],'window open')
    check(not any((D/'normalized').glob('[2-9]?.json')),'previous releases')
    text=dict(sealed_utc=datetime.now(UTC).isoformat(),inputs={f:sha(HERE/f)for f in ('paths.py','produce.py','test_holding.py')})
    with (HERE/'code.json').open('xb') as s:s.write(dump(text))
    lock=sha(HERE/'code.json')
    verify_protocol(lock)
    print(lock,text['sealed_utc'])
def data(n,lock):
    check(type(n)is int and 2<=n<=9,'last')
    times=verify_protocol(lock)
    frames={};proof={};ids={}
    for j in range(2,n+1):
        f=D/'scores'/(str(j)+'.json')
        receipt=doc(f)
        check(receipt['index']==j and receipt['calc']==reconcile.LOCK and receipt['pin']==wire.CAPTURE,'proof')
        proof[j]=receipt
        ids[f.name]=sha(f)
        for x in 'ab':
            tag=str(j)+x
            file=D/'normalized'/(tag+'.json')
            view=doc(file)
            check(sha(file)==receipt['receipts'][tag],'frame')
            checked=wire.cross(tag)
            check(checked['slot']==tag and checked['bank']==view['bank'] and checked['rent']is None,'raw source')
            frames[tag]=view
            ids[file.name]=sha(file)
        check(receipt['readings']==interior.compare_paths(frames[str(j)+'a'],frames[str(j)+'b'],None)['readings'],'changed direct readings')
    rows=build(frames,times,n)
    cross=floorcheck(rows,proof)
    base=review(rows,n)
    clocks={tag:{k:x[k]for k in ('clock','bank')}for tag,x in frames.items()}
    return dict(prefix=n,terms=STRUCTURE,identities=ids,proof=cross,rows=rows,aggregate=base,
                protocol=PIN,lock=lock,clocks=clocks,due={tag:times[tag] for tag in frames})
def write(d):
    p=HERE/'certified'
    check(p.resolve()==p,'target')
    p.mkdir(exist_ok=True)
    f=p/('result-'+str(d['prefix'])+'.json')
    check(f.resolve()==f,'output file')
    if not f.exists():
        with f.open('xb')as g:g.write(dump(d))
    check(read(f)==dump(d),'changed result')
    print(f.name,sha(f),d['proof'])
    for c,r in d['aggregate'].items():
        print(c,*[(k,x['priced'],x['reuse']['positive'])for k,x in r['detail'].items()])
if __name__=='__main__':
    if sys.argv[1:]==['lock']:seal_code()
    else:write(data(int(sys.argv[1]),sys.argv[2]))
