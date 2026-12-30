"""PIP-107. Two public journals, no session files or exports of per-event information."""
from pathlib import Path
import sys,json,hashlib,math,time,itertools,collections
from importlib.util import spec_from_file_location,module_from_spec
from fractions import Fraction
ROOT=Path(__file__).resolve().parent
LAB=ROOT.parent
PARENT='ab0b3dc19e5f0d4d8c79e4594c0b0a89d511cd342238e2df1365c7cf9c29eaf8'
FIXED={'approval_path/run.py':'5892c66b0400ffa1cc86e30b67c1ba46c2dcfec40abb7adcd2e5bd21c56d3c27',
       'approval_path/path.py':'758f823d7e28f3b6853fa62f121c4996564cd36bf7cda23e930b13343aaae56b',
       'teams/notice_join/compare.py':'dbd521cfd9900766a0e65e48f324602ae123eb88cdf22914b3f7fa650bae658d',
       'entry_clock/Trial-3.json':'0fb7893892e0d3537234b1f094945bd8233d3eeb32f0d369352fa7c7b8c56fae'}
def check(x):
    if not x:raise ValueError('comparison withheld')
def sha(b):return hashlib.sha256(b).hexdigest()
def read(p):
    check(p==p.resolve()and p.is_relative_to(LAB)and p.is_file()and p.stat().st_size<2000000)
    return p.read_bytes()
def pinned(n):
    b=read(LAB/n);check(sha(b)==FIXED[n]);return b
def module(n,key):
    pinned(n)
    s=spec_from_file_location(key,LAB/n);m=module_from_spec(s);s.loader.exec_module(m)
    return m
for f in FIXED:pinned(f)
parent=module('approval_path/run.py','parent82')
other=module('teams/notice_join/compare.py','contrast107')
day=parent.day
enc=day.reader.enc
def method():
    for f in FIXED:pinned(f)
    manifest=json.loads(pinned('entry_clock/Trial-3.json'))
    source={}
    for n in ['dashboard/execution_notes.py','live/session.py','live/admission.py','core/storage.py']:
        source[n]=sha(read(LAB/'entry_clock/boundary3/scratch'/n));check(source[n]==manifest[n])
    parent.verify(PARENT)
    return dict(inputs=FIXED,parent=PARENT,public_source=source,trial={n:sha(read(ROOT/n))for n in ('Plan.md','check.py','tests.py')})
def save(name,out):
    p=ROOT/name;check(p.parent==ROOT and p.resolve()==p)
    b=(json.dumps(out,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(read(p)==b)
    return sha(b)
SOL='Buy skipped. The trial swap would move unexpected SOL.'
OLD='Entry quote was older than the price used for the vote.'
CATS=('old','sol','unresolved','ambiguous','absent')
GROUPS=('first','repeat','all')
def zeros():return {g:dict.fromkeys(CATS,0)for g in GROUPS}
def key(row):
    return (row['cycle'],sha(enc([row[n]for n in ('roster','evidence_hash','market_hash','votes')])))
def num(t):return type(t)is int or type(t)is float and math.isfinite(t)
def index(rows):
    z=collections.defaultdict(list)
    for r in rows:
        if type(r)is not dict:continue
        i=r.get('blocked_cycle');d=r.get('blocked_ballot')
        if type(i)is int and i>0 and type(d)is str and len(d)==64:z[i,d].append(r)
    return z
def classify(v,by):
    matches=by.get(key(v),[])
    if len(matches)>1:return 'ambiguous'
    if not matches:return 'absent'
    r=matches[0];a=v.get('at');b=r.get('at')
    if r.get('pending')is False and r.get('armed')is False and num(a) and num(b) and Fraction(a)<=Fraction(b)<=Fraction(a)+60:
        m=r.get('message')
        if type(m)is str and m in (SOL,OLD):return 'sol' if m==SOL else 'old'
    return 'unresolved'
def notices(r):
    p=r.STATE/'execution.jsonl'
    check(p==p.resolve() and p.is_file())
    stat=lambda:(p.stat().st_ino,p.stat().st_size,p.stat().st_mtime_ns)
    f=stat();check(0<f[1]<=9*1024*1024)
    b=p.read_bytes();check(f==stat()and len(b)==f[1]and b.endswith(b'\n'))
    out=[]
    for line in b.splitlines():
        check(0<len(line)<=4096)
        row=r.decode(line)
        check(type(row)is dict)
        if 'blocked_ballot'in row:
            out.append({k:row[k]for k in ('at','blocked_ballot','blocked_cycle','pending','armed','message') if k in row})
    return out
def reviews(i,proof):
    a,b=parent.WINDOWS[i];end=b+3600
    check(time.time()>=end+30)
    doc=day.confirmed(parent.HERE/('Block-%d.json'%i),proof)
    check(doc==dict(index=i,start=a,end=b,through=end,pin=PARENT,result=doc['result']))
    parent.validate(doc['result'])
    r=day.gate.visits()
    base=parent.base;prices=parent.prices;assets=base.constants();parse=r.parse
    def decorate(v):
        q=prices.decorate(v,lambda data:base.lot.item(parse,data),assets)
        if q['approved']:
            q['proof']={f:v[f]for f in ('cycle','roster','evidence_hash','market_hash','votes','at')}
        return q
    r.parse=decorate
    raw,exclusions=r.source(a,end)
    visits,audit=base.lot.prepare(r,raw,exclusions,a,end)
    check(enc(parent.method.summary(prices,visits,a,b,audit))==enc(doc['result']))
    items=[]
    for rows in visits.values():
        seen=False
        for q in rows:
            if not(a<=q['at']<b and q['approved']):continue
            check(q['clean'] and q['market'] and q['proof']['roster']==r.VERSION and len(q['yes'])>=10 and r.MINIMUM<=q['yes'] and set(r.VETOES)<=q['yes'])
            items.append(('repeat'if seen else 'first',q['proof']))
            seen=True
    check(len(items)==doc['result']['approvals'] and sum(g=='first'for g,v in items)==doc['result']['pools'])
    return classify_all(items,notices(r))
def classify_all(items,rows):
    out=zeros()
    check(len({key(v)for g,v in items})==len(items))
    by=index(rows)
    for g,v in items:
        check(g in GROUPS[:2])
        result=classify(v,by)
        check(result==other.classify(v,rows))
        out[g][result]+=1
        out['all'][result]+=1
    validate(out);return out
def validate(out):
    check(set(out)==set(GROUPS))
    for g in GROUPS:check(set(out[g])==set(CATS)and all(type(c)is int and 0<=c for c in out[g].values()))
    for name in CATS:check(out['all'][name]==out['first'][name]+out['repeat'][name])
def record(i,pin,proof):
    check(0<=i<=6)
    a,b=parent.WINDOWS[i]
    data=reviews(i,proof)
    check(method()==json.loads(read(ROOT/'Design.json'))['inputs'])
    h=save('Period-%d.json'%i,dict(i=i,from_utc=a,until_utc=b,method=pin,public=proof,counts=data))
    print('period',i,h,data['all'])
def total(pin,pairs):
    check(len(pairs)==7)
    history=zeros();new=zeros()
    for i,pair in enumerate(pairs):
        part,proof=pair.split('/')
        a,b=parent.WINDOWS[i]
        buf=read(ROOT/('Period-%d.json'%i));check(sha(buf)==part)
        v=json.loads(buf);g=v['counts'];validate(g)
        check(v==dict(i=i,from_utc=a,until_utc=b,method=pin,public=proof,counts=g))
        base=day.confirmed(parent.HERE/('Block-%d.json'%i),proof)
        check(sum(g['all'].values())==base['result']['approvals']and sum(g['first'].values())==base['result']['pools'])
        target=history if i<2 else new
        for group,cat in itertools.product(GROUPS,CATS):target[group][cat]+=g[group][cat]
    validate(history);validate(new)
    h=save('Summary.json',dict(method=pin,hashes=pairs,earlier=history,new=new))
    print('totals',h,history['all'],new['all'])
def main(args):
    check(sys.version_info[:2]==(3,12)and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    if args==['seal']:
        check(not(ROOT/'Design.json').exists())
        t=int(time.time());check(t<parent.WINDOWS[2][0])
        print('frozen',save('Design.json',dict(at=t,inputs=method())));return
    task,pin,*params=args;design=read(ROOT/'Design.json')
    check(sha(design)==pin and json.loads(design)['inputs']==method()and json.loads(design)['at']<parent.WINDOWS[2][0])
    if task=='take'and len(params)==2:record(int(params[0]),pin,params[1])
    elif task=='report':total(pin,params)
    else:check(False)
if __name__=='__main__':
    try:main(sys.argv[1:])
    except Exception:raise SystemExit('No attribution. Missing or inconsistent input or release.')
