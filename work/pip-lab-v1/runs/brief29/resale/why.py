"""Explain the ten unpriced first reviews, using only the existing time and input digest."""
from collections import Counter
import runpy,json,hashlib,sys
from decimal import Decimal as D
from pathlib import Path
here=Path(__file__).resolve().parent
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
assert sys.version_info[:2]==(3,12) and sys.argv[1:] in (['save'],['verify'])
raw=(here/'Coverage.json').read_bytes()
assert hashlib.sha256(raw).hexdigest()=='4ee472cdd49c7ded327b20888835e44c0bf6c9906f461b3e0fc47cd42c97fb03'
data=json.loads(raw)
assert hashlib.sha256((here/'bound.py').read_bytes()).hexdigest()==data['code']
b=runpy.run_path(str(here/'bound.py'))
assert b['LOOK'].resolve()==b['LOOK']
lines=[]
for f in b['LOOK'].glob('decisions*.jsonl'):
    assert f==f.resolve()
    for line in f.open('rb'):
        r=json.loads(line)
        if b['start']<=r['at']<b['last']:lines.append((r,line))
lines.sort(key=lambda t:t[0]['at'])
assert hashlib.sha256(b''.join(line for _,line in lines)).hexdigest()==data['retained_sha']
digest={}
for lo,hi in ((15,30),(45,55)):
    key=f'{lo}-{hi}'
    counts=Counter()
    flags=Counter()
    for r,_ in lines:
        if r['at']>=b['stop'] or not b['chosen'](r):continue
        a=b['decision'](r)
        if not b['account_ok'](a['lot']):continue
        t=D(str(a['at']))
        later=next((s for s,_ in lines if lo*60<=D(str(s['at']))-t<=hi*60 and b['pool'](s)==a['pool']),None)
        if later is None: counts['absent']+=1; continue
        u=b['decision'](later)
        if u['lot'] is None:
            counts['later_quote']+=1
            flags[u['grade']]+=1
        elif u['lot']['units']>a['lot']['units']:
            counts['larger']+=1
        else:
            raise ValueError('Unexpected valid lot. Withhold this explanation.')
    assert counts==data['counts']['within']['periods'][key]
    digest[key]=dict(flags)
out=dict(coverage=hashlib.sha256(raw).hexdigest(),code=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),detail=digest)
d=(json.dumps(out,sort_keys=True,indent=2)+'\n').encode()
p=here/'Unavailable.json'
if sys.argv[1]=='save':
    with p.open('xb')as dump:dump.write(d)
assert d==p.read_bytes()
print(digest)
