"""Independent replay of rules 13 and 10. Only uses in-memory inputs provided by caller."""
from array import array
from collections import Counter
from datetime import datetime,timezone
from decimal import Decimal
from calendar import monthrange
from math import floor
from struct import iter_unpack

SYMBOLS=('ADAUSDT','BCHUSDT','BTCUSDT','ETHUSDT','LTCUSDT','XEMUSDT','XRPUSDT')
ORIGIN=int(datetime(2018,1,1,tzinfo=timezone.utc).timestamp())
DATES=tuple(f'{year:04d}-{month:02d}'for year in [2018,2019] for month in range(1,13))+('2020-01',)
OFFSET={DATES[0]:0}
for y,ym in enumerate(DATES[1:]):
    OFFSET[ym]=OFFSET[DATES[y]]+24*monthrange(2018+y//12,1+y%12)[1]
TOTAL=OFFSET['2020-01']
SLOTS=range(OFFSET['2018-02'],TOTAL,6)
CASES={'standard':(20,3100),'stress':(50,6200),'lower':(10,310),'zero':(0,0)}
def epoch(i):return ORIGIN+3600*i
def first_last_conflicts(bounds):
    """Map (symbol, YYYY-MM) to first open and last close in milliseconds."""
    return [(s,a,b,bounds[s,a][1]-bounds[s,b][0]+1) for s in SYMBOLS for a,b in zip(DATES,DATES[1:])
            if (s,a) in bounds and (s,b) in bounds and bounds[s,a][1]>=bounds[s,b][0]]
class Series:
    def __init__(self,binary):
        assert len(binary)==TOTAL*len(SYMBOLS)*56
        self.op=[];self.cl=[];self.low=[];self.holes=[]
        records=iter_unpack('<ddddddd',binary)
        for ticker in SYMBOLS:
            op=array('d');low=array('d');cl=array('d');missing=array('L',[0])
            for i in range(TOTAL):
                a,b,c,d,v,n,t=next(records)
                assert (a==b==c==d==v==n==t==0) or (0<c<=min(a,d)<=max(a,d)<=b and v>0 and n>0 and 0<=t<=v)
                op.append(a);cl.append(d);low.append(c);missing.append(missing[-1]+int(a==0))
            self.op.append(op);self.cl.append(cl);self.low.append(low);self.holes.append(missing)
    def eligible(self,s,start,stop):return self.holes[s][stop]==self.holes[s][start]
    def signals(self):
        selected={10:[],13:[]}
        coverage={m:[0,0]for m in DATES[1:-1]}
        for i in SLOTS:
            ym=datetime.fromtimestamp(epoch(i),timezone.utc).strftime('%Y-%m')
            usable=[s for s in range(7) if self.eligible(s,i-168,i)]
            coverage[ym][1]+=1
            ready=len(usable)>=4
            coverage[ym][0]+=int(ready)
            candidates={}
            count=0
            for s in usable:
                close=self.cl[s]
                latest=close[i-1]
                count+=int(latest>close[i-25])
                if latest>close[i-73] and latest>close[i-168]:
                    weekly=latest/close[i-168]-1
                    three_days=latest/close[i-73]-1
                    candidates[s]=weekly+three_days/2
            winner=max(candidates,key=lambda s:(candidates[s],-s)) if ready and candidates else None
            cash_filter=2 in candidates and count>=(3*len(usable)+4)//5
            selected[10].append([i,winner])
            selected[13].append([i,winner if cash_filter else None])
        return selected,coverage
    def scenario(self,arm,selected,begin,end,period,wait,label):
        left,right=OFFSET[begin],OFFSET[end]
        bps,fee=CASES[label]
        keep=(1-bps/10000)**2
        def net(value,ratio):return floor(value*keep*ratio)-(value+fee+fee)
        btc=self.op[2]
        entry=btc[left+wait];sale=btc[right-1]
        info=net(620000,sale/entry) if entry>0 and sale>0 else None
        benchmark=info if self.eligible(2,left+wait,right) else None
        next_free=left
        cash=high=8000000
        draw=0
        trace=[]
        months=Counter();assets=Counter();counts=Counter()
        gap=None
        for i,s in selected:
            if not left<=i<right:continue
            counts['checks']+=1
            if s is None:continue
            counts['signals']+=1
            if i<next_free:counts['held']+=1;continue
            opened=i+wait
            scheduled=opened+96
            if scheduled>=right:counts['late']+=1;continue
            cents=min(62,(min(cash,8200000)-20*fee)//100000)
            if cents<42:counts['minimum']+=1;continue
            stake=cents*10000
            quote=self.op[s][opened]
            if not quote:counts['no_entry']+=1;continue
            threshold=Decimal(str(quote))*Decimal('0.85')
            for k in range(opened,scheduled+1):
                now=self.op[s][k]
                if not now:
                    gap={'symbol':SYMBOLS[s],'decision':epoch(i),'entry':epoch(opened),'unknown':epoch(k),'amount':stake}
                    counts['unpriced']+=1
                    break
                if k==scheduled:ratio=now/quote;reason='time';break
                if Decimal(str(self.low[s][k]))<=threshold:ratio=min(0.85,now/quote);reason='stop';break
            if gap:break
            next_free=k+1
            counts[reason]+=1
            pnl=net(stake,ratio)
            cash+=pnl
            high=max(high,cash)
            draw=max(draw,high-cash)
            trace.append([epoch(i),SYMBOLS[s],epoch(opened),epoch(k),reason,stake,pnl,cash,floor(stake*ratio)-stake-pnl])
            months[datetime.fromtimestamp(epoch(k),timezone.utc).strftime('%Y-%m')]+=pnl
            assets[SYMBOLS[s]]+=pnl
        closed=cash-8000000
        adjusted=lambda values:None if gap else closed-max(0,max(values,default=0))
        return dict(arm=arm,period=period,start=begin,end=end,delay=wait,cost=label,n=len(trace),wins=sum(t[6]>0 for t in trace),
                    gap=gap,net=None if gap else closed,closed=closed,draw=draw,fees=sum(t[-1]for t in trace),
                    without_sale=adjusted(t[6]for t in trace),without_asset=adjusted(assets.values()),without_month=adjusted(months.values()),
                    btc=benchmark,btc_endpoints=info,audit=dict(counts),assets=dict(assets),months=dict(months),sales=trace)
    def replay(self,arm,selected):
        assert arm in (10,13)
        run=lambda a,b,p,w,z:self.scenario(arm,selected[arm],a,b,p,w,z)
        return {'selected':selected[arm],
                'all':[run('2018-02','2020-01','all',wait,fee)for wait in (1,2)for fee in CASES],
                'years':[run(m,n,'year',1,'standard')for m,n in [('2018-02','2019-01'),('2019-01','2020-01')]],
                'monthly':[run(m,n,'month',1,z) for m,n in zip(DATES[1:],DATES[2:])for z in ('standard','stress')]}
