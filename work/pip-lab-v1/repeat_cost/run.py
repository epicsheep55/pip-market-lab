"""Compare policies only after a released, independently checked source. No provider calls."""
from pathlib import Path
from hashlib import sha256
import json,time,sys,re
HERE=Path(__file__).resolve().parent
P=HERE.parent/'direct_hour'
PIN='768bc73582a6b9cd4a50e75e47f4c549fda359f83b7eb7dd2805ae33c123efab'
VALIDATOR='a88530744ca73d75595655366cc98772e60bf95ca0ee0b8b2728ae4783bacf1d'
LOCK='ce645be4dc5af666b2a1778ed1b71ffd52a18ead2bb3de54edcb74ea7d88e479'
def require(value):
    if not value:raise ValueError('evidence mismatch')
def load(p,h=None):
    require(p==p.resolve() and p.is_file()and 0<p.stat().st_size<4000000)
    b=p.read_bytes()
    require(h is None or sha256(b).hexdigest()==h)
    return b
def fingerprint():
    sealed=json.loads(load(P/'Design.json',PIN))
    for file,pin in sealed['study']['sources'].items():load(P/file,pin)
    load(P/'verify.py',VALIDATOR)
    load(HERE.parent/'teams/direct_hour_audit/audit.py',LOCK)
    names=['Plan.md','run.py','ledger.py','test.py','Earlier-test.py','Earlier.md']
    return dict(parent=PIN,validator=VALIDATOR,independent=LOCK,
                files={k:sha256(load(HERE/k)).hexdigest() for k in names})
def encode(o):
    return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')
def save(name,o):
    b=encode(o)
    p=HERE/name
    require(p.resolve()==p and p.parent==HERE)
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    require(load(p)==b)
    return sha256(b).hexdigest()
def main(args):
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__ and sys.version_info[:2]==(3,12))
    now=time.time_ns()//1000000
    design=fingerprint()
    if args==['seal']:
        require(now<1798429980000)
        print('sealed',save('Design.json',dict(at=now,design=design)))
        return
    cmd,count,pin,parent,ref=args
    require(cmd=='read'and count in ('5','10')and all(re.fullmatch('[0-9a-f]{64}',k)for k in (pin,parent,ref)))
    n=int(count)
    lock=json.loads(load(HERE/'Design.json',pin))
    require(type(lock['at'])is int and 0<lock['at']<1798429980000 and lock['design']==design)
    require(now>1798429980000+(n*2-1)*3600000+71000)
    sys.path[:0]=[str(HERE),str(P)]
    import ledger as l
    import release as r
    import verify as v
    require(Path(v.__file__)==P/'verify.py' and Path(r.__file__)==P/'release.py')
    require(Path(l.__file__)==HERE/'ledger.py')
    mainfile=P/('Summary-%02d.json'%n)
    proof=P/('Verified-%02d.json'%n)
    raw=load(mainfile,parent)
    checked=load(proof,ref)
    record=json.loads(raw)
    require(len(record['inputs'])==n*2 and record['pin']==PIN)
    require(encode(r.build(PIN,record['inputs']))==raw)
    flat=r.pairs(r.previous(PIN,record['inputs']))
    verified=v.compare(flat,record)
    expected=dict(source=parent,method=PIN,validator=LOCK,script=VALIDATOR,count=len(flat),
                  summary_profiles_checked=verified,controls=v.test())
    require(encode(expected)==checked)
    blocks=[{q['asset']:q for q in flat if q['block']==i}for i in range(n)]
    require(all(set(z)==set(l.ASSETS) for z in blocks))
    result=l.result(blocks)
    require(encode(r.build(PIN,record['inputs']))==raw and design==fingerprint())
    h=save('Replay-%02d.json'%n,dict(pin=pin,parent=parent,proof=ref,result=result))
    print('report',n,h)
    for policy,d in result['plans']['three_reference']['competing'].items():
        print(policy,d['bought'],d['sold'],d['reuses'],d['unresolved'],d['net'],d['hold'],d['checks'])
if __name__=='__main__':main(sys.argv[1:])
