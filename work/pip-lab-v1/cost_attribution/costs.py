"""Historical decomposition of the original cashflows. No new entries or fills."""
from collections import Counter
from datetime import datetime,timezone
from hashlib import sha256
import json
from pathlib import Path
import sys,time

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
BOOK=BASE/'teams/solana_range/Results.json'
PROOF=BASE/'teams/solana_range_audit/Match.json'
LOCK=HERE/'Design.json'
RESULT=HERE/'Charges.json'
EXPECTED='54b7c14e6bf7afed0f566154ab27d2aeb305a3ce23ed2c36d2f6d542aeb2f2b3'
MATCH='3da379fae1e0f59e7b06bc8d977e936d91b8fde5e759f3716d35ea0bf25e8f16'
E=10**11
U=10**5
N=620000
PRICE=N*U
FEE=50_000*6129
SETUP=754_475*6129
ASSETS=('JUPUSDT','PYTHUSDT','RAYUSDT')
def utc(y,m):return int(datetime(y,m,1,tzinfo=timezone.utc).timestamp())
START,MID,END=utc(2024,4),utc(2025,8),utc(2026,12)
PERIODS={'continuous':(START,END),'first':(START,MID),'second':(MID,END)}
COST={'standard':50,'stress':150}
def require(f,msg='data not as declared'):
    if not f:raise ValueError(msg)
def digest(b):return sha256(b).hexdigest()
def pack(v):return (json.dumps(v,allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode('ascii')
def read(p):
    require(p.is_relative_to(BASE) and p.resolve()==p and not p.is_symlink() and p.is_file() and 0<p.stat().st_size<35000000)
    return p.read_bytes()
def pairs(kv):
    v=dict(kv);require(len(v)==len(kv))
    return v
def exact(p,h):
    b=read(p)
    require(digest(b)==h)
    return json.loads(b,object_pairs_hook=pairs)
def save(p,v):
    b=pack(v)
    require(p.resolve()==p and p in (LOCK,RESULT))
    if not p.exists():
        with p.open('xb')as fp:fp.write(b)
    require(read(p)==b)
    return digest(b)
def method():
    return {k:digest(read(HERE/k))for k in ('Plan.md','costs.py','tests.py')}
def intval(x):
    require(type(x)is int)
    return x
def match(actual,expected):
    for k,n in expected.items():require(intval(actual[k])==n,k)
def sale(t,charged,rate):
    symbol=t['symbol']
    require(symbol in ASSETS and rate in (50,150) and t['reason']in ('time','stop'))
    x=intval(t['entry_price']);y=intval(t['exit_price'])
    require(min(x,y)>0)
    setup=SETUP if symbol not in charged else 0
    debit=PRICE+FEE+setup
    quote=N*y//x*U
    gross=(N*y*(10000-rate)**2//(x*10**8))*U
    delta=quote-PRICE
    drag=quote-gross
    net=gross-PRICE-2*FEE-setup
    require(drag>=0 and gross>=0)
    match(t,dict(deposit=setup,debit=debit,gross=gross,net=net))
    require(delta-drag-2*FEE-setup==net)
    return dict(sold=1,principal=PRICE,receipts=gross,price=delta,conversion=drag,network=2*FEE,locked=setup,
                net=net,positive_price=int(delta>0),positive_net=int(net>0),lost_edge=int(delta>0 and net<=0),
                gain_without_setup=int(net<=0 and net+setup>0))
def aggregate(rows):
    keys='sold principal receipts price conversion network locked net positive_price positive_net lost_edge gain_without_setup'.split()
    v=Counter(dict.fromkeys(keys,0))
    for r in rows:
        require(r.keys()==v.keys())
        v.update(r)
    require(v['price']-v['conversion']-v['network']-v['locked']==v['net'])
    require(v['positive_price']==v['positive_net']+v['lost_edge'] and v['positive_net']<=v['sold'])
    return dict(v)
def account(day,case,book):
    lo,hi=PERIODS[day]
    require(book['status']=='resolved' and type(book['trades'])is list and book['funding_gates']['missing_fill']==0)
    rows={'time':[],'stop':[]}
    cash=8*E
    prev=lo-1
    paid=set()
    for t in book['trades']:
        d=intval(t['decision']);a=intval(t['entry']);b=intval(t['exit'])
        require(d%21600==0 and prev<d and a==d+3600 and a+48*3600<hi)
        require(a<b<=a+48*3600 and b%3600==0 and t['duration']==(b-a)//3600)
        if t['reason']=='time':
            require(b==a+48*3600)
        else:
            require(intval(t['exit_price'])==min(intval(t['trigger_low']),intval(t['next_open'])))
        out=sale(t,paid,COST[case]);paid.add(t['symbol'])
        require(10*t['debit']<=cash)
        cash+=out['net'];prev=b
        rows[t['reason']].append(out)
    result={k:aggregate(v)for k,v in rows.items()}
    a=aggregate(rows['time']+rows['stop'])
    require(a==aggregate(result.values()))
    require(cash-8*E==a['net'])
    match(book,dict(net=a['net'],bought=a['sold'],sold=a['sold'],stops=result['stop']['sold'],wins=a['positive_net'],
        fees=a['network'],deposits=a['locked'],principal=a['principal'],sales=a['receipts'],closing=cash,cash=cash))
    return dict(all=a,**result)
def run(pin):
    design=exact(LOCK,pin)
    require(design['method']==method() and design['book']==EXPECTED and design['check']==MATCH)
    proof=exact(PROOF,MATCH)
    require(proof['lead']==EXPECTED)
    data=exact(BOOK,EXPECTED)
    require(proof['source']==data['input'] and data['initial']==8*E and data['scale']==E)
    paths={}
    for name in PERIODS:
        for case in COST:
            for rule in ('recovery','continuation'):
                k='/'.join([name,case,rule])
                paths[k]=account(name,case,data['accounts'][k+'/all'])
    require(digest(read(BOOK))==EXPECTED and digest(read(PROOF))==MATCH and digest(read(LOCK))==pin and method()==design['method'])
    sha=save(RESULT,dict(design=pin,scale=E,source=EXPECTED,paths=paths))
    print('receipt',sha)
    for k,t in paths.items():print(k,*[t['all'][z]for z in ('price','conversion','network','locked','net','lost_edge')])
if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__)
    if sys.argv[1:]==['seal']:
        require(not LOCK.exists() and not RESULT.exists())
        print('seal',save(LOCK,dict(at=time.time_ns(),method=method(),book=EXPECTED,check=MATCH)))
    else:run(*sys.argv[1:])
