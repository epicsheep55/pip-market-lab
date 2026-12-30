"""PIP-96 offline loader. Requires separate controller-approved design and price digests."""
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
sys.path.insert(0,str(HERE))
from engine import Bar,check,WARM,BEGIN,END,H,NAMES,calculate


DESIGN=HERE/'Seal.json'
OUTPUT=HERE/'Results.json'
HISTORY=LAB/'solana_history'/'three.csv'
REFERENCE='71ecfae5211dd9a15fc39d21349eeb7c5d649aa0a43283d62540be0c053b98c2'
FILES=('Plan.md','Schema.md','engine.py','run.py','synthetic.py','Initial.py','Before.md',
       'critic/Initial.py','critic/synthetic.py','critic/Synthetic.json',
       'critic/boundary.py','critic/Boundary.json','critic/Critique.md')


def digest(raw):
    return sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')


def record(path,raw):
    try:
        with path.open('xb') as out:
            out.write(raw)
    except FileExistsError:
        check(path.read_bytes()==raw,'existing evidence differs')
    check(path.read_bytes()==raw,'evidence verification')
    return digest(raw)


def environment():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode and not sys.flags.optimize,'requires Python 3.12 -I -B -S')


def sources():
    check(digest((LAB/'direct_hour'/'Plan.md').read_bytes())==REFERENCE,'opening basis')
    return {name:digest((HERE/name).read_bytes()) for name in FILES}


def verify(seal):
    encoded=DESIGN.read_bytes()
    check(digest(encoded)==seal,'design digest')
    obj=json.loads(encoded)
    check(obj['files']==sources() and obj['reference']==REFERENCE,'frozen sources')


def price(s):
    check(re.fullmatch(r'[0-9]+(?:\.[0-9]{1,8})?',s) is not None,'price format')
    whole,_,part=s.partition('.')
    raw=int(whole)*10**8+int(part.ljust(8,'0'))
    check(raw>0,'positive price')
    return raw


def parse(raw):
    check(raw.endswith(b'\n') and b'\r' not in raw,'LF input')
    stream=io.StringIO(raw.decode('ascii'))
    check(stream.readline()=='symbol,utc,open,high,low,close\n','header')
    tapes={symbol:{} for symbol in NAMES}
    prev=None
    for line in stream:
        fields=line[:-1].split(',')
        check(len(fields)==6,'column count')
        symbol,stamp=fields[:2]
        check(symbol in tapes and re.fullmatch('[1-9][0-9]{9}',stamp) is not None,'market index')
        t=int(stamp)
        check(WARM<=t<END and t%H==0 and (prev is None or prev<(symbol,t)),'calendar ordering')
        bar=Bar(*map(price,fields[2:]))
        check(bar.low<=min(bar.open,bar.close)<=max(bar.open,bar.close)<=bar.high,'valid OHLC')
        tapes[symbol][t]=bar
        prev=symbol,t
    return tapes


def score(seal,source):
    environment()
    for pin in (seal,source):
        check(re.fullmatch('[0-9a-f]{64}',pin) is not None,'digest format')
    verify(seal)
    raw=HISTORY.read_bytes()
    check(digest(raw)==source,'price source')
    tapes=parse(raw)
    report=calculate(tapes)
    report.update(input=source,seal=seal,
                  inventory={s:dict(rows=len(t),warmup=sum(x<BEGIN for x in t),
                                    absent=(END-WARM)//H-len(t)) for s,t in tapes.items()})
    verify(seal)
    check(digest(HISTORY.read_bytes())==source,'input changed')
    return record(OUTPUT,encode(report))


if __name__=='__main__':
    check(len(sys.argv)==3,'supply seal and released CSV digests')
    print(score(*sys.argv[1:]))
