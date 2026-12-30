"""Freeze source, then produce or verify local deterministic PIP-245 evidence."""
import csv
import datetime as dt
import io
import json
import sys
from math import fsum
from model import Account, COSTS, EPS, HASH, HERE, LIMIT, START, TARGETS, digest, history, require, rows

def packs(obj):
    return (json.dumps(obj,sort_keys=True,allow_nan=False,indent=1)+'\n').encode()

def table(records):
    out=io.StringIO()
    w=csv.DictWriter(out,fieldnames=list(records[0]),lineterminator='\n')
    w.writeheader()
    w.writerows(records)
    return out.getvalue().encode('ascii')

def preserve(filename,blob):
    file=HERE/filename
    if not file.exists():
        with file.open('xb') as f:
            f.write(blob)
    require(file.read_bytes()==blob,'initial evidence differs '+filename)
    return digest(blob)

class Decline:
    def __init__(self):
        self.peak=START
        self.date='opening'
        self.worst=0.
        self.details={}
        self.duration=self.longest=0

    def add(self,day,amount):
        if amount>=self.peak:
            if self.details and not self.details['recovered']:
                self.details['recovered']=day
            self.peak,self.date,self.duration=amount,day,0
        else:
            self.duration+=1
            self.longest=max(self.duration,self.longest)
        self.end_gap=self.peak-amount
        d=self.end_gap/self.peak
        if d>self.worst:
            self.worst=d
            self.details=dict(peak=self.date,peak_value=self.peak,trough=day,
                              trough_value=amount,loss=self.end_gap,recovered='')
        return self.worst

    def result(self):
        return dict(**self.details,max_drawdown=self.worst,end_gap=self.end_gap,
                    sessions_underwater_at_end=self.duration,longest_underwater=self.longest)

def streak(values):
    best=run=0
    for b in values:
        run=run+1 if b else 0
        best=max(best,run)
    return best

def metrics(data):
    amount=fsum(m['paid'] for m in data)
    gain=fsum(m['gain'] for m in data)
    return dict(months=len(data),payment=amount,gain=gain,gap=LIMIT*len(data)-amount,
        full=sum(m['paid']==LIMIT for m in data),partial=sum(0<m['paid']<LIMIT for m in data),
        zero=sum(m['paid']==0 for m in data),gain_at_target=sum(m['gain']>=LIMIT for m in data),
        full_paid_in_loss=sum(m['paid']==LIMIT and m['gain']<0 for m in data),
        full_paid_below_gain_goal=sum(m['paid']==LIMIT and m['gain']<LIMIT for m in data),
        loss_months=sum(m['gain']<0 for m in data),
        consecutive=streak(m['paid']==LIMIT for m in data),
        adjacent_pairs=sum(a['paid']==b['paid']==LIMIT for a,b in zip(data,data[1:])),
        most_missed_in_a_row=streak(m['paid']<LIMIT for m in data),
        closing=data[-1]['closing'] if data else None)

def replay(blocks,blend,key):
    a=Account(key['cost'],key['mode'])
    nav,wealth=Decline(),Decline()
    journal,track=[],[]
    opening=START
    peak_gap=0.
    for month,days in blocks.items():
        if month<key['start']:
            continue
        weights=blend[month] if key['strategy']=='blend' else TARGETS[key['strategy']]
        record=a.month(days,weights,opening,track)
        for date,n,e,_ in track[-len(days):]:
            nav.add(date,n)
            wealth.add(date,e)
        record.update(drawdown=wealth.worst,balance_drawdown=nav.worst)
        peak_gap=max(peak_gap,a.distributed-max(0,a.realized))
        journal.append(dict(**key,**record))
        opening=record['closing']
    assert len(journal)==(126 if key['start']=='2016-01' else 66)
    eligible=[r for r in journal if r['eligible']]
    daily=[t for t in track if t[3]]
    breach=[d for d,n,e,b in daily if n<a.threshold-EPS]
    total=metrics(journal)
    require(abs(total['closing']+total['payment']-START-total['gain'])<EPS,'cash identity')
    require(abs(total['gain']-a.realized-journal[-1]['open_gain'])<EPS,'earned twice')
    require(abs(a.cash-START-fsum(t['cash_flow'] for t in a.orders)+a.distributed)<EPS,'settled ledger')
    worst=min(journal,key=lambda m:m['gain'])
    best=max(journal,key=lambda m:m['gain'])
    totals={k:fsum(m[k] for m in journal) for k in ['turnover','fees','slippage']}
    totals.update({k:sum(m[k] for m in journal) for k in ['buys','sales','closures']})
    end={k:journal[-1][k] for k in ['cash','realized','basis','reserve','open_gain','positions']}
    active_loss=Decline()
    if eligible:
        active_loss.peak=eligible[0]['opening']
        for date,n,e,b in daily:
            active_loss.add(date,n)
    outcome=dict(**key,all_months=total,active=metrics(eligible),initial_year=metrics(journal[:12]),
        trailing_year=metrics(journal[-12:]),after_2020=metrics([m for m in journal if m['month']>='2021-01']),
        low_month=worst['month'],loss=worst['gain'],high_month=best['month'],best=best['gain'],
        no_best_month_arithmetic=total['gain']-max(0,best['gain']),
        days=len(track),trigger=a.trigger,first_eligible=eligible[0]['month'] if eligible else '',
        first_payment=next((m['pay_date'] for m in eligible if m['paid']>0),''),
        first_full=next((m['pay_date'] for m in eligible if m['paid']==LIMIT),''),
        first_short=next((m['month'] for m in eligible if m['paid']<LIMIT),''),
        active_low=min((n for _,n,_,_ in daily), default=None),
        days_below_threshold=len(breach),first_breach=breach[0] if breach else '',
        active_decline=active_loss.result() if daily else None,
        wealth=wealth.result(),account=nav.result(),end=end,charged=totals,
        max_payout_above_positive_realized=peak_gap,
        end_payout_above_positive_realized=max(0.,total['payment']-max(0,a.realized)),
        under_initial_days=sum(n<START-EPS for _,n,_,_ in track),
        balance_below_initial_at_end=max(0.,START-total['closing']))
    p=days[-1][1]
    holdings=[dict(**key,symbol=s,market=q*p[s],basis=a.basis[s],estimated_exit=q*p[s]*a.S-a.f,
        open_gain=q*p[s]*a.S-a.f-a.basis[s]) for s,q in sorted(a.units.items())]
    return outcome,journal,[dict(**key,**order) for order in a.orders],holdings

def compare(journal):
    prior={(m['strategy'],m['cost'],m['month']):float(m['closing'])
           for m in rows('results/Months.csv') if m['mode']=='retain'}
    gaps=[abs(m['closing']-prior[m['strategy'],m['cost'],m['month']]) for m in journal
          if m['start']=='2016-01' and m['mode']=='retain' and m['cost']!='stress'
          and m['strategy']!='fixed_no_nvda']
    require(len(gaps)==1260 and max(gaps)<.01,'disagrees with earlier retained result')
    return dict(count=len(gaps),largest_dollar_difference=max(gaps))

def run(pin):
    blocks,blend=history()
    accounts=[]
    journal=[]
    trades=[]
    holdings=[]
    for start in ('2016-01','2021-01'):
        for strategy in TARGETS:
            for cost in COSTS:
                for mode in ('retain','immediate','delayed'):
                    entry,months,orders,end=replay(blocks,blend,dict(start=start,
                        strategy=strategy,cost=cost,mode=mode))
                    accounts.append(entry)
                    journal.extend(months)
                    trades.extend(orders)
                    holdings.extend(end)
    require((len(accounts),len(journal))==(108,10368),'coverage count')
    comparison=compare(journal)
    receipt=dict(source_lock=digest(pin),prior_retained=comparison,
        counts=dict(accounts=len(accounts),months=len(journal),orders=len(trades),
                    open_positions=len(holdings),missing_prices=0,real_trades=0),
        files={name:preserve(name,blob) for name,blob in
            [('Months.csv',table(journal)),('Orders.csv',table(trades)),
             ('Open.csv',table(holdings)),('Summary.json',packs(accounts))]})
    preserve('Receipt.json',packs(receipt))
    print(packs(receipt).decode())

if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'Python 3.12 -B required')
    source={name:digest((HERE/name).read_bytes()) for name in ('Plan.md','model.py','run.py','check.py')}
    require(source['Plan.md']=='841f8300884f0d04f87f1c973ad6e8b9fee2a2c125a7ed7dcdf43ef02f5d250e','protocol edited')
    if sys.argv[1:]==['freeze']:
        require(not any((HERE/n).exists() for n in ('Lock.json','Months.csv','Summary.json')),'prior lock')
        print(preserve('Lock.json',packs(dict(files=source,archive=HASH,utc=dt.datetime.now(dt.UTC).isoformat()))))
    else:
        pin=(HERE/'Lock.json').read_bytes()
        require(json.loads(pin)['files']==source and json.loads(pin)['archive']==HASH,'source changed')
        run(pin)
