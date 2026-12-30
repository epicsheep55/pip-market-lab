"""First-call-only daily ranking from archived public observations."""
from quiet import *
import csv
from collections import defaultdict
from fractions import Fraction
from dataclasses import dataclass
LOCK_S='0b028952142df4908f55d6517b5f0fdba73598d90baa4b34294056ecadb12cae'
DEST=ROOT/'synchrony'
def confirm():
    body=(ROOT/'synchrony-protocol.json').read_bytes()
    require(dig(body)==LOCK_S)
    for p,stamp in json.loads(body)['files'].items():require(dig((ROOT/p).read_bytes())==stamp,p)
    sealed()

@dataclass(frozen=True)
class Setup:
    day:int
    winner:str
    past:F
    count:int
    @property
    def eligible(self):return self.past>=F(1,50)
    @property
    def keep(self):return self.eligible and self.count<5
    @property
    def band(self):
        if not self.eligible:return 'below2'
        return ('2–3','3–5','5–10','10+')[sum(self.past>=F(j,100) for j in (3,5,10))]

@dataclass(frozen=True)
class Opportunity:
    choice:Setup
    purchase:int
    buy:int
    exit_hour:int
    sell:int
    kind:str
    peers:tuple

def evaluate(tape,day):
    j=day*24
    require(day>=0 and j+7<tape.length and len(tape.names)==6)
    keep={}
    for name in tape.names:
        c=[tape.bar(name,k)[2] for k in range(j-7,j)]
        require(len(c)==7 and all(type(x)is int and x>0 for x in c))
        keep[name]=F(c[-1],c[0])-1
    leader=min(keep,key=lambda k:(-keep[k],k))
    return Setup(day,leader,keep[leader],sum(v>=F(1,100)for v in keep.values()))
def price(tape,x):
    require(x.eligible)
    t=x.day*24
    op=t+1
    buy=tape.bar(x.winner,op)[0]
    stopped=next((k for k in range(op,t+7)if tape.bar(x.winner,k)[1]*100<=buy*85),None)
    when=stopped if stopped is not None else t+7
    px_i=1 if stopped is not None else 0
    end=when if stopped is None else when+1
    legs=tuple((s,tape.bar(s,op)[0],tape.bar(s,when)[px_i],tape.bar(s,when)[2 if px_i else 0])for s in tape.names)
    require(all(0<min(q,a,b)for s,q,a,b in legs))
    return Opportunity(x,op,buy,end,tape.bar(x.winner,when)[px_i],'low'if stopped is not None else'timer',legs)
def records(tape):
    require(tape.length%24==0)
    allc=[evaluate(tape,j)for j in range(tape.length//24)]
    chosen=[price(tape,x)for x in allc if x.eligible]
    return allc,chosen
def trade(q,op,rate,fee):
    gross=q*op.sell*rate.numerator//(op.buy*rate.denominator)
    return gross-fee-q
def six(q,op,rate,fee):
    sizes=split_amount(q,6)
    return tuple(sum(sizes[i]*r[idx]*rate.numerator//(r[1]*rate.denominator)-fee for i,r in enumerate(op.peers))-q for idx in (2,3))
def run(tape,ops,case,filtered=True,skip=None):
    days=tape.length//24
    require(days%2==0)
    changes=[0]*days
    trades=[];capital=OPENING
    rate=r.rate(case)
    out=0;last=-1;net_by_name=Counter()
    for op in ops:
        x=op.choice
        require(x.eligible and last<x.day<days)
        last=x.day
        if (filtered and not x.keep) or skip==x.winner:continue
        q,fee=allocation(capital,case)
        if q<=0:out+=1;continue
        require(q+(fee+1)//2<=capital//10 and q<=BUDGET)
        pnl=trade(q,op,rate,fee)
        capital+=pnl;changes[x.day]=pnl;net_by_name[x.winner]+=pnl
        trades.append(dict(day=x.day,start=tape.time(op.purchase),end=tape.time(op.exit_hour),asset=x.winner,past_pct=round(float(x.past*100),9),
               count=x.count,admitted=x.keep,reason=op.kind,entry_ticks=op.buy,exit_ticks=op.sell,
               amount=q,fixed=fee,profit=pnl,balance=capital))
    total=sum(changes)
    require(total==capital-OPENING==sum(z['profit'] for z in trades),'balance')
    wealth=peak=OPENING;dd=0;daily=[]
    for i,pnl in enumerate(changes):
        wealth+=pnl;peak=max(wealth,peak);dd=max(dd,peak-wealth)
        daily.append(dict(day=tape.time(i*24)[:10],net=pnl,wealth=wealth))
    profits=[t['profit']for t in trades]
    best=max(profits,default=None)
    top=min(net_by_name,key=lambda k:(-net_by_name[k],k))if net_by_name else None
    rep=dict(net=total,first=sum(changes[:days//2]),second=sum(changes[days//2:]),end=wealth,
        daily_max_drawdown=dd,sales=len(trades),wins=sum(v>0 for v in profits),low=sum(t['reason']=='low' for t in trades),
        subminimum=sum(t['amount']<420000 for t in trades),unfunded=out,best=best,without_best=total-best if best!=None else None,
        best_asset=top,without_top=total-net_by_name[top] if top else None,distinct=len(net_by_name),
        beyond_gas=max(len(trades)-89,0)if case=='sol_stress'else None)
    return rep,trades,daily
def matching(ops,case):
    buckets=defaultdict(list);constant=[];a=b=0
    q,fee=allocation(OPENING,case);rate=r.rate(case)
    for op in ops:
        x=op.choice
        v=trade(q,op,rate,fee)
        low,close=six(q,op,rate,fee)
        if x.keep:a+=low;b+=close
        buckets[x.band].append((x.keep,v))
        constant.append(dict(day=x.day,asset=x.winner,group=x.band,keep=x.keep,profit=v,amount=q,
                            six_low=low,six_close=close))
    full=sum(t['profit']for t in constant)
    kept=sum(t['profit']for t in constant if t['keep'])
    missed=sum(t['profit']for t in constant if not t['keep'])
    require(kept-full==-missed)
    exp=F(0);k=0;support=0
    bins=[]
    for band in ('2–3','3–5','5–10','10+'):
        seq=buckets[band];n=len(seq)
        n_in=sum(int(flag)for flag,pnl in seq)
        expectation=F(n_in*sum(v for flag,v in seq),n) if n else F(0)
        local=sum(v for flag,v in seq if flag)
        exp+=expectation;k+=n_in
        support+=int(0<n_in<n)
        bins.append(dict(group=band,considered=n,kept=n_in,skipped=n-n_in,contribution=local,
                         conditional_mean_total=round(float(expectation),8),gap=round(float(local-expectation),8)))
    uncond=F(k*full,len(ops)) if ops else F(0)
    summary=dict(considered=len(ops),kept=k,skipped=len(ops)-k,mixed_bands=support,constant=kept,
        constant_full=full,constant_missed=missed,same_count=round(float(uncond),8),
        stratified=round(float(exp),8),conditional_edge=round(float(kept-exp),8),
        basket_low=a,basket_close=b,worse_edge=kept-max(a,b))
    return summary,bins,constant

def run_panel(tape,ops,case):
    on,book_on,daily_on=run(tape,ops,case)
    off,book_off,daily_off=run(tape,ops,case,False)
    bids,bins,detail=matching(ops,case)
    omit=[]
    for symbol in tape.names:
        q,_,_=run(tape,ops,case,skip=symbol)
        omit.append(dict(excluded=symbol,**q))
        if symbol not in {t['asset']for t in book_on}:require(q==on)
    rejected=sum(t['profit']for t in book_off if not t['admitted'])
    benefit=on['net']-off['net']
    resized=benefit+rejected
    require(resized==on['net']-sum(t['profit']for t in book_off if t['admitted']))
    least=min(t['net']for t in omit)
    metrics=dict(**on,**bids,unfiltered=off['net'],rejected_dynamic=rejected,sizing_effect=resized,benefit=benefit,
        worst_omission=least,unfiltered_sales=off['sales'],unfiltered_wins=off['wins'])
    criteria=dict(coverage=on['sales']>=20 and bids['skipped']>=10,profit=on['net']>0,improvement=benefit>0,
        matched=bids['conditional_edge']>0 and bids['mixed_bands']>0,basket=bids['worse_edge']>0,halves=min(on['first'],on['second'])>0,
        concentration=(on['without_best']or 0)>0 and (on['without_top']or 0)>0 and least>0)
    metrics['checks']=[k for k,v in criteria.items()if not v]
    tables={'Bands':bins,'Fixed':detail,'Without':omit}
    for tag,data0,data1 in [('Accounts',[off],[on]),('Transactions',book_off,book_on),('Daily',daily_off,daily_on)]:
        tables[tag]=[dict(rule=label,**row) for label,series in [('all',data0),('filtered',data1)]for row in series]
    return metrics,tables

def study():
    confirm()
    tables=defaultdict(list);panel=[];info=[]
    for group,series,archive in sources():
        info.append({'family':group,'sources':len(archive),'digest':dig(compact(archive))})
        for key in [group,'same_'+group]:
            tape=project(series,*WINDOWS[key])
            all_days,eligible=records(tape)
            require(len(all_days)in (730,668,546))
            for x in all_days:
                tables['Choices'].append(dict(window=key,date=tape.time(24*x.day)[:10],day=x.day,winner=x.winner,
                   numerator=x.past.numerator,denominator=x.past.denominator,count=x.count,band=x.band,signal=x.eligible,keep=x.keep))
            for case in PANELS:
                metrics,items=run_panel(tape,eligible,case)
                panel.append(dict(window=key,case=case,**metrics))
                for name,rows in items.items():
                    for row in rows:tables[name].append(dict(window=key,case=case,**row))
            del tape
            print('verified',key,len(all_days),'days',flush=True)
        del series
    require(len(panel)==16 and len(tables['Accounts'])==32 and len(tables['Choices'])==2490)
    require(len(tables['Bands'])==64 and len(tables['Without'])==96)
    common=[x for x in panel if x['window'].startswith('same_')]
    gates=all(not x['checks']for x in common if x['case']in ('primary','fifty_bp'))
    stress=all(x['net']>0 and not x['beyond_gas']for x in common if x['case']=='sol_stress')
    data=dict(panel=panel,primary_pass=gates,adequate_stress=stress,sources=info,micro_units=True)
    files={name+'.csv':r.as_csv(rows)for name,rows in tables.items()}
    files['Summary.json']=compact(data)
    return data,files

if __name__=='__main__':
    lock=json.loads((ROOT/'synchrony-code.json').read_bytes())
    require(lock['protocol']==LOCK_S)
    for name,sha in lock['sources'].items():require(dig((ROOT/name).read_bytes())==sha)
    data,result=study()
    require(DEST.resolve()==DEST)
    DEST.mkdir(exist_ok=True)
    for name,body in result.items():write_once(DEST/name,body)
    print('research',data['primary_pass'],'adverse',data['adequate_stress'],dig(result['Summary.json']))
    for m in data['panel']:
        if m['case']=='primary':print(m['window'],m['kept'],m['skipped'],m['net'],m['unfiltered'],m['checks'])
