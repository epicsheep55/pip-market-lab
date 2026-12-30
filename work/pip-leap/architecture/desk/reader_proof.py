"""Publish the verified startup diagnostic outside the future review windows."""
from pathlib import Path
from datetime import datetime,timezone
import json,hashlib
P=Path(__file__).resolve().parent
APP=P.parents[3]/'outputs'
ARCH=P.parent/'normal'
BASE=APP/'Pip-Leap/Desk'
def check(v):
    if not v:raise ValueError('Reader report verification')
def sha(b):return hashlib.sha256(b).hexdigest()
def read(f,h):
    check(f.resolve()==f and f.stat().st_size<10_000_000)
    b=f.read_bytes();check(sha(b)==h)
    return b
def report():
    source='7cba5df4f2b48717f754583ec16cae2cb530ac48980f134df6d5a9211c439b87'
    driver='06b890e005640b90b63178fd8a91f712608cea7584ff4fb8a09a85b55ca65110'
    digest='5c86153b613111497f795872bc0987c63a3c1439567256d513e62d9806dc5bb5'
    release='c3828c200831b3bb004cf6b696b9d9c24e351b41153ee65ac00252d08a05b0a8'
    raw=read(ARCH/'post-test-result.json',digest)
    info=json.loads(raw)
    z=json.loads(read(ARCH/'post-test-begin.json','02c9940b5ccdc8a7fbd9a97e13d6c355da1bcfcef7d0838d991dcfae215cb83a'))
    check(z['driver']==driver and z['reader']==source)
    read(ARCH/'probe_reader.py',driver)
    file=APP/'Pip-Markets/Reliability/Source-files.json'
    check(json.loads(read(file,release))['data/feeds.py']==source)
    read(APP/'crypto_consensus/data/feeds.py',source)
    check(info['start']<=z['at']<=info['end']<1798398000 and info['end']-info['start']<5)
    check(info['state']=='accepted'and info['once']is True and info['pool_matches']==1 and info['listed']==1443)
    check(info['previous_limit_exceeded']is True and info['within_limit']is True and 2000000<info['bytes']==2929427<4000000)
    check(0<=info['age']<=120 and info['fields']==6)
    when=datetime.fromtimestamp(info['end'],timezone.utc).isoformat(timespec='seconds')
    data=dict(test='One public post-install request for the pool behind the 134 oversized reports',
        utc=when,bytes=info['bytes'],old_limit=2000000,new_limit=4000000,pools=info['listed'],
        matches=info['pool_matches'],fields=info['fields'],response_age_seconds=info['age'],
        note='Diagnostic outside normal scanning. The report supplied six fields. No vote, swap, or profit is implied.',
        installed_manifest=release,reader_sha256=source,receipt_sha256=digest)
    content=(json.dumps(data,indent=2)+'\n').encode()
    target=BASE/'Reader-check.json'
    check(target.resolve()==target)
    if not target.exists():
        with target.open('xb')as h:h.write(content)
    check(read(target,sha(content))==content)
    return sha(content)
if __name__=='__main__':print(report())
