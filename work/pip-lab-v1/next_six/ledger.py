"""Twenty-minute research clocks, with no account, provider, broker or shell API."""
from __future__ import annotations
from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
from collections import namedtuple,Counter
import csv,io,sys,json
HERE=Path(__file__).resolve().parent
CLOCKS=(20,40,60,80,100,120)
MARKETS='ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
TIME=int(datetime(2026,12,28,20,0,tzinfo=timezone.utc).timestamp())*1000
LOWER=TIME+146*60000
UPPER=TIME+175*60000
FEES={'standard':(20,3100),'stress':(50,6200),'low':(10,310)}
START=8000000
SIZE=620000
Bar=namedtuple('Bar','o h l c')
def check(v,m='unexpected'):
    if not v:raise ValueError(m)
def hashof(b):return sha256(b).hexdigest()
def raw(n):
    p=HERE/n
    check(p==p.resolve()and p.is_relative_to(HERE))
    return p.read_bytes()
def load(n):return json.loads(raw(n))
def save(n,v,mode):
    if isinstance(v,list):
        txt=io.StringIO()
        if v:
            writer=csv.DictWriter(txt,fieldnames=list(v[0]),lineterminator='\n')
            writer.writeheader();writer.writerows(v)
        b=txt.getvalue().encode('utf8')
    else:b=(json.dumps(v,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('utf8')
    if mode=='write':
        with (HERE/n).open('xb') as out:out.write(b)
    check(raw(n)==b,'changed '+n)
    return hashof(b)
def validate_plan():
    freeze=load('Freeze.json')
    check(hashof(raw('Plan.md'))==freeze['plan']=='b96eabcebe7578039985eb5a074ce703435d3a493b8e665143d30194379aae5e')
    check(datetime.fromisoformat(freeze['frozen_utc']).timestamp()*1000<TIME)
def parse(b):
    c=csv.reader(b.decode('utf8').splitlines())
    check(next(c)==['open_ms','open','high','low','close','volume','close_ms','trades'])
    r=[]
    for i,(date,o,h,l,cl,vol,end,n)in enumerate(c):
        check(int(date)==TIME+i*60000 and int(end)==int(date)+59999 and int(n)>0 and Decimal(vol)>0,'time or volume')
        q=Bar(*(F(v)for v in(o,h,l,cl)))
        check(0<q.l<=min(q.c,q.o)<=max(q.c,q.o)<=q.h,'inconsistent candle')
        r.append(q)
    check(len(r)==141,'missing minute')
    return tuple(r)
def read():
    validate_plan()
    check(LOWER<=int(datetime.now(timezone.utc).timestamp()*1000),'too early')
    req=load('Received.json')
    check(req['open']==load('Started.json'))
    check([x['name']for x in req['records']]==MARKETS+['SOL'])
    known={};sources={};unavailable={}
    for q in req['records']:
        m=q['name']
        check(q['query']==dict(symbol=m+'USDT',startTime=TIME,endTime=TIME+141*60000-1,limit=141,interval='1m'))
        obs=q['observed']
        check(len(obs)<=2 and (len(obs)<2 or obs[0]['condition']=='transport'))
        if q['status']!='accepted':
            unavailable[m]=q['status'];continue
        check(len(obs)>=1 and obs[-1]['condition']=='accepted'and obs[-1]['count']==141)
        check(LOWER<=obs[-1]['sent']<=obs[-1]['then']<UPPER)
        b=raw('prices/'+m+'.csv');known[m]=parse(b);sources[m]=hashof(b)
    return known,sources,unavailable
def value(p,q,fee):
    rate,flat=fee
    z=SIZE*F(q)/F(p)
    gross=int(z)
    credit=int(z*(10000-rate)**2/100000000)
    return gross-SIZE,credit-SIZE-2*flat,credit
def decision(px,t):
    ratios={k:F(px[k][t-1].c)/px[k][t-20].o for k in MARKETS}
    win=sorted((k for k in MARKETS if ratios[k]>1),key=lambda k:(-ratios[k],k))
    return len(win),win[:3]if len(win)>=6 else []
def paths(px,key,cost):
    fee=FEES[cost]
    state=START;cash=START
    outcomes=[];history=[]
    for t in CLOCKS:
        n,candidates=decision(px,t)
        start=state
        planned={};active={};blocked=[]
        sums=0
        for k in candidates:
            full=SIZE+2*fee[1]
            if full>cash or full*10>state or full>820000:
                blocked.append(k);continue
            cash-=full
            active[k]=px[k][t+1].o
        opened=len(active)
        for i in range(t+1,t+21):
            for k in sorted(list(active)):
                b=px[k][i];p=active[k];stop=p*F(85,100)
                if b.o<=stop:why,q='gap',b.o
                elif planned.get(k)==i:why,q='profit signal',b.o
                elif i==t+20:why,q='scheduled',b.o
                elif b.l<=stop:why,q='stop',stop
                else:continue
                gross,net,paid=value(p,q,fee)
                outcomes.append(dict(cost=cost,mode=key,window=t,name=k,entry=t+1,signal=planned[k]-2 if k in planned else '',
                                     exit=i,reason=why,gross=gross,fees=gross-net,net=net))
                state+=net;cash+=paid;sums+=net
                del active[k]
            check(cash+len(active)*(SIZE+2*fee[1])==state,'cash conservation')
            if not active:break
            if i>t+17 or key=='Fixed':continue
            gains={k:value(v,px[k][i].c,fee)[1] for k,v in active.items()}
            if key=='Separate':
                for k,g in gains.items():
                    if g>=6200:planned.setdefault(k,i+2)
            elif key=='Joint'and sums+sum(gains.values())>=6200*opened:
                for k in active:planned.setdefault(k,i+2)
        check(not active and state==cash and state==start+sums,'interval')
        history.append(dict(cost=cost,mode=key,window=t,positive=n,selected=' '.join(candidates),
           blocked=' '.join(blocked),buys=opened,change=sums,balance=state))
    check(START+sum(r['net']for r in outcomes)==state,'path')
    return outcomes,history
def upper(bars,t):
    options=[(F(bars[j].h if j<t+20 else bars[j].o)/bars[i].l,-i,-j)
             for i in range(t+1,t+20)for j in range(i,t+21)]
    ratio,neg_i,neg_j=max(options)
    return ratio,-neg_i,-neg_j
def controls(px,cost,kind):
    tickers={'Hold':['BNB','BTC','ETH'],'SOL':['SOL'],'Cash':[]}[kind]
    if not all(k in px for k in tickers):return None
    res=[]
    for k in tickers:
        gross,net,credit=value(px[k][21].o,px[k][140].o,FEES[cost])
        res.append(dict(cost=cost,mode=kind,window='all',name=k,entry=21,signal='',exit=140,reason='end',gross=gross,fees=gross-net,net=net))
    return res
def aggregate(px,known=None,missing=None):
    summary={'sources':known or {},'missing':missing or {},'primary_available':all(k in px for k in MARKETS)}
    if not summary['primary_available']:return summary,[],[],[]
    limits={(t,k):upper(px[k],t)for t in CLOCKS for k in MARKETS}
    sales=[];windows=[];bounds=[];summary['cases']={}
    for cost,rate in FEES.items():
        info={}
        for mode in ('Separate','Joint','Fixed','Hold','SOL','Cash'):
            if mode in ('Separate','Joint','Fixed'):
                r,hist=paths(px,mode,cost)
                windows.extend(hist)
            else:r=controls(px,cost,mode)
            if r is None:info[mode]=None;continue
            sales.extend(r)
            gains=[x['net'] for x in r];net=sum(gains)
            info[mode]={'sales':len(r),'final':START+net,'net':net,'wins':sum(x>0 for x in gains),'gross':sum(x['gross']for x in r),
                       'fees':sum(x['fees']for x in r),'less_top':net-max(gains,default=0),'reasons':dict(Counter(x['reason']for x in r))}
        active=info['Separate']['net']
        info['beat']=bool(active>max(info[m]['net']for m in ['Fixed','Joint','Cash']))
        pos=[]
        for (clock,k),(ratio,i,j)in limits.items():
            g,n,_=value(1,ratio,rate)
            bounds.append(dict(cost=cost,window=clock,name=k,entry=i,exit=j,gross=g,net=n))
            if n>0:pos.append(clock)
        info['positive_upper_bounds']=len(pos);info['possible_windows']=len(set(pos))
        info['max_upper_net']=max(x['net']for x in bounds if x['cost']==cost)
        summary['cases'][cost]=info
    for x in sales:
        if x['mode']in ('Separate','Joint','Fixed'):
            h=limits[x['window'],x['name']][0]
            check(x['net']<=value(1,h,FEES[x['cost']])[1],'upper violated')
    return summary,sales,windows,bounds
def execute(mode):
    validate_plan()
    files={f:hashof(raw(f))for f in ['Freeze.json','Plan.md','ledger.py','synthetic.py','Reader.txt']}
    if mode=='lock':
        check(datetime.now(timezone.utc).timestamp()*1000<LOWER,'late seal')
        print(save('Code.json',files,'write'));return
    save('Code.json',files,'check')
    px,known,missing=read()
    s,a,b,c=aggregate(px,known,missing)
    s['requests']=hashof(raw('Received.json'))
    s['files']={name:save(name,art,mode)for name,art in [('Sales.csv',a),('Windows.csv',b),('Upper.csv',c)]}
    print(save('Results.json',s,mode),len(a),len(b),len(c))
    for k,x in s.get('cases',{}).items():
        print(k,x['positive_upper_bounds'],x['possible_windows'],x['Separate'],x['beat'])
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12)and sys.dont_write_bytecode and sys.flags.no_site and sys.flags.isolated)
    check(sys.argv[1]in('write','check','lock'))
    execute(sys.argv[1])
