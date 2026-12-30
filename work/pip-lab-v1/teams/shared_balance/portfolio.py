"""PIP-59. Shared cash with a single immutable signal per category. Public archive replay."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from math import floor, fsum
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from freeze59 import HERE, LAB, record, require, seal, stamp

seal('plan')
sys.path.insert(0,str(HERE.parent/'extension_transfer'))
try:
    import transfer
finally:
    sys.path.pop(0)
prior = transfer.prior
START = prior.START
GROUPS = ('upper','next','solana')
PLANS = {'three':(GROUPS,3),'one':(GROUPS,1),'two':(GROUPS[:2],2),
         **{g:((g,),1) for g in GROUPS}}
ANCHORS = dict(upper='BTCUSDT',next='LINKUSDT',solana='SOLUSDC')
ORIGIN = prior.epoch('2025-02')
WINDOWS = {'full':('2025-02','2026-12'), 'early':('2025-02','2026-01'), 'late':('2026-01','2026-12')}
TABLES = ('cases','trades','renewals','admissions','events','months','sleeves','passive',
          'signals','comparisons')
DEST = HERE/'results'


def mark(i):
    return ORIGIN+i*3600


def month(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m')


def bounds(window):
    return tuple((prior.epoch(m)-ORIGIN)//3600 for m in WINDOWS[window])


class Feed:
    def __init__(self,data,offset):
        self.data = data
        self.offset = offset
        self.indices = {s:j for j,s in enumerate(data.symbols)}
        require(data.mark(offset)==ORIGIN and offset>=168, 'origin')

    def signal(self,i):
        known,ranks = self.data.reviews[i+self.offset]
        return len(known), self.data.symbols[ranks[0]] if len(known)>=4 and ranks else ''

    def price(self,symbol,i,field=0):
        return self.data.price(self.indices[symbol], i+self.offset, field)


def market(stack):
    feeds = {}
    for group in ('upper','next'):
        with (LAB/'sectors'/(group+'.csv')).open('r',encoding='ascii',newline='') as f:
            x = transfer.History(group,f)
        feeds[group] = Feed(x,transfer.index(ORIGIN))
    sol = prior.History('solana')
    stack.callback(sol.buf.close)
    feeds['solana'] = Feed(sol,sol.index('2025-02'))
    return feeds


@dataclass
class Position:
    symbol: str
    stake: int
    price: float
    entry: int
    due: int
    extensions: int = 0
    vote: dict | None = None


def review_position(p,i,b,known,leader,cash,group):
    why = ('quorum' if known<4 else 'none' if not leader else 'changed' if leader!=p.symbol
           else 'boundary' if p.due+96>=b else 'same')
    require(p.vote is None and p.due==i+1,'renewal hour')
    p.vote = dict(group=group,entry=mark(p.entry),symbol=p.symbol,stake=p.stake,decision=mark(i),
                  latest_bar=mark(i-1),due=mark(p.due),leader=leader,observed=known,reason=why,
                  approved=int(why=='same'),effective=0,disposition='pending',cash=cash)
    return p.vote


def attempt(leader, known, occupied, late, bases, limit, available, fee):
    if known<4:
        return 'no_quorum',0
    if not leader:
        return 'no_pick',0
    if occupied:
        return 'busy',0
    if late:
        return 'too_late',0
    if leader[:-4] in bases:
        return 'duplicate',0
    if len(bases)>=limit:
        return 'full',0
    stake = prior.ticket(available,fee)
    return ('committed',stake) if stake else ('too_small',0)


def overlap(events):
    """Sweep by entry. A stop during the entry hour has no measured elapsed duration."""
    pairs = losses = 0
    active = []
    for t in sorted(events,key=lambda x:x['entry']):
        active = [u for u in active if u['exit']>t['entry']]
        if t['entry']==t['exit']:
            continue
        for u in active:
            require(t['group']!=u['group'] and t['symbol'][:-4]!=u['symbol'][:-4], 'co-held base')
            pairs += 1
            losses += t['net']<0 and u['net']<0
            t['overlap'] = u['overlap'] = 1
        active.append(t)
    return sum(x['overlap'] for x in events),pairs,losses


def sale_metrics(trades,net):
    overlapping,pairs,both = overlap(trades)
    hours,days = defaultdict(set),defaultdict(set)
    assets,months = Counter(),Counter()
    disjoint,last = 0,-1
    for t in trades:
        s = t['exit']
        if t['net']<0:
            hours[s].add(t['group'])
            days[s//86400].add(t['group'])
        assets[t['symbol'][:-4]] += t['net']
        months[month(s)] += t['net']
        if t['decision']-168*3600>last:
            disjoint += 1
            last = s
    best = lambda seq:max([0,*seq])
    loss = lambda seq:sum(len(v)>=2 for v in seq.values())
    subtract = lambda seq:net-best(seq) if net is not None else None
    return dict(overlap_sales=overlapping, overlap_pairs=pairs,both_lost_pairs=both,
                sync_hours=loss(hours),sync_days=loss(days),sale_hours=len({t['exit'] for t in trades}),
                sale_days=len({t['exit']//86400 for t in trades}),sale_months=len(months),
                disjoint=disjoint,stake_hours=sum(t['stake']*t['duration'] for t in trades),
                without_sale=subtract(t['net'] for t in trades),without_month=subtract(months.values()),
                without_asset=subtract(assets.values()),losing_months=sum(v<0 for v in months.values()))


def simulate(feeds,plan,a,b,case,mode='active'):
    """Read grid, reserve, open committed positions, mark, then credit same-hour sales together."""
    groups,limit = PLANS[plan]
    fee = case[1]
    active = mode=='active'
    require(mode in ('active','first','anchor') and a%6==b%6==0 and 0<=a<b, 'design')
    cash = min_cash = settled = peak = START
    draw = 0
    current, reserved = {},{}
    orders, votes, trades, events, assets = [],[],[],[],[]
    c = Counter()
    missing, absent = None,''
    totals = {g:Counter() for g in groups}
    opening_shares = []
    peak_time = None
    peak_share = 0.
    for i in range(a,b):
        before = cash
        buys, sales = [],[]
        if i%6==0 and (active or (mode=='first' and len(current)<limit)
                       or (mode=='anchor' and i==a)):
            require(not reserved, 'expired reservations')
            bases = {p.symbol[:-4] for p in current.values()}
            available = cash
            for group in groups[:limit] if mode=='anchor' else groups:
                known,leader = (7,ANCHORS[group]) if mode=='anchor' else feeds[group].signal(i)
                c['reviews'] += 1
                totals[group]['reviews'] += 1
                totals[group]['missing_histories'] += 7-known
                if active and group in current and current[group].due==i+1:
                    votes.append(review_position(current[group],i,b,known,leader,cash,group))
                reason,size = attempt(leader,known,group in current,mode!='anchor' and i+97>=b,
                                      bases,limit,available,fee)
                c[reason] += 1
                totals[group][reason] += 1
                if reason in ('no_quorum','no_pick','busy','too_late'):
                    continue
                order = dict(group=group,decision=mark(i),entry=mark(i+1),symbol=leader,
                             occupied=len(bases),available=available,stake=size,reason=reason,
                             disposition='pending' if size else 'skipped',liquid_at_entry=None)
                orders.append(order)
                if size:
                    require(size+2*fee<=min(available//10,820000),'reservation limit')
                    available -= size+fee
                    bases.add(leader[:-4])
                    reserved[group] = order
        if reserved and i%6==1:
            for group,order in reserved.items():
                name,size = order['symbol'],order['stake']
                price = feeds[group].price(name,i)
                order['liquid_at_entry'] = cash
                require(order['entry']==mark(i) and group not in current, 'pending time')
                if price<=0:
                    outcome = 'missed_entry'
                elif size>prior.ticket(cash,fee):
                    outcome = 'unaffordable'
                else:
                    require(name[:-4] not in {p.symbol[:-4] for p in current.values()}
                            and len(current)<limit and size+2*fee<=min(820000,cash//10),'admission')
                    cash -= size+fee
                    min_cash = min(cash,min_cash)
                    c['paid'] += size+fee
                    totals[group]['paid'] += size+fee
                    current[group] = Position(name,size,price,i,i+96 if active else b-1)
                    buys.append(group)
                    assets.append(name)
                    outcome = 'entries'
                c[outcome] += 1
                totals[group][outcome] += 1
                order['disposition'] = outcome
            reserved.clear()
        require(cash>=0 and len(current)<=limit, 'liquidity')
        opens = {g:feeds[g].price(current[g].symbol,i) for g in groups if g in current}
        debit = before-cash
        cash_after_buys = cash
        gross = None
        if any(q<=0 for q in opens.values()):
            missing = mark(i)
            absent = '|'.join(current[g].symbol for g,q in opens.items() if q<=0)
            for p in current.values():
                if p.vote:
                    p.vote['disposition'] = 'halt_gap'
            for order in reserved.values():
                order['disposition'] = 'halt_gap'
            c['cancelled'] += len(reserved)
            reserved.clear()
        else:
            gross = sum(floor(current[g].stake*(q/current[g].price)) for g,q in opens.items())
            principal = sum(p.stake for p in current.values())
            c['peak_principal'] = max(c['peak_principal'],principal)
            c['hours_'+str(len(current))] += 1
            c['above_10'] += 10*gross>gross+cash
            c['above_20'] += 5*gross>gross+cash
            share = gross/(gross+cash)
            opening_shares.append(share)
            if share>peak_share:
                peak_share,peak_time = share,mark(i)
            for group,q in opens.items():
                p = current[group]
                renewed = False
                if active and i==p.due:
                    v = p.vote
                    require(v and v['due']==mark(i), 'decision for expiry')
                    if v['approved']:
                        v['effective'] = 1
                        v['disposition'] = 'continued'
                        renewed = True
                        p.extensions += 1
                        p.due += 96
                        totals[group]['extensions'] += 1
                    else:
                        v['disposition'] = 'sold'
                    p.vote = None
                if i==p.due:
                    ratio,why = q/p.price,'time'
                elif active and feeds[group].price(p.symbol,i,2)<=.85*p.price:
                    ratio,why = min(.85,q/p.price),'stop'
                    c['worse_gaps'] += q<.85*p.price
                    c['stops'] += 1
                    if renewed:
                        v['disposition'] = 'stop_at_due'
                    if p.vote:
                        p.vote['disposition'] = 'stop_before_due'
                else:
                    continue
                value = prior.proceeds(p.stake,ratio,case)
                sales.append(dict(group=group,decision=mark(p.entry-1),symbol=p.symbol,
                                  entry=mark(p.entry),exit=mark(i),reason=why,stake=p.stake,
                                  ratio=round(ratio,12),**value,cash=None,duration=i-p.entry,
                                  extensions=p.extensions,overlap=0))
            if sales:
                cash += sum(s['received'] for s in sales)
                min_cash = min(min_cash,cash)
                settled += sum(s['net'] for s in sales)
                peak = max(peak,settled)
                draw = max(draw,peak-settled)
                for s in sales:
                    s['cash'] = cash
                    group = s['group']
                    del current[group]
                    totals[group]['sales'] += 1
                    for k in ('received','raw','net','friction'):
                        totals[group][k] += s[k]
                trades.extend(sales)
        if buys or sales or missing:
            events.append(dict(utc=mark(i),before=before,bought='|'.join(buys),debit=debit,
                               after_buys=cash_after_buys,gross_open=gross,
                               sold='|'.join(t['group'] for t in sales),credit=cash-cash_after_buys,
                               after=cash,settled=settled,held='|'.join(current[g].symbol for g in groups
                               if g in current),missing=absent))
        if missing:
            break
    require(not reserved and bool(current)==bool(missing),'unresolved state')
    require(all(r['disposition']!='pending' for r in orders+votes),'unfinished decision')
    require(c['reviews']==sum(c[k] for k in ('no_quorum','no_pick','busy','too_late','duplicate',
            'full','too_small','committed')),'signal coverage')
    require(c['committed']==sum(c[k] for k in ('entries','missed_entry','unaffordable','cancelled')),
            'pending coverage')
    require(c['entries']==len(current)+len(trades),'sales count')
    open_paid = sum(p.stake+fee for p in current.values())
    received = sum(t['received'] for t in trades)
    require(START-c['paid']+received==cash==settled-open_paid,'shared cash')
    require(c['paid']==open_paid+sum(t['paid'] for t in trades),'cost basis')
    complete = missing is None and (active or len(trades)==limit)
    net = settled-START if complete else None
    common = dict(entries=len(assets),sales=len(trades),net=net,cash=cash,paid=c['paid'],
                  received=received,unpriced_at=missing,terminal_cash=cash if complete else None)
    if not active:
        return dict(**common,assets='|'.join(assets),missing=absent,open_paid=open_paid,
                    unfilled=limit-len(assets),stakes='|'.join(str(o['stake']) for o in orders
                    if o['disposition']=='entries'),entry_times='|'.join(str(o['entry']) for o in orders
                    if o['disposition']=='entries'))
    differences = sale_metrics(trades,net)
    hard = ('reviews','no_quorum','no_pick','busy','too_late','duplicate','full','too_small','committed',
            'missed_entry','unaffordable','cancelled','stops','worse_gaps','hours_0','hours_1',
            'hours_2','hours_3','above_10','above_20','peak_principal')
    stats = dict(**common,wins=sum(t['net']>0 for t in trades),closed_net=settled-START,
                 raw=sum(t['raw'] for t in trades),friction=sum(t['friction'] for t in trades),draw=draw,
                 **{k:c[k] for k in hard},renewal_reviews=len(votes),approvals=sum(v['approved'] for v in votes),
                 extensions=sum(v['effective'] for v in votes),extended_sales=sum(t['extensions']>0 for t in trades),
                 open_positions=len(current),open_paid=open_paid,missing=absent,
                 open_symbols='|'.join(p.symbol for p in current.values()),
                 close_100=trades[99]['exit'] if len(trades)>=100 else None,**differences,
                 min_cash=min_cash,peak_share=round(peak_share,10),peak_time=peak_time,
                 mean_share=round(fsum(opening_shares)/len(opening_shares),10) if opening_shares else None,
                 multiple_buys=sum('|' in e['bought'] for e in events),
                 multiple_sales=sum('|' in e['sold'] for e in events),
                 buy_and_sale=sum(bool(e['bought'] and e['sold']) for e in events),
                 signals=c['reviews']-c['no_quorum']-c['no_pick'])
    require(stats['raw']-stats['friction']==stats['closed_net'],'friction')
    require(stats['extensions']==sum(t['extensions'] for t in trades)
            +sum(p.extensions for p in current.values()),'continuations')
    months = monthly(trades,a,b,missing)
    sleeves = [dict(group=g,**{name:d[name] for name in ('reviews','missing_histories','no_quorum',
               'no_pick','busy','too_late','duplicate','full','too_small','committed','entries',
               'missed_entry','sales','extensions','paid','received','net','raw','friction')},
               open_paid=current[g].stake+fee if g in current else 0) for g,d in totals.items()]
    require(sum(m['closed_net'] for m in months)==sum(s['net'] for s in sleeves)==stats['closed_net'],
            'calendar and categories')
    return dict(cases=[stats],trades=trades,renewals=votes,admissions=orders,events=events,
                months=months,sleeves=sleeves)


def monthly(trades,a,b,missing):
    periods = {}
    for i in range(a,b,24):
        label = month(mark(i))
        periods.setdefault(label,Counter())
    for t in trades:
        book = periods[month(t['exit'])]
        book['sales'] += 1
        book['closed_net'] += t['net']
        book[t['group']] += t['net']
    rows = []
    for label,p in periods.items():
        known = missing is None or label<month(missing)
        rows.append(dict(month=label,complete=known,sales=p['sales'],closed_net=p['closed_net'],
                         net=p['closed_net'] if known else None,**{g:p[g] if known else None for g in GROUPS}))
    return rows


def match_original(feed,a,b,case,run):
    """Every standalone account must reproduce the PIP-45 one-position control exactly."""
    ref,rows,votes,_ = prior.replay(feed.data,feed.offset+a,feed.offset+b,'renew',case)
    stats = run['cases'][0]
    keys = ('sales','wins','net','closed_net','cash','draw','unpriced_at','reviews','no_quorum',
            'no_pick','busy','too_late','too_small','missed_entry','stops','worse_gaps','received',
            'raw','friction','renewal_reviews','approvals','extensions','extended_sales','close_100',
            'without_sale','without_month','without_asset','disjoint')
    for k in keys:
        require(ref[k]==stats[k],'single account '+k)
    require(stats['paid']==ref['paid']+stats['open_paid'],'single total paid')
    for old,new in zip(rows,run['trades'],strict=True):
        require(all(old[k]==new[k] for k in set(old)&set(new)), 'single sales')
    for old,new in zip(votes,run['renewals'],strict=True):
        for k in old:
            if k=='disposition' and new[k]=='halt_gap':
                require(old[k] in ('missing_review_hour','missing_due'),'single renewal gap')
            else:
                require(old[k]==new[k],'single renewal '+k)
    return len(rows),len(votes)


def efficient(main,control):
    if None in (main['net'],control['net']) or min(main['stake_hours'],control['stake_hours'])==0:
        return None
    return main['net']*control['stake_hours']>control['net']*main['stake_hours']


def assess(window,paths,passives):
    gt = prior.above
    primary = paths['three','standard']
    n = primary['net']
    enough = primary['sales']>=100
    peers = {p:paths[p,'standard']['net'] for p in PLANS if p!='three'}
    stress,haircut,lower = [paths['three',s]['net'] for s in ('stress','sale15','lower')]
    first,anchor = [passives['three','standard',ref]['net'] for ref in ('first','anchor')]
    missing = sum(x['net'] is None for x in paths.values())
    missing_passive = sum(x['net'] is None for x in passives.values())
    checks = dict(active_complete=missing==0,passive_complete=missing_passive==0,
                  count_met=window!='full' or enough,beat_cash=gt(n),beat_first=gt(n,first),
                  beat_anchor=gt(n,anchor),**{'beat_'+p:gt(n,v) for p,v in peers.items()},
                  stress_positive=gt(stress),sale15_positive=gt(haircut),
                  drop_sale=gt(primary['without_sale']),drop_month=gt(primary['without_month']),
                  drop_asset=gt(primary['without_asset']),
                  **{'efficiency_'+p:efficient(primary,paths[p,'standard']) for p in ('one','two')})
    return dict(window=window,net=n,sales=primary['sales'],at_least_100=enough,
                first_net=first,anchor_net=anchor,stress_net=stress,sale15_net=haircut,lower_net=lower,
                **{p+'_net':v for p,v in peers.items()},unpriced_active=missing,
                unpriced_passive=missing_passive,**checks,
                failures='|'.join(k for k,v in checks.items() if v is False),
                unknown='|'.join(k for k,v in checks.items() if v is None),passes=all(checks.values()))


def calculate(feeds,out):
    a,b = bounds('full')
    for i in range(a,b,6):
        for g in GROUPS:
            known,sym = feeds[g].signal(i)
            out['signals'].add(dict(group=g,decision=mark(i),first_bar=mark(i-168),last_bar=mark(i-1),
                                    observed=known,leader=sym))
    controls = Counter()
    verdicts = {}
    for window in WINDOWS:
        paths,holds = {},{}
        a,b = bounds(window)
        for plan in PLANS:
            for scenario,case in prior.COSTS.items():
                key = dict(plan=plan,window=window,scenario=scenario)
                run = simulate(feeds,plan,a,b,case)
                paths[plan,scenario] = run['cases'][0]
                if plan in GROUPS:
                    sales,votes = match_original(feeds[plan],a,b,case,run)
                    controls['paths'] += 1
                    controls['sales'] += sales
                    controls['renewals'] += votes
                for table,data in run.items():
                    for row in data:
                        out[table].add(dict(**key,**row))
                for ref in ('anchor','first'):
                    result = simulate(feeds,plan,a,b,case,ref)
                    holds[plan,scenario,ref] = result
                    out['passive'].add(dict(**key,reference=ref,**result))
        summary = assess(window,paths,holds)
        out['comparisons'].add(summary)
        verdicts[window] = summary['passes']
    require(controls['paths']==36 and out['cases'].rows==72 and out['passive'].rows==144,'scope')
    return dict(original_controls=dict(controls),windows=verdicts,passed=all(verdicts.values()))


def generate(dest,create):
    code = seal()
    with ExitStack() as stack:
        feeds = market(stack)
        out = {name:transfer.Table(dest/(name+'.csv'),stack,create) for name in TABLES}
        result = calculate(feeds,out)
    require(code==seal(),'source verification')
    proof = dict(code=code,result=result,files={t.path.name:t.receipt() for t in out.values()})
    return record(dest/'receipt.json',proof,create)


def main():
    started = stamp()
    if DEST.exists():
        hash_value = generate(DEST,False)
    else:
        with TemporaryDirectory(dir=HERE,prefix='stage-') as tmp:
            stage = Path(tmp)/'new'
            stage.mkdir()
            hash_value = generate(stage,True)
            stage.rename(DEST)
    print(started,stamp(),hash_value)


if __name__=='__main__':
    main()
