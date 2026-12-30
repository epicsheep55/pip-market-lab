"""PIP-104. Conditional recorded holder checks. Only group counts may be emitted."""
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal
from hashlib import sha256
import sys,time,importlib.util,json,re
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
FILES={
'visits/window-4.json':'19f796f03a1e815af68d4e49a63522757d7da875be34f8f4f2603678281314f9',
'visits/causes-4.json':'9ed18748d8aa75c6c00caf3244fd808940c319203b1f0d40b45a0e451e2de0c3',
'visits/review.py':'537036f5ae567d443d16b5be98d037c5eeacdf67d9f7cfe86ab04aa96de4557d',
'visits/causes.py':'91c792686c5766600ae4adf8e42f99a556e49b91430608881f540c498f22c710',
'entry_clock/boundary3/scratch/agents/common.py':'5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1',
'entry_clock/boundary3/scratch/agents/strength.py':'47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036',
'teams/holder_reason_review/compare.py':'a142970588fd2f763d1a13c49cc3b822bd058b037a46383275e28f45bfe97a7c'}
def require(c):
    if not c:raise ValueError('unmatched evidence')
def read(p):
    require(p.resolve()==p and p.is_relative_to(LAB) and p.is_file()and p.stat().st_size<=1000000)
    return p.read_bytes()
def digest(b):return sha256(b).hexdigest()
def file(n):
    b=read(LAB/n);require(digest(b)==FILES[n]);return b
for n in FILES:file(n)
sys.path.insert(0,str(LAB/'visits'))
import causes as cs
sys.path.pop(0)
r=cs.r
def second():
    spec=importlib.util.spec_from_file_location('second104',LAB/'teams/holder_reason_review/compare.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.category
alternative=second()
A,B=r.INTERVALS[4]
M='DEV_WATCHER'
MESSAGES={
 'issuer':(95,'Issuer warning on this token. Entry blocked.'),
 'context':(0,'Holder history unavailable or expired. Entry blocked.'),
 'wait':(0,r.WAIT[M]),
 'authority':(95,'Earlier contract or authority check failed'),
 'incomplete':(0,'A holder or authority reading is incomplete')}
TYPES='unverified issuer context wait authority incomplete stable top largest both mismatch unknown'.split()
def classify(q):
    reason=q['reason'];sign=q['vote'];c=q['confidence']
    if sign=='NO':
        for k,p in MESSAGES.items():
            if (c,reason)==p:return k
    if c==85 and re.fullmatch(r'[0-9]+ checks\. Top ten [+-][0-9]+\.[0-9]{2} points, largest [+-][0-9]+\.[0-9]{2}\. Maximum increases 0\.50 and 0\.25 points\.',reason):return 'change'
    return 'unknown'
def decorate(parse,raw):
    row=parse(raw)
    v=next(q for q in raw['votes']if q['agent']==M)
    row['family']=classify(v)
    row['reason_digest']=digest(v['reason'].encode())
    return row
def num(v,lo=0,hi=1e20):return type(v)in(int,float)and lo<=v<=hi
def calculate(points):
    last=points[-1]['audit_at']
    by={}
    for pt in points:
        t=pt['audit_at']
        if not num(t) or not num(last) or not (0<=pt['at']-t<=120 and 0<=last-t<=3600):continue
        vals=tuple(pt[k]for k in ('top','largest','mint_disabled','freeze_disabled','safe'))
        if t in by and (by[t]!=vals or any(type(x)is not type(y)for x,y in zip(vals,by[t]))):return 'wait',None
        by[t]=vals
    if last not in by or len(by)<3 or last-min(by)<600:return 'wait',None
    for top,largest,*flags in by.values():
        if any(x is False for x in flags):return 'authority',None
        if not all(x is True for x in flags) or not num(top,1e-12,100)or not num(largest,1e-12,top):return 'incomplete',None
    low=min(by)
    a,b=[Decimal(str(by[last][i]))-Decimal(str(by[low][i]))for i in range(2)]
    x=a>Decimal('.50')
    y=b>Decimal('.25')
    msg=(f'{len(by)} checks. Top ten {a:+.2f} points, largest {b:+.2f}. '
         'Maximum increases 0.50 and 0.25 points.')
    return ('both'if x and y else 'top'if x else 'largest'if y else 'stable'),digest(msg.encode())
def evaluate(v,previous):
    if not r.observe(v,previous)['history_consistent']:return 'unverified'
    kind=v['family']
    if kind in ('context','issuer','unknown'):return kind
    at=v['cur']['at']
    points=[p for p in previous if r.fresh(p['at'],at,3600)]+[v['cur']]
    k,proof=calculate(points)
    require(k==alternative(points))
    if (M in v['yes'])!=(k=='stable'):return 'mismatch'
    if proof is None:return k if kind==k else 'mismatch'
    return k if kind=='change' and proof==v['reason_digest'] else 'mismatch'
def aggregate(rows,a,b):
    dup=Counter((w['cycle'],w['pool'][0])for w in rows)
    prev=defaultdict(list)
    out={k:dict.fromkeys(TYPES,0)for k in ('all','seven','mandatory_except_holder','ten')}
    for x in sorted(rows,key=lambda p:(p['at'],p['cycle'])):
        if dup[x['cycle'],x['pool'][0]]!=1:continue
        before=prev[x['pool']]
        if x['market']and a<=x['at']<b:
            z=evaluate(x,before)
            h=x['yes']
            for name,valid in (('all',True),('seven',len(h)>=7),('mandatory_except_holder',r.MINIMUM-{M}<=h),('ten',len(h)>=10)):
                if valid:out[name][z]+=1
        before.append(x['observed'])
    return out
def emit(name,z):
    p=HERE/name;require(p.resolve()==p and p.parent==HERE)
    b=(json.dumps(z,indent=2,sort_keys=True)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    require(read(p)==b);return digest(b)
def design():
    for n in FILES:file(n)
    return dict(inputs=FILES,sources={f:digest(read(HERE/f))for f in ('Plan.md','check.py','tests.py')})
def main(arg):
    require(sys.version_info[:2]==(3,12)and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    if arg=='seal':
        require(not (HERE/'Design.json').exists())
        print('method',emit('Design.json',dict(at=int(time.time()),method=design())));return
    lock=read(HERE/'Design.json')
    require(digest(lock)==arg and json.loads(lock)['method']==design())
    base=json.loads(file('visits/window-4.json'))['summary']
    more=json.loads(file('visits/causes-4.json'))['subsets']
    require((A,B)==(base['start'],base['end']))
    old=r.parse
    r.parse=lambda raw:decorate(old,raw)
    rows,issues=r.source(A,B)
    require(r.enc(r.aggregate(rows,issues,A,B))==r.enc(base))
    require(r.enc(cs.assess(rows,A,B))==r.enc(more))
    totals=aggregate(rows,A,B)
    for k,c in totals.items():
        require(all(type(v)is int and 0<=v<=base['all']['rows']for v in c.values()))
        if k=='ten':require(sum(c.values())==sum(base['all']['histogram'][10:]))
        else:
            require(sum(c.values())==base[k]['rows'])
            if not any(c[f]for f in ('unverified','mismatch','unknown')):
                require(c['wait']==base[k]['waiting'][M]and c['stable']==base[k]['rows']-base[k]['negative'][M])
    require(json.loads(lock)['method']==design())
    print('checked',emit('Counts.json',dict(design=arg,counts=totals)))
    for k,c in totals.items():print(k,sum(c.values()),{i:n for i,n in c.items() if n})
if __name__=='__main__':
    try:main(sys.argv[1])
    except Exception:raise SystemExit('Measurement withheld. Source or method mismatch.')
