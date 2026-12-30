"""Input hashes only. No price reads until the protocol has been frozen."""
from datetime import datetime,UTC
from pathlib import Path
import sys,json,hashlib
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
OLD=LAB/'teams'/'quantity_hold'
BARS=LAB/'venue_public'
pin=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
load=lambda file:json.loads(file.read_bytes())
symbols='BNB BTC ETH SOL TAO XRP ZEC'.split()

def freeze():
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert pin(HERE/'Plan.md')=='2f9ed6b4d55aacad6420a9ee24bf949668964f9d2cf2fad13c92e5b1a5b6a30c'
    assert pin(BARS/'Manifest.json')==load(OLD/'Source.json')['manifest']
    files=[HERE/'Plan.md',HERE/'inputs.py',BARS/'Manifest.json',OLD/'Plan.md',OLD/'Source.json',OLD/'Receipt.json']
    manifest=load(BARS/'Manifest.json')
    for s in symbols:
        p=BARS/(s+'.csv')
        assert pin(p)==manifest['files'][p.name]
        files.append(p)
    for k in ('Rules.json','Sales.csv','Accounts.csv'):
        p=OLD/k
        assert pin(p)==load(OLD/'Receipt.json')['outputs'][k]
        files.append(p)
    return {str(p.relative_to(LAB).as_posix()):pin(p) for p in files}
def save(p,data):
    assert p==p.resolve() and p.parent==HERE
    raw=(json.dumps(data,indent=2,sort_keys=True)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(raw)
    assert p.read_bytes()==raw
def now():return datetime.now(UTC).replace(microsecond=0).isoformat()
def audit():
    assert freeze()==load(HERE/'Sources.json')['files']
    return dict(inputs=pin(HERE/'Sources.json'),calculator=pin(HERE/'calculate.py'))
if __name__=='__main__':
    mode,=sys.argv[1:]
    assert mode in ['inputs','code','verify']
    src=HERE/'Sources.json'
    code=HERE/'Method.json'
    if mode=='inputs':
        assert not src.exists()
        save(src,dict(utc=now(),files=freeze()))
    print('sources',pin(src))
    if mode=='code':
        assert not code.exists()
        save(code,dict(utc=now(),program=audit()))
    if mode!='inputs':
        assert audit()==load(code)['program']
        print('code',pin(code))
