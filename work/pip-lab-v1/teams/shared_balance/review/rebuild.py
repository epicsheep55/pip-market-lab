"""Independent, chronological shared-cash simulation. All state belongs to one account."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from itertools import combinations
from math import fsum
from observations import INITIAL, PRIORITY, RULES, TRACKS, closing, size, require, utc, tindex

ANCHOR = dict(upper='BTCUSDT',next='LINKUSDT',solana='SOLUSDC')

@dataclass
class Lot:
    group:str
    symbol:str
    start:int
    amount:int
    price:float
    renewals:int=0
    approve:bool=False

    @property
    def due(self):
        return self.start+96*(1+self.renewals)

    @property
    def base(self):
        return self.symbol[:-4]

def ranking(t, group, signal, slots, reserved, capacity, end, free, fee):
    n,sym=signal[t,group]
    if n<4: return 'no_quorum',0
    if not sym: return 'no_pick',0
    if group in slots: return 'busy',0
    if t+97>=end: return 'too_late',0
    in_use={p.base for p in slots.values()} | {pair[:-4] for _,pair,_ in reserved}
    if sym[:-4] in in_use: return 'duplicate',0
    if len(slots)+len(reserved)>=capacity: return 'full',0
    principal=size(free,fee)
    return ('commit',principal) if principal else ('too_small',0)


class Account:
    def __init__(self,tape,signal,plan,start,end,cost,method='active',cash=INITIAL):
        self.groups,self.limit=TRACKS[plan]
        self.start,self.end=start,end
        self.cost=cost
        self.fee=RULES[cost][1]
        self.market=tape
        self.signal=signal
        self.method=method
        self.balance=self.high=self.settled=self.opening=cash
        self.book={}
        self.max_draw=0
        self.pending=[]
        self.tally=Counter()
        self.orders=[]
        self.done=[]
        self.marks=[]
        self.scores=[]
        self.votes=[]
        self.gap=None
        self.gap_names=[]
        self.low_cash=cash
        self.path=[]
        self.first=[]

    def decide(self,t):
        if self.method=='anchor':
            if t==self.start:
                self.pending=[(g,ANCHOR[g],620000) for g in self.groups[:self.limit]]
            return
        for g in self.groups:
            n,sym=self.signal[t,g]
            available=self.balance-sum(amount+self.fee for _,_,amount in self.pending)
            reason,stake=ranking(t,g,self.signal,self.book,self.pending,self.limit,
                                 self.end,available,self.fee)
            self.tally[reason]+=1
            self.tally['missing_histories']+=7-n
            self.tally['signals']+=bool(sym)
            self.tally['reviews']+=1
            roll=''
            if g in self.book and self.method=='active':
                held=self.book[g]
                if held.due==t+1:
                    self.tally['renewal_reviews']+=1
                    if n<4: roll='quorum'
                    elif not sym: roll='none'
                    elif sym!=held.symbol: roll='changed'
                    elif t+97>=self.end: roll='boundary'
                    else: roll='same'
                    held.approve=roll=='same'
                    self.tally['approvals']+=held.approve
                    self.votes.append((t,g,held.symbol,roll,held.approve))
            if stake:
                self.pending.append((g,sym,stake))
            self.scores.append((t,g,n,sym,reason,stake,available,roll))

    def purchase(self,t):
        for g,sym,stake in self.pending:
            require(g not in self.book and len(self.book)<self.limit,'slot conflict')
            require(all(held.base!=sym[:-4] for held in self.book.values()),'duplicate base')
            price=self.market[sym][0][t]
            if not price:
                self.tally['missed_entry']+=1
                continue
            if stake>size(self.balance,self.fee):
                self.tally['recheck']+=1
                continue
            before=self.balance
            self.balance-=stake+self.fee
            self.low_cash=min(self.low_cash,self.balance)
            self.book[g]=Lot(g,sym,t,stake,price)
            self.orders.append((g,sym,t,stake,before,self.balance))
            self.first.append((g,sym,t,stake))
            self.tally['entries']+=1
            require(self.balance>=0,'overdraft')
        self.pending=[]

    def mark(self,t):
        values=[int(p.amount*(self.market[p.symbol][0][t]/p.price)) for p in self.book.values()]
        gross=sum(values)
        amount=sum(p.amount for p in self.book.values())
        self.marks.append((t,len(values),gross,self.balance,amount))
        self.tally['hours_seen']+=1
        self.tally['open_hours']+=bool(values)
        self.tally['position_hours']+=len(values)
        self.tally['multi_hours']+=len(values)>=2
        self.tally['all_three']+=len(values)==3
        self.tally['over10']+=gross*9>self.balance
        self.tally['over20']+=gross*4>self.balance
        self.tally['over30']+=gross*7>3*self.balance

    def price_exit(self,p,t):
        opening,low,_=self.market[p.symbol]
        if self.method!='active':
            if t==self.end-1:
                return 'time',opening[t]/p.price
            return None
        if t==p.due:
            if p.approve:
                p.renewals+=1
                self.tally['extensions']+=1
                p.approve=False
            else:
                return 'time',opening[t]/p.price
        if low[t]<=.85*p.price:
            self.tally['stops']+=1
            self.tally['worse_gaps']+=opening[t]<p.price*.85
            return 'stop',min(opening[t]/p.price,.85)
        return None

    def settle(self,t):
        packed=[]
        for g in self.groups:
            if g not in self.book: continue
            p=self.book[g]
            result=self.price_exit(p,t)
            if result:
                why,ratio=result
                packed.append(dict(group=g,symbol=p.symbol,base=p.base,entry=utc(p.start),
                                   decision=utc(p.start-1),exit=utc(t),reason=why,stake=p.amount,
                                   ratio=round(ratio,12),duration=t-p.start,extensions=p.renewals,
                                   **closing(p.amount,ratio,self.cost)))
        if packed:
            during=self.balance
            self.balance+=sum(x['received'] for x in packed)
            self.settled+=sum(x['net'] for x in packed)
            self.tally['batch_count']+=1
            self.tally['multi_sales']+=len(packed)>1
            self.high=max(self.high,self.settled)
            self.max_draw=max(self.max_draw,self.high-self.settled)
            for x in packed:
                del self.book[x['group']]
                x.update(cash=self.balance,settled=self.settled,sales_in_hour=len(packed),
                         pre_sale_cash=during)
            self.done.extend(packed)

    def run(self):
        for t in range(self.start,self.end):
            before=self.balance
            n=len(self.done)
            o=len(self.orders)
            if t%6==0:
                require(not self.pending,'unfilled previous')
                self.decide(t)
            elif self.pending:
                require(t%6==1,'entry timing')
                self.purchase(t)
            missing=[p.symbol for p in self.book.values() if not self.market[p.symbol][0][t]]
            if missing:
                self.gap=t
                self.gap_names=missing
                break
            self.mark(t)
            self.settle(t)
            if before!=self.balance or n!=len(self.done) or o!=len(self.orders):
                self.path.append((t,before,self.balance,self.settled,len(self.orders)-o,len(self.done)-n))
            require(self.balance==self.settled-sum(p.amount+self.fee for p in self.book.values()),
                    'cash and remaining principal')
        require(self.balance==self.opening+sum(q['received'] for q in self.done)
                -sum(q[3]+self.fee for q in self.orders),'ledger mismatch')
        require(len(self.book)+len(self.done)==len(self.orders),'position count')
        require(self.gap is not None or not self.book,'unsettled terminal')
        return self

    def valid(self):
        return self.gap is None and (self.method=='active' or len(self.orders)==self.limit)

    def profit(self):
        return self.balance-self.opening if self.valid() else None


def adjacent(sales):
    hits=set()
    losers=set()
    n=loss=0
    for (i,a),(j,b) in combinations(enumerate(sales),2):
        if max(a['entry'],b['entry'])>=min(a['exit'],b['exit']): continue
        require(a['group']!=b['group'] and a['base']!=b['base'],'self overlap')
        n+=1
        hits.update((i,j))
        if a['net']<0 and b['net']<0:
            losers.update((i,j))
            loss+=1
    for ix,t in enumerate(sales):
        t['overlap']=int(ix in hits)
    return dict(overlap_pairs=n,overlap_sales=len(hits),both_lost_pairs=loss,overlap_losers=len(losers))

def summary(ac):
    sales=ac.done
    by_date=defaultdict(set)
    by_hour=defaultdict(set)
    by_month,by_base,by_group=Counter(),Counter(),Counter()
    disjoint=0
    last=None
    for row in sales:
        t=row['exit']
        month=datetime.fromtimestamp(t,UTC).strftime('%Y-%m')
        if row['net']<0:
            by_hour[t].add(row['group'])
            by_date[t//86400].add(row['group'])
        by_month[month]+=row['net']
        by_base[row['base']]+=row['net']
        by_group[row['group']]+=row['net']
        if last is None or row['decision']-168*3600>last:
            disjoint+=1
            last=t
    residual=ac.profit()
    best=max(ac.marks,key=lambda m:m[2]/(m[2]+m[3]),default=(None,0,0,INITIAL,0))
    out=dict(sales=len(sales),wins=sum(r['net']>0 for r in sales),net=residual,
             closed_net=ac.settled-ac.opening,closed_paid=sum(r['paid'] for r in sales),
             open_paid=sum(p.amount+ac.fee for p in ac.book.values()),
             paid=sum(r[3]+ac.fee for r in ac.orders),cash=ac.balance,
             terminal_cash=ac.balance if ac.valid() else None,draw=ac.max_draw,
             min_cash=ac.low_cash,unpriced_at=utc(ac.gap),open_positions=len(ac.book),
             disjoint=disjoint,extended_sales=sum(r['extensions']>0 for r in sales),
             peak_exposure=best[2]/(best[2]+best[3]),peak_time=utc(best[0]),
             peak_value=best[2],peak_cash=best[3],peak_stake=max((m[4] for m in ac.marks),default=0),
             peak_count=max((m[1] for m in ac.marks),default=0),
             close_100=sales[99]['exit'] if len(sales)>=100 else None,
             sync_hours=sum(len(v)>=2 for v in by_hour.values()),
             sync_days=sum(len(v)>=2 for v in by_date.values()),
             sale_days=len(set(r['exit']//86400 for r in sales)),
             sale_hours=len(set(r['exit'] for r in sales)),
             sale_months=len(by_month),
             **adjacent(sales))
    for field in ('received','raw','friction','duration'):
        out[field]=sum(row[field] for row in sales)
    for x in ('reviews','missing_histories','signals','busy','no_quorum','no_pick','too_small',
              'too_late','duplicate','full','commit','missed_entry','recheck','entries',
              'renewal_reviews','approvals','extensions','stops','worse_gaps','hours_seen',
              'open_hours','position_hours','multi_hours','all_three','over10','over20','over30',
              'batch_count','multi_sales'):
        out[x]=ac.tally[x]
    for key,vals in [('sale',[r['net'] for r in sales]),('month',list(by_month.values())),
                     ('base',list(by_base.values())),('group',list(by_group.values()))]:
        highest=max([0]+vals)
        out['best_'+key]=highest
        out['without_'+key]=residual-highest if residual is not None else None
    occupancy=Counter(m[1] for m in ac.marks)
    for k in range(4): out['hours_'+str(k)] = occupancy[k]
    shares=[item[2]/(item[2]+item[3]) for item in ac.marks]
    sold=Counter(row['exit'] for row in sales)
    bought=Counter(item[2] for item in ac.orders)
    out.update(peak_share=round(max(shares),10) if shares else None,
               mean_share=round(fsum(shares)/len(shares),10) if shares else None,
               above_10=out['over10'],above_20=out['over20'],
               committed=out['commit'],unaffordable=out['recheck'],
               peak_principal=out['peak_stake'],
               stake_hours=sum(r['stake']*r['duration'] for r in sales),
               concurrent_buys=sum(n>1 for n in bought.values()),
               concurrent_sales=sum(n>1 for n in sold.values()),
               both_actions=len(set(sold)&{utc(t) for t in bought}),
               assets='|'.join(r[1] for r in ac.orders),
               stakes='|'.join(str(r[3]) for r in ac.orders),
               entry_times='|'.join(str(utc(r[2])) for r in ac.orders),
               unfilled=ac.limit-len(ac.orders),
               cancelled=len(ac.pending),
               missing='|'.join(ac.gap_names),
               open_symbols='|'.join(p.symbol for p in ac.book.values()),
               losing_months=sum(x<0 for x in by_month.values()),
               without_asset=out['without_base'])
    out.update(multiple_buys=out['concurrent_buys'],multiple_sales=out['concurrent_sales'],
               buy_and_sale=out['both_actions'])
    require(out['paid']==out['closed_paid']+out['open_paid'],'total paid')
    require(out['raw']-out['friction']==out['closed_net'],'gross vs net')
    require(sum(occupancy.values())==(ac.gap if ac.gap is not None else ac.end)-ac.start,
            'time decomposition')
    return out


def screen(active,passive,window):
    """Conservative all-results gate. Scaling cross-products use exact integer fractions."""
    p=active['three','standard']
    known=all(r['net'] is not None for r in list(active.values())+list(passive.values()))
    sales_ok=p['sales']>=100
    def better(x,y):
        return x>y if None not in (x,y) else None
    def efficiency(row):
        if row['net'] is None or not row['stake_hours']:
            return None
        return Fraction(row['net'],row['stake_hours'])
    gates=dict(all_known=known,count_gate=sales_ok or window!='full',cash=better(p['net'],0))
    for ref in ('first','anchor'):
        gates[ref]=better(p['net'],passive['three','standard',ref]['net'])
    for plan in ('one','two','upper','next','solana'):
        other=active[plan,'standard']
        gates[plan]=better(p['net'],other['net'])
        if plan in ('one','two'):
            gates['relative_'+plan]=better(efficiency(p),efficiency(other))
    for cost in ('stress','sale15'):
        gates[cost]=better(active['three',cost]['net'],0)
    for part in ('sale','month','base'):
        gates['without_'+part]=better(p['without_'+part],0)
    return dict(at_least_100=sales_ok,passes=all(gates.values()),**gates)
