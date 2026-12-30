"""PIP-130. Read-only except for the named verifier receipt at cutoff 150."""
from pathlib import Path
from hashlib import sha256
import sys,json,runpy
assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
here=Path(__file__).resolve().parent
reader=here.parents[1]/'teams'/'handoff_four_review'/'verify.py'
operator=here/'compile.py'
prefix='9f9ca5857238959e85516d57f357ed03552304382970065f15804360f902e15e'
def h(b):return sha256(b).hexdigest()
def body(x):return (json.dumps(x,sort_keys=True,indent=2)+'\n').encode()
def read(file):
    assert file.resolve()==file and file.is_file()
    return file.read_bytes()
def subset(data,n):
    v=dict(data,through=n,receipts=data['receipts'][:n-60],closed=[c for c in data['closed']if c['receipt']<=n])
    return body(v)
def earlier(data):
    for n in (97,113,117):
        file=here/f'Release-{n:03d}.json'
        assert read(file)==subset(data,n),n
    frozen=subset(data,149)
    assert h(frozen)==prefix
    assert len(json.loads(frozen)['closed'])==217
    return prefix
def provenance():
    prior=json.loads(read(here/'Verified-117.json'))
    pins=dict(operator=h(read(operator)),reviewer=h(read(reader)),original=h(read(here/'Release-097.json')))
    for k,v in pins.items():assert prior[k]==v
    return pins
def main(arg):
    assert arg in ('pre','save','verify')
    codes=provenance()
    independent=runpy.run_path(str(reader))
    if arg=='pre':
        print('149',earlier(independent['reconstruct'](149)))
        return
    check=independent['verify'](150)
    data=json.loads(read(here/'Release-150.json'))
    assert check['closures']==226 and h(body(data))==check['sha256']
    assert {v['id'] for v in data['closed'] if v['receipt']==150}=={f'PIP-{i}' for i in (211,236,286,290,295,299,304,305,306)}
    archived=read(here/'History-150.json')
    a=json.loads(archived)
    assert a['tool']==h(read(here/'archive_current.py')) and a['through']==150
    assert a['saved']==h(read(here/'History-150.md')) and a['local']+a['public']==a['links']
    if arg=='save':assert a['prior']==h(read(here.parents[3]/'RESUME.md'))
    codes.update(verification=check,history_receipt=h(archived),archive=a['saved'],prefix=earlier(data),checker=h(read(Path(__file__).resolve())))
    dest=here/'Verified-150.json'
    if arg=='save':
        with dest.open('xb')as stream:stream.write(body(codes))
    assert read(dest)==body(codes)
    print(check,'history',a['links'],'prior',codes['prefix'],'final',h(read(dest)))
if __name__=='__main__':
    assert len(sys.argv)==2
    main(sys.argv[1])
