"""Offline regression cases for the second sealed reader and comparators."""
from pathlib import Path
from decimal import Decimal
import sys,hashlib,json,io,zipfile
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
F=ROOT/'fresh2'
PIN='e9ddcbc69cd0a8af02986b067e57aa9521b57e959bd7cfb06538ed44522073ff'
sha=lambda b:hashlib.sha256(b).hexdigest()
lock=(F/'Protocol.json').read_bytes()
assert sha(lock)==PIN
plan=json.loads(lock)['design']
assert set(plan['files'])=={'Read-note.md','Study.md','compare.py','compare_all.py','history.py','test_fresh.py','receive.py'}
assert all(sha((F/name).read_bytes())==sig for name,sig in plan['files'].items())
def allowed(event,args):
    if event in ('socket.connect','socket.getaddrinfo','subprocess.Popen'):raise AssertionError(event)
    if event=='open' and isinstance(args[0],str):
        p=Path(args[0]).absolute()
        if p.is_relative_to(ROOT) and p.parent!=HERE:
            if p.parent==F and p.name in ('compare.py','history.py'):return
            if p.parent==ROOT/'engine' and p.name in ('rules.py','sim.py','race.py','tape.py'):return
            if p.parent.name=='__pycache__' and p.parent.parent in (F,ROOT/'engine',HERE):return
            raise AssertionError('unexpected project read')
sys.addaudithook(allowed)
sys.path.insert(0,str(F))
import compare as c
completed=[]
def check(name,value):
    if not value:raise AssertionError(name)
    completed.append(name)
class Tape:
    syms=c.ROSTER
    start=c.START
    n=c.N
    def __init__(self,changes,normal):self.x=changes;self.base=normal
    def col(self,j,i,k):return self.x.get((j,i,k),self.x.get((j,i),self.base))
def run(changes,normal=1.,delay=1):
    return c.path(Tape(changes,normal),[(744,2)],13,'2018-02','2018-03',delay,c.CASES[0],'synthetic')
for delay in (1,2):
    r=run({(2,751):0},delay=delay)
    check(f'Interior BTC gap unresolved at delay {delay}',r['net'] is None and r['btc'] is None and r['btc_endpoints']==-8678)
    r=run({(2,744):0},delay=delay)
    check(f'Before entry gap ignored at delay {delay}',r['net']==r['btc']==r['btc_endpoints']==-8678)
    for k in (744+delay,1415):
        r=run({(2,k):0},delay=delay)
        check(f'Endpoint BTC gap unknown at delay {delay}, hour {k}',r['btc'] is None and r['btc_endpoints'] is None)
    for low,label in ((2.89000001,'time'),(2.89,'stop'),(2.88999999,'stop')):
        r=run({(2,747,2):low},3.40,delay)
        check(f'Stop low {low}, delay {delay}',r['sales'][0][4]==label and r['net']==(-8678 if label=='time' else -101306))
    r=run({(2,747):2.38},3.40,delay)
    check(f'Worse open retained at delay {delay}',r['sales'][0][4]=='stop' and r['net']<-101306)
def bars(end=108,volume=150,buy=90):
    return [(100.,100.,100.,100.,100.,1.,60.)]*162+[(end,end,end,end,volume,1.,buy)]*6
for end,want in [(100,False),(100.000001,True),(107.999999,True),(108,True),(108.000001,False)]:
    check(f'Rule 15 six-hour close {end}',c.limits15(bars(end))==want)
for vol,buy,want in [(150,82.5,False),(150,82.50000001,True),(149.99999,100,False),(150.00001,100,True)]:
    check(f'Rule 15 demand {vol} {buy}',c.limits15(bars(108,vol,buy))==want)
fixtures=[bars(108,150,135)]+[bars(106)]*6
flags=list(map(c.limits15,fixtures))
feature=list(map(c.rules.row,fixtures))
check('Production chooser accepts 100 to 108',feature[0][1]>.08 and c.pick(15,feature,None,flags)==0)
check('Flagged demand reaches all UTC decisions',set(j for i,j in c.choose(b''.join(c.canon([i,None,feature,flags]) for i in c.SCHEDULE),15))=={0})
H=3600000
def record(i,offset=0,length=H,taker=5,buy=5,price='1',ym='2018-01'):
    t=c.ts(ym)*1000+i*H+offset
    return f'{t},{price},{price},{price},{price},10,{t+length-1},10,10,{taker},{buy},0\n'
def parse(*lines,ym='2018-01'):
    name='BTCUSDT-1h-'+ym
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:z.writestr(name+'.csv',''.join(lines))
    b=buf.getvalue()
    return c.parsed('BTCUSDT',ym,b,(sha(b)+'  '+name+'.zip').encode())
for take,buy,want in [(0,8,False),(8,0,False),(0,0,True),(5,5.005,True),(5,4.995,True),(5,4.994,False),(5,5.006,False)]:
    rows,meta=parse(record(1,taker=take,buy=buy))
    check(f'Taker amounts {take} {buy}',bool(rows)==want and meta['inconsistent']==int(not want))
rows,meta=parse(record(1,price='1.00000000000000000001'))
check('Unrepresentable price removed',not rows and meta['inconsistent']==1)
rows,meta=parse(record(0),record(1,offset=28*60000,length=32*60000+1000),record(2),record(3),record(4,length=1),record(5,offset=1,length=1))
check('1000ms overlap removes both neighbors only',set(rows)=={0,3} and meta['overlap']==2)
check('Off-hour and partial counted separately',meta['partial']==meta['unaligned']==1)
check('Missing slots reconcile directly',meta['kept']+meta['missing']==744 and meta['missing']==742)
rows,meta=parse(record(0,offset=1,length=5000),record(0,offset=3,length=1),record(0,offset=4000,length=1),record(1))
check('Nested overlapping intervals all removed',meta['overlap']==3 and set(rows)=={1})
for bad in ((record(0),record(0)),(record(1),record(0)),(record(-1),),(record(0,length=H+1),)):
    try:parse(*bad)
    except ValueError:completed.append('Out of bounds, unordered or duplicate rejected')
    else:raise AssertionError('invalid time')
jan,janmeta=parse(record(743,offset=1000))
feb,febmeta=parse(record(0,ym='2018-02'),ym='2018-02')
assert janmeta['unaligned']==1 and not jan and 744 in feb
report=dict(protocol=PIN,source_hashes_verified=len(plan['files']),scope='Offline synthetic data only. No historical observation, score or archive inspected.',
            passed=len(completed),checks=completed,previous_counterexamples_resolved=4,
            caveat='Separate files do not share overlap state. An off-grid final Jan bar can extend 1000ms into February while the first February hour remains accepted. Check adjacent archive boundaries before relying on this rule.',
            script_sha256=sha(Path(__file__).read_bytes()))
if __name__=='__main__':
    out=(json.dumps(report,indent=2)+'\n').encode()
    p=HERE/'corrections.json'
    if p.exists():assert p.read_bytes()==out
    else:
        with p.open('xb') as target:target.write(out)
    print(len(completed),'passed',sha(out))
