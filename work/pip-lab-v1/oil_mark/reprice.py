"""A single annual issuer convention check, with retained cash on dividends."""
from pathlib import Path
from fractions import Fraction as F
from hashlib import sha256
import json,sys
D=Path(__file__).resolve().parent
L=D.parent
def need(v,msg):
    if not v:raise ValueError(msg)
def h(p):return sha256(p.read_bytes()).hexdigest()
def get(p,digest):
    need(h(p)==digest,p)
    return json.loads(p.read_bytes())
def write(p,a):
    b=(json.dumps(a,sort_keys=True,indent=2)+'\n').encode()
    with p.open('xb')as f:f.write(b)
    need(p.read_bytes()==b,p)
    return h(p)
def pins():
    folder=L/'article_control'
    inputs=get(folder/'Inputs.json','739aa52ecb15078c7b13a301020040ad71db60538a46ea8b959ce6f350586c54')
    inputs['teams/december_three/Receipt.json']='023d69b095f39004adc50dea348a8aba5d795b39a4b0ff57205c41a92ef7d219'
    m=get(L/'teams/december_three/Receipt.json',inputs['teams/december_three/Receipt.json'])
    inputs['teams/december_three/Summary.json']=m['sha256']['Summary.json']
    inputs['oil_mark/Plan.md']='6bec9a234582b0fb7af15e9482e3757523860b775826a3eebc1ac4c76d34a716'
    inputs['oil_mark/reprice.py']=h(Path(__file__).resolve())
    for path,code in inputs.items():
        need(h(L/path)==code,path)
    return inputs
def years(book,rate,mode,rule):
    from comparison import dec
    wealth=F(40000)
    paid=0
    first=None
    ledger=[]
    for y in range(2016,2026):
        old=wealth
        if y>=2021 and rule!='growth':
            protected=40000 if rule=='surplus' else 0
            n=min(12,max(0,(old-protected)//4000))
            wealth-=n*4000
            paid+=n
            if n<12 and not first:first=f'{y}-{n+1:02d}'
        else:n=0
        invest=(wealth/3-1)/(1+rate)
        need(invest>=25,'minimum')
        shares=[book[y][i] for i in (1,2,3)]
        cash=F(0)
        if mode=='cash_dividend' and y==2022:
            need(shares[1]==F(200,121),'MRO factor')
            shares[1]=F(2707,1642)
            cash=invest*F(32,1642)
        wealth=invest*sum(shares)*(1-rate)-3+cash
        ledger.append(dict(year=y,start=dec(old),bills=n,dividend=dec(cash),end=dec(wealth)))
    return dict(ledger=ledger,end=dec(wealth),count=paid,paid=paid*4000,first_miss=first,
                hits_520k=wealth>=520000 if rule=='growth' else None,
                first_year_hit=F(ledger[0]['end'])>=88000)
def compute():
    sys.path.insert(0,str(L/'article_control'))
    from comparison import roster,COSTS,dec
    book=roster()
    need(book[2022][2]==F(200,121),'MRO')
    s=json.loads((L/'teams/december_three/Summary.json').read_bytes())
    out={}
    for tag,rate in COSTS.items():
        data={}
        for case in ['printed','cash_dividend']:
            stats={k:years(book,rate,case,k)for k in ['growth','available','surplus']}
            if case=='printed':
                top=s[tag]['three']
                need(dec(F(top['end']))==stats['growth']['end'],'old growth')
                for x in ['available','surplus']:
                    need(dec(F(top[x]['end']))==stats[x]['end'],'old balance')
                    for field in ['count','first_miss']:
                        need(top[x][field]==stats[x][field],field)
            data[case]=stats
        out[tag]=data
    return dict(costs=out,percent=dict(printed=dec(100*(F(200,121)-1),6),
        cash_dividend=dec(100*(F(2739,1642)-1),6)),order_permission=False)
if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12),'3.12 -B -I -S')
    p=D/'Lock.json'
    f=D/'Results.json'
    if sys.argv[1:]==['lock']:print(write(p,pins()))
    else:
        need(json.loads(p.read_bytes())==pins(),'evidence')
        res=compute()
        if sys.argv[1:]==['record']:print(write(f,res))
        else:need(sys.argv[1:]==['check'],'check')
        need(json.loads(f.read_bytes())==res,'outputs')
        print(res['percent'])
        for k,v in res['costs'].items():
            for m,w in v.items():
                print(k,m,[(j,g['ledger'][6]['end'],g['end'],g['count'],g['first_miss'])for j,g in w.items()])
