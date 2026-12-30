"""Independent principal pairs on previously checked Raydium bank snapshots."""
import json,hashlib,zipfile,tempfile,sys,io,contextlib
from pathlib import Path
from fractions import Fraction as F
from statistics import median
from collections import Counter
HERE=Path(__file__).resolve().parent
BANKS=(('Depth','Depth-kit.zip','a5ecfbedc17a1cde1c3e5015f2dbb85e35c68660e3864f9eca2f8b754053dd41',9),
       ('Ranges','Range-kit.zip','39d065665db1ecf0c61f6966bf67436e0df89d983c547ee1573710f32fe7380c',2))
TICKETS=((420000,500000),(620000,750000))
CHARGES=(50000,5000,0)
CAP=820000
UNITS=10**6
ASSETS=('JUP','RAY','PYTH')
PATHS=('direct','bridge')
def guard(ok,note='invalid observation'):
    if not ok:raise ValueError(note)
def sha(d):return hashlib.sha256(d).hexdigest()
def raw(p):
    guard(p.is_file()and p.resolve()==p and p.stat().st_size<=12_000_000)
    return p.read_bytes()
def encode(x):return json.dumps(x,allow_nan=False,separators=(',',':'),sort_keys=True).encode()
def read(x):return json.loads(x)
def validate(blobs):
    guard(set(blobs)=={name for k,name,pin,n in BANKS})
    for k,name,pin,n in BANKS:guard(sha(blobs[name])==pin,'wrong archived study')
def saved(blobs):
    validate(blobs)
    for k,name,pin,n in BANKS:
        with zipfile.ZipFile(io.BytesIO(blobs[name]))as z:
            guard(z.testzip()is None and len(z.namelist())==len(set(z.namelist())))
            base='architecture/depth/normalized/'if k=='Depth'else 'view-'
            for idx in range(1,n+1):
                def get(phase):
                    slot=str(idx)+phase
                    x=read(z.read(base+slot+'.json'))
                    guard(x['slot']==slot)
                    guard(k!='Depth' or 'books'not in x)
                    guard(k!='Ranges'or type(x.get('books'))is dict)
                    return x
                yield k,idx,get('a'),get('b')
@contextlib.contextmanager
def library(blobs):
    validate(blobs)
    modules=('interior','multi','reprice','compare')
    guard(not any(n in sys.modules for n in modules),'run in an isolated Python interpreter')
    with tempfile.TemporaryDirectory()as folder:
        tmp=Path(folder).resolve()
        with zipfile.ZipFile(io.BytesIO(blobs[BANKS[1][1]]))as z:
            for mod in modules:
                file=mod+'.py'
                with (tmp/file).open('xb')as d:d.write(z.read(file))
            with zipfile.ZipFile(io.BytesIO(blobs[BANKS[0][1]]))as t:
                guard(z.read('interior.py')==t.read('architecture/depth/interior.py'))
        sys.path.insert(0,str(tmp))
        try:
            import compare
            for mod in modules:guard(Path(sys.modules[mod].__file__).resolve()==tmp/(mod+'.py'))
            yield compare
        finally:
            sys.path.remove(str(tmp))
            for mod in modules:sys.modules.pop(mod,None)
def linked(a,b):
    if any(x.get('clock')is None or x.get('bank')is None for x in (a,b)):return False
    return 900<=b['clock']-a['clock']<=1140 and b['bank']>a['bank']
def leg(lib,x,coin,style,units,reverse):
    guard(type(units)is int and units>0 and type(reverse)is bool and coin in ASSETS and style in PATHS)
    if x['bank']is None or x['clock']is None:
        return None,'missing bank',0
    phase='expanded' if 'books'in x else 'baseline'
    f=lib.compare_leg(x,coin,style,phase,units,reverse)
    steps=lib.certify(x['pools'],x.get('books',{}),f['legs'])
    expected=[coin+'-USDC']if style=='direct'else ['WSOL-USDC',coin+'-WSOL']
    if reverse:expected.reverse()
    guard([q['pool']for q in f['legs']]==expected[:len(f['legs'])])
    amount=units
    for row in f['legs']:
        guard(row['gross']==amount)
        amount=row['received']
        guard(type(amount)is int and amount>0)
    if not f['available']:return None,f['reason'],steps
    guard(f['atoms']==amount and len(f['legs'])==len(expected),'not all legs priced')
    return amount,None,steps
def cap(amount,sol,charge,held):
    guard(type(amount)is int and 0<amount<=CAP and type(charge)is int and charge in CHARGES)
    guard(type(held)is int and held in (0,767350,1521825))
    if sol is None:return None
    guard(type(sol)is F and sol>0)
    return amount+(charge+held)*sol/1000<=CAP
def rr(amount,returned,a,b,fee):
    guard(type(amount)is int and amount>0 and type(fee)is int and fee in CHARGES)
    if returned is None or a is None or b is None:return None
    guard(type(returned)is int and returned>0 and type(a)is F and type(b)is F and a>0 and b>0)
    # From SOL to micro-USDC. One SOL equals one billion lamports.
    return (returned-amount-(a+b)*fee/1000)*10000/amount
def price(lib,a,b,asset,style,amount):
    guard(amount in (420000,500000,620000,750000)and type(amount)is int)
    buy,reason,steps=leg(lib,a,asset,style,amount,False)
    back=None
    if buy is not None:
        if linked(a,b):
            back,reason,other=leg(lib,b,asset,style,buy,True)
            steps+=other
        else:reason='interval unavailable'
    p,q=map(lib.mark,(a,b))
    held=767350+(754475 if style=='bridge'else 0)
    tests=[]
    for fee in CHARGES:
        result=rr(amount,back,p,q,fee)
        tests.append(dict(charge=fee,fit=cap(amount,p,fee,0),with_deposit=cap(amount,p,fee,held),
                bps=str(result)if result is not None else None))
    return dict(amount=amount,lot=buy,sale=back,why=reason,steps=steps,held=held,tests=tests)
def classify(first,second):
    if first is None and second is None:return 'neither'
    if first is None:return 'larger_only'
    if second is None:return 'smaller_only'
    return 'both'
def comparison(x,y,k):
    a,b=x['tests'][k],y['tests'][k]
    guard((x['amount'],y['amount'])in TICKETS and a['charge']==b['charge']==CHARGES[k])
    price_state=classify(a['bps'],b['bps'])
    out=dict(priced=price_state,win=None,delta=None,fee_delta=None)
    if price_state!='both':return out
    s,f=F(a['bps']),F(b['bps'])
    drag=s-f-F(x['tests'][2]['bps'])+F(y['tests'][2]['bps'])
    guard(drag<=0 and (drag<0)==(k!=2))
    return dict(priced='both',win=classify(True if s>0 else None,True if f>0 else None),delta=str(s-f),fee_delta=str(drag))
def summarize(frames,k):
    def mid(rows):return str(median(rows))if rows else None
    both=[m for m in frames if m['comparisons'][k]['priced']=='both']
    red=[m['comparisons'][k]for m in both]
    caps=[]
    for side in ('small','large'):
        q=[m[side]['tests'][k]for m in frames]
        fits=sum(y['fit']is True for y in q)
        new=sum(y['with_deposit']is True for y in q)
        capital=sum(y['fit']is not None for y in q)
        guard(new<=fits<=capital)
        caps.append(dict(opening_marks=capital,fit=fits,with_deposit=new))
    by=Counter(m['comparisons'][k]['priced']for m in frames)
    votes=Counter(r['win']for r in red)
    return dict(fee=CHARGES[k],planned=len(frames),same_prices=len(both),available=dict(by),
        positive=dict(votes),cap=caps,windows=len({(m['sample'],m['index'])for m in both}),
        middle_delta=mid([F(z['delta'])for z in red]),middle_charge=mid([F(z['fee_delta'])for z in red]),
        small=mid([F(m['small']['tests'][k]['bps'])for m in both]),
        large=mid([F(m['large']['tests'][k]['bps'])for m in both]))
def calculate(blobs):
    packets=list(saved(blobs));sheets=[]
    guard(len(packets)==11)
    with library(blobs)as lib:
        for early,reference in TICKETS:
            rows=[]
            for cohort,i,a,b in packets:
                p,q=map(lib.mark,(a,b))
                for sym in ASSETS:
                    for via in PATHS:
                        s=price(lib,a,b,sym,via,early)
                        r=price(lib,a,b,sym,via,reference)
                        rows.append(dict(sample=cohort,index=i,symbol=sym,path=via,small=s,large=r,
                            opening=a['clock'],ending=b['clock'],linked=linked(a,b),
                            sol=[None if v is None else str(v)for v in (p,q)],
                            comparisons=[comparison(s,r,k)for k in range(3)]))
            guard(len(rows)==66)
            summary=[summarize(rows,k)for k in range(3)]
            sheets.append(dict(amounts=[early,reference],rows=rows,summary=summary))
    return dict(sheets=sheets,inputs={k:sha(b)for k,b in blobs.items()})
def files(folder):
    return {name:raw(folder/name)for k,name,pin,n in BANKS}
def matches(folder):
    doc=calculate(files(folder))
    guard(encode(doc)==raw(folder/'Results.json'),'different computation')
    return doc
if __name__=='__main__':
    result=matches(HERE)
    for sheet in result['sheets']:
        print('Principal in micro-USDC',sheet['amounts'])
        for m in sheet['summary']:
            print(m['fee'],'lamports each way',m['same_prices'],'priced, positive',m['positive'])
