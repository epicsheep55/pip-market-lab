"""PIP-115 content binding and post-release runner. Only the specified local public CSV."""
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
sys.path.insert(0,str(HERE))
import replay

PLAN=LAB/'channel_trial'/'Plan.md'
TAPE=LAB/'solana_history'/'three.csv'
PLAN_PIN='86f06c49e2f61f8dbb19050d3bdfcbd97158298e25ddf53cac31d6723d0873eb'
TAPE_PIN='88e0ec45d043ba0509c482ba9c5d442343895a70c6f58e46807d2d557a78a563'
FILES=('replay.py','check.py','artificial.py','Method.md')


def runtime():
    replay.expect(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
                  sys.dont_write_bytecode and not sys.flags.optimize,'Python 3.12 -I -S -B')


def sha(raw):
    return sha256(raw).hexdigest()


def encoded(x):
    return (json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')


def evidence(name,x):
    raw=encoded(x)
    dest=HERE/name
    if not dest.exists():
        with dest.open('xb') as h:
            h.write(raw)
    replay.expect(dest.read_bytes()==raw,'existing evidence differs '+name)
    return sha(raw)


def bound(path,pin):
    data=path.read_bytes()
    replay.expect(sha(data)==pin,'input pin '+path.name)
    return data


def method():
    bound(PLAN,PLAN_PIN)
    # Digest verification only. No CSV interpretation before scoring release.
    bound(TAPE,TAPE_PIN)
    return dict(study='PIP-115',plan=PLAN_PIN,csv=TAPE_PIN,
                sources={f:sha((HERE/f).read_bytes()) for f in FILES})


def verify(pin):
    manifest=json.loads(bound(HERE/'Seal.json',pin))
    replay.expect(manifest['method']==method(),'method changed')


def price(s):
    replay.expect(re.fullmatch(r'[0-9]+(?:\.[0-9]{1,8})?',s),'plain price')
    a,_,b=s.partition('.')
    n=int(a)*10**8+int(b.ljust(8,'0'))
    replay.expect(n>0,'positive price')
    return n


def parse(raw):
    replay.expect(raw.endswith(b'\n') and b'\r' not in raw,'LF only')
    fields,*lines=raw.decode('ascii')[:-1].split('\n')
    replay.expect(fields=='symbol,utc,open,high,low,close','CSV header')
    tapes={s:{} for s in replay.ASSETS}
    prev=('',0)
    for row in lines:
        sym,sec,*prices=row.split(',')
        replay.expect(sym in tapes and len(prices)==4 and re.fullmatch('[1-9][0-9]{9}',sec),'columns')
        at=int(sec)
        replay.expect(replay.WARM<=at<replay.END and at%replay.HR==0 and prev<(sym,at),'hour ordering')
        bar=replay.OHLC(*map(price,prices))
        replay.expect(bar.low<=min(bar.open,bar.close)<=max(bar.open,bar.close)<=bar.high,'bounds')
        tapes[sym][at]=bar
        prev=sym,at
    return tapes


def score(seal):
    runtime()
    verify(seal)
    tapes=parse(bound(TAPE,TAPE_PIN))
    records,extras=replay.run(tapes)
    verify(seal)
    root=evidence('Paths.json',records)
    counts={s:dict(rows=len(tape),missing=(replay.END-replay.WARM)//replay.HR-len(tape))
            for s,tape in tapes.items()}
    supplement=evidence('Diagnostics.json',dict(seal=seal,paths=root,input=TAPE_PIN,
                                                  coverage=counts,details=extras))
    return root,supplement


if __name__=='__main__':
    replay.expect(len(sys.argv)==2,'provide released method SHA-256')
    print(*score(sys.argv[1]),sep='\n')
