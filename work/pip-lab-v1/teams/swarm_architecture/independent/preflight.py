"""Create-only receipt for the independent method and invented outcomes."""
from pathlib import Path
import sys,datetime,json,hashlib
where=Path(__file__).resolve().parent
sys.path.insert(0,str(where))
from oracle import checks
def stamp(x):return hashlib.sha256(x).hexdigest()
def binary(x):return (json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(',',':'))+'\n').encode()
def references():
    paths=['../Plan.md','Challenge.md','vectors.py','supplement.py','oracle.py','preflight.py']
    sample=checks()
    pins={name:stamp((where/name).read_bytes()) for name in paths}
    expected={case.tag:result for case,result in sample}
    return dict(sources=pins,expected=stamp(binary(expected)),cases=len(sample)),sample
def save(path,x):
    blob=binary(x)
    if not path.exists():
        with path.open('xb') as fp:fp.write(blob)
    assert blob==path.read_bytes()
    return stamp(blob)
if __name__=='__main__':
    assert __debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
    pins,_=references()
    file=where/'Preflight.json'
    when=json.loads(file.read_bytes())['at'] if file.exists() else datetime.datetime.now(datetime.timezone.utc).isoformat()
    print(save(file,dict(at=when,**pins)),when)
