"""Local operator adapter for the reviewed pure counter. Aggregates only."""
from pathlib import Path
from hashlib import sha256
from importlib.util import spec_from_file_location,module_from_spec
import json,sys
here=Path(__file__).resolve().parent
lab=here.parent
public=lab.parents[1]/'outputs/crypto_consensus/runtime/mainnet'
def check(v):
    if not v:raise ValueError('input check')
def hx(p):
    check(p==p.resolve() and p.is_file())
    return sha256(p.read_bytes()).hexdigest()
def unique(items):
    x=dict(items);check(len(x)==len(items));return x
def rows(f):
    check(public.resolve()==public and f==f.resolve()and f.is_file() and f.stat().st_size<=9*1024**2)
    with f.open('rb')as z:
        for line in z:
            check(line.endswith(b'\n') and len(line)<1024**2)
            yield json.loads(line,object_pairs_hook=unique)
def main():
    check(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
    x=lab/'teams/brief_review/expanded/recount/recount.py'
    check(hx(x)=='57a9c1fcaced6556c0af4ebbb753674ad622cde8b81249cbc8ae3c091cb97c2a')
    spec=spec_from_file_location('independent_count',x);core=module_from_spec(spec);spec.loader.exec_module(core)
    files=[public/('decisions'+n+'.jsonl') for n in ('.3','.2','.1','')]
    identity=lambda:{f:f.stat().st_ino for f in files if f.exists()}
    before=identity()
    def messages():
        f=public/'execution.jsonl'
        key=lambda:(f.stat().st_ino,f.stat().st_size,f.stat().st_mtime_ns)
        k=key()
        for row in rows(f):
            if 'blocked_ballot' in row:
                yield {j:row[j]for j in ('at','blocked_cycle','blocked_ballot','armed','pending','message')if j in row}
        check(key()==k)
    def visits():
        for f in before:
            for d in rows(f):
                if core.LOOKBACK<=d['at']<core.END:yield d
    result=core.counts(visits(),messages());check(before==identity())
    approved=here/'Counts.json'
    check(hx(approved)=='3d5b6954cf2d8cd94aebef478c04e3c43458aeaa2f125e6e7037f2dfb9a9f35d')
    q=json.loads(approved.read_bytes())['after_switch']
    m={k:q[k] for k in ('reviews','unique_pools','approvals','approval_pools','reverse_below')}
    for key in ('old','sol'):
        m[key]=q['linked']['all'][key];m['first_'+key]=q['linked']['first'][key]
    check(result==m and all(type(v)is int for v in result.values()))
    data=(json.dumps(dict(inputs=hx(approved),verifier=hx(x),adapter=hx(Path(__file__).resolve()),independent=result),sort_keys=True,indent=2)+'\n').encode()
    p=here/'Recount.json'
    if not p.exists():
        with p.open('xb')as out:out.write(data)
    check(hx(p)==sha256(data).hexdigest())
    print(hx(p),result)
if __name__=='__main__':
    try:main()
    except ValueError as ex:
        reason=str(ex)
        if reason in ('duplicate decision','history digest','vote value','quote binding','history order','invalid reference','missing or ambiguous refusal','refusal state','refusal timing','cycle or faults','input check','invalid public fields','quote conversion','evidence binding'):print(reason)
        raise SystemExit('Recount withheld')
    except Exception:raise SystemExit('Independent check incomplete')
