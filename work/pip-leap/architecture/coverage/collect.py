"""One local read of a closed public block. No providers, secret inputs or wallet calls."""
from pathlib import Path
import sys,json,hashlib,time
from metrics import *
BASE=Path(__file__).resolve().parent
HERE=BASE.parent
LOCK=BASE/'Test.json'
RULES=('Plan.md','metrics.py','collect.py','tests.py','verify.py')
POST='df214fd881ed634e6ee317eb3ed9580133f3efc532fd52d73bd04b89943de0ef'
VISIT='621758d25955bb3f635bc3d3f069bf14b3634b44a56c0399f2f7f85565c3cc91'
NORMAL='b7c33142735078f8f1ac0b483abbfda1398b13488c6fa54d77cc89b0742cfb5e'
EARLY=1798366440
START=1798398000
def sha(b):return hashlib.sha256(b).hexdigest()
def dump(x):return json.dumps(x,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
def read(p):
    need(p.resolve()==p and p.is_file()and p.stat().st_size<=4000000)
    return p.read_bytes()
def once(p,data):
    need(p.parent==BASE and p.resolve()==p and not p.is_symlink()and not p.exists())
    d=dump(data)
    with p.open('xb')as f:f.write(d)
    need(read(p)==d)
    return sha(d)
def library():
    p=HERE/'normal';q=HERE/'wait_prices'
    need(sha(read(p/'compare_installed.py'))==NORMAL and sha(read(p/'checks/Snapshot.json'))==POST)
    need(sha(read(q/'Rules.json'))==VISIT)
    terms=json.loads(read(q/'Rules.json'))['terms']
    need(all(sha(read(q/k))==v for k,v in terms['files'].items()))
    sys.path.insert(0,str(p))
    import compare_installed as seen
    visit=seen.w;visit.verified(VISIT)
    ctx=visit.connect()
    need(Path(visit.__file__).resolve()==q/'read_block.py')
    return seen,visit,ctx

def span(j):
    need(type(j)is int and j in (0,1,2,3))
    t=EARLY if j==0 else START+(j-1)*21600
    return t,t+21600
def plan():
    return dict(files={k:sha(read(BASE/k))for k in RULES},source=POST,method=NORMAL,visit=VISIT,times=[list(span(j))for j in range(4)])
def measure(j):
    seen,visit,ctx=library()
    start,end=span(j)
    need(time.time()>=end+60)
    visit.gate_watch()
    if j>0:seen.deployed()
    rows,issues,why=ctx[0].main.sample(start,end)
    counts=tally(prepare(rows,why,ctx,visit))
    stats=seen.one(rows,why,ctx)
    need(stats['n']==counts['n']==len(rows) and stats.get('both_risks',0)==counts['risk'].get('cleared',0),'cohort')
    stamps=[start]+[r.at for r in rows]+[end]
    gap=max(b-a for a,b in zip(stamps,stamps[1:]))
    full=bool(rows and rows[0].at-start<=120 and end-rows[-1].at<=120 and gap<=180 and issues=={'candidate_records':len(rows)})
    visit.gate_watch()
    if j>0:seen.deployed()
    return dict(block=j,start=start,end=end,complete=full,max_gap=round(gap,3),issues=issues,ledger=counts,
        observed=dict(n=stats['n'],tokens=stats['tokens'],cycles=stats['cycles'],missing=stats.get('missing',0),
        oversized=stats.get('oversized',0),fields=stats.get('fields',0),both=stats.get('both_risks',0),priced=stats.get('price_pair',0)))

def seal():
    need(time.time()<START and not LOCK.exists() and all(not (BASE/f'Block-{k}.json').exists()for k in range(1,4)))
    library()
    print('fixed',once(LOCK,dict(at=time.time(),terms=plan())))
def record(j,pin):
    need(j in (1,2,3)and sha(read(LOCK))==pin and json.loads(read(LOCK))['terms']==plan() and json.loads(read(LOCK))['at']<START)
    f=BASE/f'Block-{j}.json'
    need(not f.exists())
    x=measure(j)
    from verify import audit
    audit(x)
    if j==1 and (HERE/'normal/checks/after-6.json').is_file():
        data=json.loads(read(HERE/'normal/checks/after-6.json'))
        need(data['pin']==POST and data['start']==x['start'] and data['end']==x['end'])
        app=data['whole']
        need(all(num==app.get(dict(priced='price_pair',both='both_risks').get(k,k),0)for k,num in x['observed'].items()),'reader comparison')
    print('release',j,once(f,dict(pin=pin,at=time.time(),data=x)),x['complete'])
    print(x['observed'],x['ledger']['stages'],x['ledger']['aligned'])
if __name__=='__main__':
    if sys.argv[1:]==['seal']:seal()
    elif sys.argv[1:]==['earlier']:
        x=measure(0)
        print(x['observed'],x['ledger']['stages'],x['ledger']['aligned'])
        print(x['ledger']['price_sizes'])
    elif len(sys.argv)==4 and sys.argv[1]=='closed':record(int(sys.argv[2]),sys.argv[3])
    else:raise SystemExit(2)
