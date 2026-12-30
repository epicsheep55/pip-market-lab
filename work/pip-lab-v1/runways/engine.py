"""Real annual cash requirements with deposits after each market period. No credentials or network."""
import json,datetime,math,hashlib,sys,csv,io,importlib.util
from decimal import Decimal as D, getcontext, ROUND_FLOOR
from pathlib import Path
from itertools import product
getcontext().prec=60
BASE=Path(__file__).resolve().parent
SOURCE=BASE.parent/'teams'/'long_market'
TAGS=('Equity','Balanced','NoEquity','Reserve','Cash')
TERMS=('Base','Stress')
GROW=(5,10,15,20,30)
YEARS=(10,20)
PAY=(0,500,1000,2000)
POLICY=('exhaustion','contributions','both')
HEADER='strategy cost path years spend saving start removed principal capital exhaustion contributions both'.split()
TINY=D("1e-28")
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def demand(v,msg):
    if not v:raise ValueError(msg)
def packed(z):return (json.dumps(z,ensure_ascii=False,sort_keys=True,indent=1,allow_nan=False)+'\n').encode()
def keep(f,b):
    demand(f.resolve()==f and f.parent==BASE,'target')
    if not f.exists():
        with f.open('xb') as fd:fd.write(b)
    demand(f.read_bytes()==b,'receipt changed '+f.name)
def prior():
    source=SOURCE/'private'/'histret.html'
    demand(sha(source)=='502ce80f847e9aeb1a8cff859d4baa3adcd7fe724490d724272fd332e8d8513d','vintage')
    spec=importlib.util.spec_from_file_location('annual',SOURCE/'model.py')
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    src,a=m.table()
    demand(sorted(src)==list(range(1928,2024))and not a['missing_years'],'history')
    return m,src
def factors():
    m,src=prior();adj={};cut={}
    for name,cost in product(TAGS,TERMS):
        cut[name,cost]=D(1)-D(str(m.haircut(name,cost)))
        for spend in (False,True):
            path={}
            for y,row in src.items():
                u=m.net(row,name,cost,spend)
                if name=='Cash':
                    v=D(1)/D(str(round(1/row['Cash'],4)))
                else:
                    # Printed annual gross factors have four decimal places.
                    # A one-digit component weight and four-digit cost need at most nine.
                    v=D(str(round(u,9)))
                demand(v>0 and abs(float(v)-u)<1e-13,'precision')
                path[y]=v
            adj[name,cost,spend]=path
    return cut,adj
def build_capital(net,charge,saving):
    demand(isinstance(net,tuple)and len(net)>0 and all(isinstance(x,D)and x.is_finite() and x>0 for x in net),'growth')
    demand(isinstance(charge,D)and 0<charge<=1 and type(saving)==int and saving>=0,'terms')
    b=D(40000)*charge
    deposit=D(12*saving)*charge
    for f in net:b=b*f+deposit
    return b
def available(b,floor,end,net,payment):
    # Work backwards from final wealth. Each year's money must be set aside first.
    need=end
    for g in reversed(net):need=payment+max(floor,need/g)
    return b+TINY>=need
def capacity(b,floor,end,net):
    demand(all(isinstance(v,D)and v.is_finite()and v>=0 for v in (b,floor,end)),'balance')
    demand(type(net)==tuple and len(net)>0 and all(type(v)==D and v.is_finite()and v>0 for v in net),'spending')
    # Remaining wealth is A minus C times a year's fixed take. Enforce each active limit.
    a,c=b,D(0)
    cap=b
    for g in net:
        c+=1
        cap=min(cap,(a-floor)/c)
        a*=g;c*=g
    cap=min(cap,(a-end)/c)
    if cap<-TINY:
        demand(not available(b,floor,end,net,D(0)),'false floor failure')
        return None
    unit=D('.12')
    cents=int(((cap+TINY)/unit).to_integral_value(rounding=ROUND_FLOOR))
    demand(cents>=0 and available(b,floor,end,net,cents*unit),'cap too high')
    demand(not available(b,floor,end,net,(cents+1)*unit),'cap too low')
    return cents
def compute():
    cut,adj=factors()
    cash=adj['Cash','Base',False]
    for name,cost,n,r in product(TAGS,TERMS,GROW,YEARS):
        grow=adj[name,cost,False];income=adj[name,cost,True]
        for y in range(1928,2024-n-r+1):
            f=tuple(grow[j]for j in range(y,y+n))
            g=tuple(income[j]for j in range(y+n,y+n+r))
            strongest=f.index(max(f))
            for saving,mode in product(PAY,('observed','replace')):
                stamp=None if mode=='observed'else y+strongest
                actual=f if stamp is None else f[:strongest]+(cash[stamp],)+f[strongest+1:]
                b=build_capital(actual,cut[name,cost],saving)
                p=D(40000+12*n*saving)
                values=(capacity(b,D(0),D(0),g),capacity(b,p,p,g),capacity(b,p,max(b,p),g))
                demand(values[0] is not None and values[0]>=(values[1]or 0)>=(values[2]or 0)and not(values[1]is None and values[2]is not None),'order')
                yield name,cost,mode,n,r,saving,y,stamp,int(p),format(b,'.18f'),*values
def fingerprint():
    paths=[BASE/'Plan.md',BASE/'engine.py',BASE/'tests.py',SOURCE/'Source.json',SOURCE/'model.py',SOURCE/'private/histret.html']
    return {p.relative_to(BASE.parent).as_posix():sha(p)for p in paths}
def main(argv):
    demand(__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and sys.version_info[:2]==(3,12),'isolated Python 3.12 only')
    f=BASE/'Seal.json'
    if argv==['seal']:
        demand(not f.exists()and not(BASE/'Cases.csv').exists(),'frozen')
        now=datetime.datetime.now(datetime.timezone.utc).isoformat()
        keep(f,packed(dict(inputs=fingerprint(),utc=now,kind='before scoring')))
        print(sha(f))
        return
    demand(len(argv)==2 and argv[0]in ('score','verify')and sha(f)==argv[1]and json.loads(f.read_bytes())['inputs']==fingerprint(),'changed')
    z=io.StringIO();wr=csv.writer(z,lineterminator='\n');wr.writerow(HEADER)
    i=0;unique=set()
    for row in compute():
        demand(tuple(row[:7])not in unique,'duplicate')
        unique.add(tuple(row[:7]))
        wr.writerow(row);i+=1
    demand(i==52800,'row count')
    destination=BASE/'Cases.csv'
    if argv[0]=='verify':demand(destination.is_file()and (BASE/'Receipt.json').exists(),'missing')
    keep(destination,z.getvalue().encode('ascii'))
    info=dict(input=sha(f),cases=i,sha256=sha(destination),dollars='real US at launch',monthly='whole cents at annual budget / 12',null='floor failed without a positive payment')
    keep(BASE/'Receipt.json',packed(info))
    print(i,info['sha256'])
if __name__=='__main__':main(sys.argv[1:])
