"""Offline PIP-100 loader and content pins. No data opened by synthetic checks."""
import hashlib
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import model as m

OLD=HERE.parent/'solana_range'
SOURCE=HERE.parents[1]/'solana_history'/'three.csv'
CSV='88e0ec45d043ba0509c482ba9c5d442343895a70c6f58e46807d2d557a78a563'
ARCHIVE='54b7c14e6bf7afed0f566154ab27d2aeb305a3ce23ed2c36d2f6d542aeb2f2b3'
OLD_SEAL='9f9ce588cc8ce7f34735b8f86daaf536b156c08a9160fbb106736941fe1f95b1'
FILES=('Plan.md','Schema.md','model.py','run.py','tests.py',
       'critic/proof.py','critic/Proof.json','critic/Critique.md')


def env():
    m.require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
              and sys.dont_write_bytecode and not sys.flags.optimize,'Python 3.12 -I -B -S')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def data(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')


def create(filename,content):
    dest=HERE/filename
    raw=data(content)
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(raw)
    m.require(dest.read_bytes()==raw,'evidence conflict')
    return sha(raw)


def read(path,pin):
    raw=path.read_bytes()
    m.require(sha(raw)==pin,'digest '+path.name)
    return raw


def method():
    original=json.loads(read(OLD/'Seal.json',OLD_SEAL))
    for doc in ('Plan.md','Schema.md'):
        read(OLD/doc,original['files'][doc])
    return dict(study='PIP-100',original_method=OLD_SEAL,original_results=ARCHIVE,source=CSV,
                files={name:sha((HERE/name).read_bytes()) for name in FILES})


def confirm(seal):
    meta=json.loads(read(HERE/'Seal.json',seal))
    m.require(meta['method']==method(),'source drift')


def amount(s):
    m.require(re.fullmatch(r'[0-9]+(?:\.[0-9]{1,8})?',s),'decimal format')
    whole,_,part=s.partition('.')
    val=int(whole)*100_000_000+int(part.ljust(8,'0'))
    m.require(val>0,'price')
    return val


def parse(raw):
    m.require(raw.endswith(b'\n') and b'\r' not in raw,'LF only')
    head,*lines=raw.decode('ascii')[:-1].split('\n')
    m.require(head=='symbol,utc,open,high,low,close','header')
    tapes={n:{} for n in m.NAMES}
    prev=('',0)
    for row in lines:
        s,t,op,hi,lo,cl=row.split(',')
        m.require(s in tapes and re.fullmatch('[1-9][0-9]{9}',t),'market')
        t=int(t)
        m.require(prev<(s,t) and m.WARM<=t<m.END and t%m.H==0,'ordering')
        q=m.BAR(*map(amount,(op,hi,lo,cl)))
        m.require(q.low<=min(q.open,q.close)<=max(q.open,q.close)<=q.high,'OHLC')
        tapes[s][t]=q
        prev=s,t
    return tapes


def score(seal):
    env()
    confirm(seal)
    old=json.loads(read(OLD/'Results.json',ARCHIVE))
    m.require(old['seal']==OLD_SEAL and old['input']==CSV,'legacy binding')
    tapes=parse(read(SOURCE,CSV))
    result=m.evaluate(tapes,old)
    result.update(seal=seal,input=CSV,original=ARCHIVE,baseline_matches=24,
                  inventory={s:dict(rows=len(t),absent=(m.END-m.WARM)//m.H-len(t)) for s,t in tapes.items()})
    confirm(seal)
    read(OLD/'Results.json',ARCHIVE)
    read(SOURCE,CSV)
    return create('Results.json',result)


if __name__=='__main__':
    m.require(len(sys.argv)==2,'requires method pin after freeze')
    print(score(sys.argv[1]))
