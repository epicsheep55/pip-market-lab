"""Fetch only the five fixed public data/license files. Never fetch or run project code."""
from pathlib import Path
import sys, hashlib, json, urllib.request

HERE=Path(__file__).resolve().parent
PLAN='2d81eed4ef2522914e2d630ec7e534e5c80000fc0c406ca55e7bc40a6e819879'
COMMIT='d2682e5abd848f4aae91897b5d3418e7e7d4d26a'
SOURCES=[
  {
    "path": "LICENSE",
    "size": 1326,
    "sha": "81647840b2d1ded100e6cbc464d0d66732962c2a"
  },
  {
    "path": "data/intraday_levels.parquet",
    "size": 2232121,
    "sha": "bb605ad3af168d70d389a2bf5234a06ce4d6c801"
  },
  {
    "path": "data/intraday_outcomes.parquet",
    "size": 10048032,
    "sha": "becdf0be06e1bda5d1c921055760cbd71d405506"
  },
  {
    "path": "data/intraday_symbols.json",
    "size": 43,
    "sha": "fc4ac7a84397a4200e510178aa6503c87c2503d3"
  },
  {
    "path": "data/intraday_table.parquet",
    "size": 89710,
    "sha": "a11ea218b884c0c79be0b1a8dd5d3f875740c6ef"
  }
]
def check(c):
    if not c:raise ValueError('research source check')
def digest(b):
    return hashlib.sha256(b).hexdigest()
def fresh(f,b):
    check(f.resolve()==f and f.parent in {HERE,HERE/'public'})
    if not f.exists():
        with f.open('xb') as h:h.write(b)
    check(f.read_bytes()==b)

def check_sources(online=False):
    check(digest((HERE/'Plan.md').read_bytes())==PLAN)
    root=HERE/'public'
    check(root.resolve()==root)
    root.mkdir(exist_ok=True)
    verified=[]
    for tx in SOURCES:
        path=tx['path']
        f=root/Path(path).name
        size=tx['size']
        check(0<size<11000000 and f.resolve()==f)
        url='https://raw.githubusercontent.com/Siim/jev-claim-vs-measured/'+COMMIT+'/'+path
        if not f.exists() and online:
            req=urllib.request.Request(url,headers={'User-Agent':'Pip-research/1.0','Accept-Encoding':'identity'})
            with urllib.request.urlopen(req,timeout=28)as stream:
                check(stream.status==200 and stream.geturl()==url)
                body=stream.read(size+1)
        else:body=f.read_bytes()
        check(len(body)==size)
        check(hashlib.sha1(b'blob '+str(size).encode()+b'\x00'+body).hexdigest()==tx['sha'])
        if f.suffix=='.parquet':check(body[:4]==body[-4:]==b'PAR1')
        if f.suffix=='.json':check(json.loads(body)==['BTC','ETH','XRP','BNB','DOGE','LTC'])
        if f.name=='LICENSE':check(b'Siim Haugas' in body)
        fresh(f,body)
        verified.append(dict(file=f.name,source=url,bytes=size,sha256=digest(body)))
    obj=dict(plan=PLAN,reader=digest(Path(__file__).read_bytes()),commit=COMMIT,verified=verified)
    out=(json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()
    fresh(HERE/'Sources.json',out)
    return digest(out)

if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    check(sys.argv[1:]in ([],['--public']))
    print(check_sources('--public'in sys.argv))
