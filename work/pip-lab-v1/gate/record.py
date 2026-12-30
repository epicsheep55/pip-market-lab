"""Invoke a sealed reader and retain only aggregate counts, no external connections."""
from pathlib import Path
import hashlib,sys,re,subprocess,json
D=Path(__file__).resolve().parent
L=D.parent
T=L/'teams/gate_causes'
PIN='088d2799e3ac075ccaf1d4465e7e7daa80a309c9ac282b01bcd7c2b71bd6c785'
def sha(b):return hashlib.sha256(b).hexdigest()
def known(p,h):
    assert p.resolve()==p and p.is_relative_to(L)and p.is_file()
    b=p.read_bytes()
    assert sha(b)==h
    return json.loads(b)
def counts(d):
    if type(d)is dict:
        for k,v in d.items():
            assert re.fullmatch('[a-zA-Z0-9_]{1,60}',k)
            counts(v)
    else:assert type(d)is int and 0<=d<=1_000_000
def main(k,ref):
    assert __debug__ and sys.version_info[:2]==(3,12)
    assert k in '01234' and len(k)==1 and re.fullmatch('[a-f0-9]{64}',ref)
    a=known(L/'visits'/f'window-{k}.json',ref)['summary']
    known(T/'Frozen.json',PIN)
    result=subprocess.run([sys.executable,'-I','-B','-S',str(T/'classifier.py'),k,PIN,ref],
        stdin=subprocess.DEVNULL,capture_output=True,timeout=45,cwd=L.parents[1])
    if result.returncode or result.stderr:raise SystemExit('classifier could not reconcile, no result saved')
    d=json.loads(result.stdout)
    counts(d)
    for name in ('all','seven','mandatory_except_holder'):
        source=a[name];full=d[name]['totals']
        assert full['rows']==source['rows']and full.get('gate_no',0)==source['negative']['MACRO_CHIEF']
        assert full.get('stored_approvals',0)==source['stored_approvals']
    out=(json.dumps(dict(index=int(k),source=ref,method=PIN,collector=sha(Path(__file__).read_bytes()),counts=d),allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode()
    p=D/f'window-{k}.json'
    assert p.resolve()==p
    if not p.exists():
        with p.open('xb')as h:h.write(out)
    assert p.read_bytes()==out
    print('record',k,sha(out))
    for g in ('all','rug_yes','seven','mandatory_except_gate'):
        b=d[g]
        print(g,b['totals']['rows'],b['gate_no']['rows'],{k:s['rows']for k,s in b['by_cause'].items()})
if __name__=='__main__':main(*sys.argv[1:])
