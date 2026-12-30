"""Historical allocation arithmetic. No current prices, broker, orders or wallet."""
from pathlib import Path
from collections import defaultdict
from math import fsum,isfinite,floor
import hashlib,importlib.util,csv,io,sys,datetime as dt
HERE=Path(__file__).resolve().parent
TEAMS=HERE.parent/'teams'
DIGEST='09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
FOLDERS=('index_trend','ai_growth','sectors_us','world_rotation','multi_stability','defensive_companies')
RULES=FOLDERS+('blend','core_growth','cash','spy','qqq','fixed_ai','spy_year','half_spy')
OMIT=tuple('skip_'+s for s in FOLDERS)
COST={'lower':(.35,.0001),'standard':(1.,.0005),'stress':(1.,.002)}
INIT=40000.
EPS=1.e-6
def need(check,msg):
    if not check:raise ValueError(msg)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(file):
    need(file.resolve()==file and file.is_file(),'path changed')
    return file.read_bytes()
def checked_module(folder,sub='rule'):
    file=TEAMS/folder/(sub+'.py')
    need(folder in FOLDERS and sub in ('rule','ceiling') and file.resolve()==file,'unexpected import')
    spec=importlib.util.spec_from_file_location('local_'+folder+'_'+sub,file)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
def price_history():
    blob=read(HERE/'Adjusted.csv')
    need(sha(blob)==DIGEST,'daily prices changed')
    stream=csv.reader(io.StringIO(blob.decode('ascii')))
    lbl,*symbols=next(stream)
    need(lbl=='Date' and symbols==sorted(set(symbols))and len(symbols)==24,'columns')
    days={}
    for record in stream:
        day=record[0]
        need(day not in days and dt.date.fromisoformat(day).isoformat()==day,'date')
        p=dict(zip(symbols,map(float,record[1:]),strict=True))
        need(all(isfinite(v)and v>0 for v in p.values()),'price')
        days[day]=p
    need(len(days)==2902 and list(days)==sorted(days)and min(days)=='2014-12-31'and max(days)=='2026-07-17','dates')
    spans=defaultdict(list)
    for d,p in days.items():
        if d<'2026-07-01':spans[d[:7]].append((d,p))
    need(len(spans)==139 and all(len(a)>15 for a in list(spans.values())[1:]),'full months')
    return list(spans),list(spans.values()),symbols
def evaluate(mod,window):
    need(tuple(sorted(set(mod.SYMBOLS)))==mod.SYMBOLS,'ticker list')
    hist={s:tuple(r[s] for r in window) for s in mod.SYMBOLS}
    orig=dict(hist)
    w=mod.weights(hist)
    need(hist==orig and type(w)is dict and set(w)<=set(hist)and sum(w.values())<=10000,'target')
    need(all(type(n)is int and 0<=n<=10000 for n in w.values()),'basis units')
    return {s:v for s,v in w.items()if v}
def signals(spans):
    mods={n:checked_module(n)for n in FOLDERS}
    outs={k:[]for k in RULES+OMIT}
    for index in range(13,len(spans)):
        window=[m[-1][1]for m in spans[index-13:index]]
        need(len(window)==13 and spans[index-1][-1][0]<spans[index][0][0],'timing')
        ws={n:evaluate(mod,window)for n,mod in mods.items()}
        def mix(proportions,den):
            d=defaultdict(int)
            for n,k in proportions.items():
                for s,weight in ws[n].items():d[s]+=k*weight
            return {s:v/(10000*den)for s,v in sorted(d.items())if v}
        for k in FOLDERS:outs[k].append(mix({k:1},1))
        outs['blend'].append(mix(dict.fromkeys(FOLDERS,1),6))
        outs['core_growth'].append(mix({'multi_stability':4,'ai_growth':1},5))
        for omit in FOLDERS:outs['skip_'+omit].append(mix({s:1 for s in FOLDERS if s!=omit},6))
        outs['cash'].append({})
        outs['spy'].append({'SPY':1.})
        outs['qqq'].append({'QQQ':1.})
        outs['fixed_ai'].append({'GOOGL':.1,'NVDA':.1,'SPY':.8})
        outs['spy_year'].append({'SPY':1.} if window[-1]['SPY']>window[0]['SPY'] else {})
        outs['half_spy'].append({'SPY':.5})
    for book,plans in outs.items():
        need(len(plans)==126,'target count')
        for w in plans:
            need(fsum(w.values())<=1.+1e-12 and all(0<v<=1 for v in w.values()),'budget')
            need(all(w.get(s,0)<=.1+1e-14 for s in ('GOOGL','NVDA','COST','JNJ','JPM','KO','WMT','XOM')),'direct stock cap')
    return outs

class Balance:
    def __init__(self,cost,mode):
        self.flat,self.rate=COST[cost]
        need(mode in ('retain','pay'),'mode')
        self.pay=mode=='pay'
        self.cash=INIT
        self.positions={}
        self.total_paid=0.
        self.peak=INIT
        self.drawdown=0.
        self.last=INIT
        self.delay=False
        self.tally()
    def tally(self):
        self.turnover=self.fees=0.
        self.buys=self.sales=self.closures=0
    def mark(self,p):
        return fsum(p[s]*q for s,q in self.positions.items())
    def net_if_closed(self,p):
        return self.cash+(1-self.rate)*self.mark(p)-self.flat*len(self.positions)
    def charge(self,gross):
        fee=self.flat+gross*self.rate
        self.fees+=fee
        self.turnover+=gross
        return fee
    def sell(self,p,w):
        before=self.cash+self.mark(p)
        sold=0
        for s in sorted(self.positions):
            units=self.positions[s]
            current=units*p[s]
            want=before*w.get(s,0)
            excess=current-want
            if want>EPS and excess<25:continue
            if want<=EPS:
                del self.positions[s]
                self.closures+=1
                excess=current
            else:self.positions[s]=want/p[s]
            need(excess>0,'empty sale')
            self.cash+=excess-self.charge(excess)
            self.sales+=1;sold+=1
        need(self.cash>=-EPS,'unfunded sale fee')
        return sold
    def buy(self,p,w):
        total=self.cash+self.mark(p)
        ask={s:total*w[s]-self.positions.get(s,0.)*p[s]for s in sorted(w)}
        need(not any(x<0 or not isfinite(x) for x in w.values())and fsum(w.values())<=1+1.e-12,'invalid weights')
        entries=[(s,v) for s,v in ask.items() if v>=25]
        if not entries:return
        cap=self.cash-self.flat*len(entries)
        if cap<=0:return
        scale=min(1.,cap/((1+self.rate)*fsum(v for _,v in entries)))
        for s,gross in entries:
            spend=gross*scale
            self.cash-=spend+self.charge(spend)
            self.positions[s]=self.positions.get(s,0.)+spend/p[s]
            self.buys+=1
        need(self.cash>=-EPS,'spent unsettled money')
        if abs(self.cash)<1.e-9:self.cash=0.
    def run_month(self,clock,w,final):
        need(len(clock)>=4,'incomplete')
        self.tally()
        minimum=float('inf');maximum=0.
        opening=self.last
        paid=0.
        for j,(_,p) in enumerate(clock):
            if j==0:
                sales=self.sell(p,w)
                buy_at=3 if sales or self.delay else 0
                self.delay=False
            if j==buy_at:self.buy(p,w)
            if j==len(clock)-1 and (self.pay or final):
                before=self.net_if_closed(p)
                self.delay=bool(self.sell(p,{}))
                need(abs(before-self.cash)<EPS and not self.positions,'exit reserve mismatch')
                if self.pay:
                    cents=max(0,floor((self.cash-INIT)*100+1.e-7))
                    paid=min(4000.,cents/100)
                    self.cash-=paid
                    self.total_paid+=paid
                    need(paid==0 or self.cash+EPS>=INIT,'payout exceeds surplus')
            net=self.net_if_closed(p)
            equity=net+self.total_paid
            need(net>=-EPS and isfinite(net),'unfunded')
            minimum=min(minimum,equity)
            maximum=max(maximum,equity)
            self.peak=max(self.peak,equity)
            self.drawdown=max(self.drawdown,1-equity/self.peak)
        self.last=net
        return dict(month=clock[0][0][:7],opening=opening,closing=net,paid=paid,net=net+paid-opening,
            turnover=self.turnover,fees=self.fees,buys=self.buys,sales=self.sales,closures=self.closures,
            drawdown=self.drawdown,daily_min=minimum,daily_max=maximum)
def run(spans,plans,key,cost,mode,start,length):
    bal=Balance(cost,mode)
    need(0<=start<start+length<=len(plans[key])<=len(spans),'test range')
    labels=dict(strategy=key,cost=cost,mode=mode)
    log=[]
    for k in range(start,start+length):
        data=bal.run_month(spans[k],plans[key][k],k==start+length-1)
        log.append(dict(**labels,**data))
    totals={k:sum(q[k]for q in log) for k in ('paid','net','turnover','fees','buys','sales','closures')}
    need(not bal.positions and abs(bal.cash+totals['paid']-INIT-totals['net'])<EPS,'capital reconciliation')
    out=dict(**labels,start=log[0]['month'],end=log[-1]['month'],months=length,cash=bal.cash,
             **totals,drawdown=bal.drawdown,loss_months=sum(r['net']<0 for r in log),
             goal_months=sum(r['net']>=4000 for r in log),full_payouts=sum(r['paid']==4000 for r in log))
    return out,log
