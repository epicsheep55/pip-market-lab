"""Pre-result counterexamples and positive checks. Synthetic records only, no retrieval."""
from pathlib import Path
from unittest.mock import patch
from fractions import Fraction as F
import sys, json, hashlib, math, io, datetime, contextlib, zipfile
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
FRESH=LAB/'fresh'
PIN='3afac86bd853dfacb8c57ea2af858c57e0dad1b74af53316563daa2380adfe3f'
digest=lambda b:hashlib.sha256(b).hexdigest()
doc=(FRESH/'Protocol.json').read_bytes()
assert digest(doc)==PIN
design=json.loads(doc)['design']
permitted={'Study.md','compare.py','compare_all.py','history.py','receive.py','test_fresh.py'}
assert set(design['files'])==permitted
for name,expected in design['files'].items():assert digest((FRESH/name).read_bytes())==expected
def enforce(event,args):
    if event in ('socket.connect','socket.getaddrinfo','subprocess.Popen'):raise AssertionError(event)
    if event=='open' and isinstance(args[0],str):
        p=Path(args[0]).absolute()
        if p.is_relative_to(LAB) and p.parent!=HERE:
            if p.parent==FRESH and p.name in permitted:return
            if p.parent==LAB/'engine' and p.name in ('tape.py','race.py','rules.py','sim.py'):return
            if p.parent.name=='__pycache__' and p.parent.parent in (FRESH,LAB/'engine'):return
            raise AssertionError('unapproved file read')
sys.addaudithook(enforce)
sys.path.insert(0,str(FRESH))
import history as h,compare as c
assert not any(k in sys.modules for k in ['receive','compare_all'])
assert design['holds']==list(h.HOLDS) and design['roster']==list(h.ROSTER)
assert design['cases']==[list(o) for o in h.CASES] and design['arms']==list(h.LABELS)
assert h.m.START==design['seed'] and h.PIN1==design['previous']
passed=[]
risks=[]
def verify(name,condition):
    if not condition:raise AssertionError(name)
    passed.append(name)
def expose(name,condition,detail):
    if not condition:raise AssertionError(name)
    risks.append(dict(finding=name,synthetic_evidence=detail))
verify('UTC schedule',h.SCHEDULE==list(range(744,17520,6)) and len(h.SCHEDULE)==2796)
verify('Last decision and hold boundary',h.iso(h.START+h.SCHEDULE[-1]*3600)=='2019-12-31 18:00' and h.END==h.START+h.N*3600)
base=h.START*1000
def record(index=0,cut=0,trades=1,qty=10,buy=4,buy_usd=4):
    stamp=base+index*3600000
    return f'{stamp},1,1,1,1,{qty},{stamp+3599999-cut},{qty},{trades},{buy},{buy_usd},0\n'
def parse(*lines):
    buf=io.BytesIO()
    name='BTCUSDT-1h-2018-01'
    with zipfile.ZipFile(buf,'w') as z:z.writestr(name+'.csv',''.join(lines))
    raw=buf.getvalue()
    return h.parsed('BTCUSDT','2018-01',raw,(digest(raw)+'  '+name+'.zip').encode())
bars,meta=parse(record(1),record(2,cut=10),record(3,trades=0),record(4,qty=0,buy=0,buy_usd=0),record(741))
verify('Absent first and last hours, partial and inactive separated',set(bars)=={1,741} and (meta['partial'],meta['inactive'],meta['missing'])==(1,2,739))
try:parse(record(1),record(1))
except ValueError:passed.append('Duplicate clock record blocked')
else:raise AssertionError('duplicate clock')
bars,_=parse(record(1,buy=0,buy_usd=8))
expose('Inconsistent taker totals accepted',bars[1][6]==8,'Unit price and 10 units traded, zero taker units, eight taker dollars. The reader accepts 80% buy share.')
# Replace all storage and data providers. The sealed assembler sees synthetic inputs only.
files=[{'month':ym,'symbol':sym} for ym in h.MONTHS for sym in h.ROSTER]
fake_manifest=h.canon(dict(pin=PIN,files=files))
series=h.canon({'data':[{'timestamp':h.FIRST-h.DAY,'value':'21'},{'timestamp':h.FIRST,'value':'84'},
                         {'timestamp':h.FIRST+h.DAY,'value':'9'},{'timestamp':h.FIRST+h.DAY,'value':'9'}]})
def fake_get(p,*args):
    if p.name=='Archives.json':return fake_manifest
    if p==h.SENT:return series
    raise AssertionError('unplanned data source')
def synthetic_rows(entry):
    j=h.ROSTER.index(entry['symbol'])
    if j>=4 or entry['month'] not in ('2018-01','2018-02'):return {}
    rng=range(576,744) if entry['month']=='2018-01' else range(744,925)
    out={}
    for k in rng:
        if j==0 and k==744:continue
        price=9.0 if j==1 and k==744 else 1.0
        out[k]=(price,price,price,price,1.,1.,.5)
    return out
prepared={}
def capture(p,raw):
    if p.name=='available.jsonl':prepared['decisions']={i:(mood,features) for i,mood,features in map(json.loads,raw.splitlines())}
    elif p.name=='Prepared.json':prepared['data']=json.loads(raw)
    elif p.name!='hours.bin':raise AssertionError('unplanned output')
    return digest(raw)
with patch.multiple(h,locked=lambda _:None,source=synthetic_rows,get=fake_get,write=capture),contextlib.redirect_stdout(io.StringIO()):
    h.assemble(PIN,digest(fake_manifest))
dec=prepared['decisions']
verify('Every UTC cut emitted exactly once',list(dec)==h.SCHEDULE)
verify('At i the missing candle and 9x jump at i are invisible',dec[744][1][0] is not None and dec[744][1][1][:5]==[0]*5)
verify('Synthetic future jump first visible in the prior high at i+6',dec[744][1][1][5]==0 and dec[750][1][1][5]==1/9-1)
verify('Hole invalidates exactly 28 six-hour signals',all(dec[i][1][0] is None for i in range(750,918,6)) and dec[918][1][0] is not None)
verify('Four histories required at signal and coverage stages',prepared['data']['full']==3 and not prepared['data']['coverage_pass'])
verify('Sentiment lag, duplicate and absent day',all(dec[i][0]==21 for i in range(744,768,6)) and dec[768][0]==84 and dec[792][0] is None and dec[816][0] is None)
def obs():return [.01,.02,.03,.04,.05,0,1.5,.56]+[0]*7
views=[obs() for j in range(5)]+[None]*2
views[0][2]=views[1][2]=0
verify('Three of five meets 60 percent and alphabetical tie',c.pick(13,views,None)==0)
views[2][2]=0
verify('Two of five fails',c.pick(13,views,None) is None)
views[2]=None
verify('Absent BTC blocks 13 and 14',all(c.pick(k,views,None) is None for k in (13,14)))
views=[obs() for _ in range(7)]
views[0][1]=108/100-1
views[0][7]=.9
expose('Exact 8 percent can fail rule 15',c.pick(15,views,None)==1,f'100 to 108 computes to {views[0][1]!r}. A lower-ranked asset wins.')
class Fake:
    start=h.START
    n=h.N
    syms=h.ROSTER
    def __init__(self,changes,normal=1.):self.changes=changes;self.normal=normal
    def col(self,j,i,k):return self.changes.get((j,i,k),self.changes.get((j,i),self.normal))
def run(changes,events=((744,0),),wait=1,case=h.CASES[0],normal=1.):
    return c.path(Fake(changes,normal),events,13,'2018-02','2018-03',wait,case,'synthetic')
btc=h.ROSTER.index('BTCUSDT')
for delay in (1,2):
    row=run({},[(744,0),(840,0),(846,0)],delay)
    verify(f'Entry {delay} and 96h slot expiry',[(t[2]-h.FIRST,t[3]-h.FIRST)for t in row['sales']]==[(delay*3600,(delay+96)*3600),((102+delay)*3600,(102+delay+96)*3600)])
    row=run({(0,744+delay):0},[(744,0),(750,1)],delay)
    verify(f'Entry {delay} missing is skipped and later re-evaluated',row['n']==1 and row['audit']['no_entry']==1 and row['sales'][0][0]==h.FIRST+6*3600)
    for missing in (1,37,95,96):
        row=run({(0,744+delay+missing):0},[(744,0),(846,1)],delay)
        verify(f'Held gap {missing}, lag {delay}',row['net'] is None and row['closed']==0 and row['n']==0 and row['gap']['unknown']==h.FIRST+(delay+missing)*3600)
    row=run({(0,750):.68},[(744,0),(750,1),(756,1)],delay)
    verify(f'Gap-through stop and same-hour exclusion {delay}',row['audit']['held']==1 and row['sales'][0][6]==h.m.cost(620000,.68,20,3100) and row['n']==2)
verify('Exit at boundary excluded even if a stop is possible',not run({(0,1321):.3},[(1320,0)])['n'])
verify('Reference endpoint missing stays unresolved',all(run({(btc,t):0})['btc'] is None for t in [745,1415]))
row=run({(btc,751):0},[(744,btc)])
expose('BTC reference checks endpoints only',row['btc']==-8678 and row['net'] is None,'Hourly open missing at 751 while both positions hold BTC. The rule is unpriced. BTC reference remains priced at -8678 microdollars.')
row=run({(0,746,2):2.89},normal=3.40)
expose('Exact stop touch missed by binary floating point',row['sales'][0][4]=='time',f'3.40 entry, low 2.89, cutoff computed {3.40*.85!r}. Flat later sale costs 8678 microdollars. Exact stop would cost {-h.m.cost(620000,.85,20,3100)}.')
row=run({(0,860):0},[(744,0),(846,0),(948,1)])
verify('Prior result preserved at later held gap',row['net'] is None and row['closed']==-8678 and row['n']==1 and row['without_asset'] is None)
costs={}
for label,bp,flat in h.CASES:
    amounts={}
    for amount in (420000,620000):
        retain=F(10000-bp,10000)**2
        change=int(amount*retain)-amount-2*flat
        verify(f'Exact flat fees {label} {amount}',change==h.m.cost(amount,1.,bp,flat))
        amounts[amount]={'flat_change_microdollars':change,'break_even_percent':round(float((F(amount+2*flat,amount)/retain-1)*100),8)}
    costs[label]=amounts
    minimum=10*(420000+2*flat)
    verify(f'Minimum selection {label}',h.m.position(minimum-1,flat)==0 and h.m.position(minimum,flat)==420000 and h.m.position(8000000,flat)==620000)
    verify(f'One-cent staircase {label}',all(h.m.position(10*(n+2*flat),flat)==n for n in range(420000,620001,10000)))
states=[]
for k in range(1,16):
    states.append(dict(arm=k,all=[dict(arm=k,delay=d,cost=z[0],net=k,n=100,without_sale=1,without_asset=1,without_month=1,gap=None,btc=0)for d in (1,2)for z in h.CASES],years=[dict(net=1),dict(net=1)],monthly=[]))
gated=lambda quality=True:c.evaluate(states,quality)[12]['research_only']
verify('Primary gate positive control and failed coverage',gated() and not gated(False))
for i,attr,value in [(0,'net',10),(4,'net',10),(0,'n',99),(1,'net',None),(5,'net',0),(0,'without_sale',0),(0,'without_month',0),(0,'without_asset',0),(4,'btc',None),(0,'btc',13)]:
    with patch.dict(states[12]['all'][i],{attr:value}):verify(f'Gate rejects {i} {attr} {value}',not gated())
with patch.dict(states[12]['years'][1],net=0):verify('One zero segment blocked',not gated())
with patch.dict(states[12]['all'][2],net=None):verify('Lower cost is diagnostic only',gated())
with patch.dict(states[12]['all'][3],net=None):verify('Zero cost is diagnostic only',gated())
report=dict(scope='Pre-result source review and synthetic fixtures only. No historical inputs or scores, no connection or app.',
            protocol=PIN,source_files_verified=sorted(permitted),passed=len(passed),checks=passed,counterexamples=risks,
            exposure={'cutoffs':2796,'minimum_eligible_cutoffs':math.ceil(2796*7/10),'minimum_eligible_months':18,
                      'maximum_full_holds_no_early_exits':len(range(744,h.N-97,102)),
                      'maximum_nonoverlapping_lookback_and_hold_no_early_exits':len(range(744,h.N-97,270))},
            synthetic_costs=costs,review_script=digest(Path(__file__).read_bytes()))
if __name__=='__main__':
    data=(json.dumps(report,indent=2)+'\n').encode()
    target=HERE/'receipt.json'
    if target.exists():assert target.read_bytes()==data
    else:
        with target.open('xb') as out:out.write(data)
    print(digest(data),len(passed),'checks and',len(risks),'counterexamples')
    print(report['exposure'],risks)
