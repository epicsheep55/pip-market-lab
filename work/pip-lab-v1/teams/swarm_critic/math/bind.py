"""Small local receipts, no external dependencies."""
from pathlib import Path
import datetime as dt, hashlib,json,sys
DIR=Path(__file__).resolve().parent

def read(name):
    p=DIR/name
    if not p.is_file() or not p.resolve().is_relative_to(DIR.parent) or p.is_symlink():
        raise ValueError(name)
    return p.read_bytes()

def hashone(name):
    return hashlib.sha256(read(name)).hexdigest()

def encode(data):
    return (json.dumps(data,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')

def output(name,blob):
    path=DIR/name
    if path.resolve().parent!=DIR or path.is_symlink():
        raise ValueError(name)
    if not path.exists():
        with path.open('xb') as stream:
            stream.write(blob)
    if read(name)!=blob:
        raise ValueError('changed '+name)
    print(name,hashone(name))

def verified(name, digest):
    if hashone(name)!=digest:
        raise ValueError('receipt hash')
    for f,a in json.loads(read(name))['items'].items():
        if hashone(f)!=a:
            raise ValueError(f)

def seal(name,*filenames):
    if len(filenames)!=len(set(filenames)) or not filenames:
        raise ValueError('inputs')
    doc={'items':{n:hashone(n) for n in filenames},'instant':dt.datetime.now(dt.UTC).isoformat(),'runtime':sys.version.split()[0]}
    output(name,encode(doc))

if __name__=='__main__':
    if sys.version_info[:2]!=(3,12) or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError('expected Python 3.12 -B -I -S')
    if sys.argv[1]=='seal':
        seal(*sys.argv[2:])
    elif sys.argv[1]=='check':
        verified(*sys.argv[2:])
        print('ok')
    else:
        raise ValueError('seal/check')
