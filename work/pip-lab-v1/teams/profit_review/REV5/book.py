"""Independent conservation and mark calculation for the second large spot replay."""
from proof import *

H=3600
START=epoch('2025-08-01T00Z')
STOP=epoch('2026-12-28T00Z')
TICK=range(START,STOP,H)
ISO={t:stamp(t)for t in range(START-H,STOP+H,H)}
MONTHS=tuple(sorted({ISO[t][:7]for t in TICK}))
CUT=[START]+[t+H for t in TICK if ISO[t][:7]!=ISO[t+H][:7]]+[STOP]
PERIODS={'year':(0,12),'following':(12,16),'sixteen':(0,16),'partial':(16,17),'all':(0,17)}
INITIAL=N(40000)
GOAL=N(4000)
FEE=N('.001')
SHARE=N('.0775')
BARS={}
RULE={}
def loadbars():
    for r in json.loads(raw(TEAMS/'spot_fit_213/kucoin_rules.json'))['items']:
        if r['quoteCurrency']=='USDT' and r['baseCurrency'] in SYMS:
            must(r['enableTrading'])
            RULE[r['baseCurrency']]={k:N(r[k])for k in ('baseIncrement','priceIncrement','baseMinSize','baseMaxSize','minFunds','quoteMinSize','quoteMaxSize')}
    must(len(RULE)==7)
    for s in SYMS:
        d={}
        for r in csv.DictReader(io.StringIO(raw(LAB/'venue_public'/(s+'.csv')).decode())):
            t=int(r['epoch'])
            must(t not in d)
            d[t]={k:N(v)for k,v in r.items()if k!='epoch'}
        must(tuple(d)==tuple(range(START-7*24*H,STOP,H)),s)
        BARS[s]=d
def round_tick(x,s,up):
    step=RULE[s]['priceIncrement']
    return (x/step).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)*step
def offer(allow,s,ref,a):
    p=round_tick(ref*(1+a),s,True)
    u=RULE[s]['baseIncrement']
    q=allow//(p*u*(1+FEE))*u
    g=p*q
    return p,q,g,g*(1+FEE)
def eligible(s,q,p):
    rule=RULE[s]
    return (rule['baseMinSize']<=q<=rule['baseMaxSize']and q%rule['baseIncrement']==0 and
            max(rule['minFunds'],rule['quoteMinSize'])<=q*p<=rule['quoteMaxSize'])
def order(s,e,a,allow):
    tape=BARS[s]
    price=tape[e]['open']
    buy,q,g,debit=offer(allow,s,price,a)
    stop=buy*N('.85')
    prior=tape[e-H]['turnover']
    must(eligible(s,q,buy) and eligible(s,q,round_tick(stop*(1-a),s,False)))
    end=next((t for t in range(e,e+24*H,H) if tape[t]['low']<=stop),e+24*H)
    force=end<e+24*H
    ref=min(tape[end]['open'],stop)if force else tape[end]['open']
    sale=round_tick(ref*(1-a),s,False)
    must(eligible(s,q,sale))
    proceeds=q*sale
    volume=tape[end-H]['turnover']
    credit=proceeds*(1-FEE)
    fees=(g+proceeds)*FEE
    move=q*(ref-price)
    penalty=q*(ref+price)*a
    residue=move-credit+debit-fees-penalty
    must(residue>=0)
    return dict(D=e-H,decision_utc=ISO[e-H],entry_utc=ISO[e],exit_utc=ISO[end],symbol=s,E=e,buy=buy,quantity=q,budget=allow,debit=debit,raw_buy=price,
                prior_turnover=prior,exit=end,reason='stop' if force else 'time',raw_exit=ref,sell=sale,credit=credit,net=credit-debit,fees=fees,
                move=move,adjustment=penalty,rounding=residue,exit_turnover=volume,over=100*proceeds>volume,combined_over=100*(proceeds+g*(e==end))>volume,
                gap=force and ref<stop)
def draw(a):
    mx=a[0];dist=ratio=N(0)
    for v in a:
        mx=max(mx,v)
        dist=max(dist,mx-v)
        ratio=max(ratio,(mx-v)/mx)
    return mx,dist,ratio
def passive(slots,a,idx,record):
    tape=BARS['SOL']
    principal=N(slots)*3100
    p,q,g,d=offer(principal,'SOL',tape[START+H]['open'],a)
    t=CUT[idx]-H
    s=round_tick(tape[t]['open']*(1-a),'SOL',False)
    c=s*q*(1-FEE)
    breach=s*q*100>tape[t-H]['turnover']
    must(g*100<=tape[START]['turnover'])
    p0,q0,g0,d0=offer(principal,'SOL',tape[START-H]['close'],a)
    must(g0*100<=tape[START-H]['turnover'])
    check('passive',record,dict(buy=p,sell=s,qty=q,debit=d,credit=c,net=c-d,over=breach,qualified=not breach))
    return c-d,not breach
def omit(orders,months,idx,a,kind,row):
    group=orders if kind=='trade' else months
    best=max(group,key=lambda x:x['net'])
    key='D'if kind=='trade' else 'month'
    skip=best[key]
    collateral=INITIAL
    accepted=[]
    removed=[]
    rejected=0
    for x in sorted(orders,key=lambda r:r['D']):
        if (x['D']if kind=='trade' else x['exit_utc'][:7])==skip:
            removed.append(x)
            continue
        d=x['D'];e=d+H;s=x['symbol']
        def size(t):
            return cents((collateral+sum(u['net']for u in accepted if u['exit']<t))*SHARE)
        p,q,g,cost=offer(size(d),s,BARS[s][d-H]['close'],a)
        y=order(s,e,a,min(size(d),size(e)))
        if g*100>BARS[s][d-H]['turnover'] or y['buy']*y['quantity']*100>BARS[s][d]['turnover']:
            rejected+=1;continue
        accepted.append(y)
    value=sum(u['net']for u in accepted)
    stats=dict(omitted=skip,removed_trades=len(removed),removed_net=sum(u['net']for u in removed),
               net=value,kept=len(accepted),rejected=rejected,unresolved='',over=sum(u['over']for u in accepted),meets=value>=GOAL*idx)
    check('omission',row,stats,(idx,kind))
    return stats
def simulate(case,adm,rows,months,summary,passive_cache,omissions,by_asset):
    slots,level,mode=case.split('/')
    slots=int(slots)
    a=N(level)/10000
    trigger=unique(adm,'D')
    must(len(trigger)==len(TICK)//6)
    entries=unique(rows,'D')
    must({d for d,v in trigger.items()if v['status']=='accepted'}==set(entries))
    must(tuple(r['month'] for r in months)==MONTHS)
    settled=cash=INITIAL
    cumulative=N(0)
    active=[];orders=[];pacing=[];ref=[]
    totals=[INITIAL];marks=[INITIAL]
    sizes=[];rejected=[]
    allows={}
    worst_flag=None
    fees_prior=N(0)
    for t in TICK:
        date=ISO[t]
        phase=(t-START)//H%6
        if phase==0:
            row=trigger[(str(t),)]
            ceiling=cents(settled*SHARE)
            check('review',row,dict(hour=date,settled=settled,cash=cash,open_count=len(active),initial_cap=ceiling),date)
            name=row['symbol']
            if row['status']in('close_turnover','accepted','open_turnover'):
                bar=BARS[name][t-H]
                p,q,g,cost=offer(ceiling,name,bar['close'],a)
                check('proposal',row,dict(D_price=p,D_quantity=q,D_debit=cost,D_budget=ceiling,D_gross=g,D_turnover=bar['turnover']),date)
                must((100*g>bar['turnover'])==(row['status']=='close_turnover'),date,'close')
                must(name not in {z['symbol'] for z in active} and len(active)<slots and cash>=ceiling)
                if row['status']=='close_turnover':rejected.append((t,'close'))
                else:allows[t+H]=ceiling
        elif t in allows:
            row=trigger[(str(t-H),)]
            name=row['symbol'];bar=BARS[name][t]
            cap=min(cents(settled*SHARE),allows[t])
            p,q,g,cost=offer(cap,name,bar['open'],a)
            vol=BARS[name][t-H]['turnover']
            check('entry',row,dict(E_price=p,E_quantity=q,E_debit=cost,E_budget=cap,E_gross=g,E_turnover=vol),date)
            if 100*g>vol:
                must(row['status']=='open_turnover');rejected.append((t-H,'open'))
            else:
                must(row['status']=='accepted')
                x=order(name,t,a,cap)
                check('sale',entries[(str(t-H),)],x,date)
                cash-=x['debit']
                must(cash>=0)
                active.append(x)
                must(len(active)<=slots and len({r['symbol'] for r in active})==len(active))
        sizes.append(len(active))
        due=[x for x in active if x['exit']==t]
        if worst_flag is None:
            flags=[x for x in due if x['over']or x['combined_over']]
            if flags:
                flag=flags[0]
                worst_flag=dict(strict_earliest_block=date,strict_earliest_asset=flag['symbol'],strict_earliest_gross=flag['quantity']*flag['sell'],
                                strict_earliest_limit=flag['exit_turnover']/100,strict_prior_net=settled+cumulative-INITIAL)
        for x in due:
            settled+=x['net'];cash+=x['credit']
            active.remove(x);orders.append(x)
        open_debits=sum((x['debit'] for x in active),N(0))
        must(cash+open_debits==settled)
        value=cash+sum(round_tick(BARS[x['symbol']][t]['close']*(1-a),x['symbol'],False)*x['quantity']*(1-FEE)for x in active)
        totals.append(settled+cumulative);marks.append(value+cumulative)
        if t+H in CUT:
            m=len(ref)
            complete=m<16
            paid=cents(max(0,min(cash,settled-INITIAL,GOAL)))if mode=='pay' and complete else N(0)
            cumulative+=paid;cash-=paid;settled-=paid
            closed=[x for x in orders if x['exit']>=CUT[m]]
            values=dict(month=MONTHS[m],settled=settled,cash=cash,net=sum(x['net']for x in closed),paid=paid,
                sales=len(closed),stops=sum(x['reason']=='stop'for x in closed),open_debits=open_debits,open_count=len(active),marked=value-paid,
                complete=complete,wins=sum(x['net']>0 for x in closed),fees=sum(x['fees']for x in closed),over=sum(x['over']for x in closed))
            check('monthly',months[m],values,(case,MONTHS[m]))
            ref.append(values)
    must(not active and len(orders)==len(rows))
    result={}
    for tag,(i,j)in PERIODS.items():
        key=(case,tag)
        r=summary[key]
        mm=ref[i:j];full=[m for m in mm if m['complete']]
        f=len(full)
        ss=[x for x in orders if CUT[i]<=x['exit']<CUT[j]]
        first=ref[i-1]['settled']if i else INITIAL
        firstcash=ref[i-1]['cash']if i else INITIAL
        credited=total(ss,'net')
        payout=total(mm,'paid')
        target=GOAL*f if f==len(mm)else None
        slots_per_symbol={s:sum(x['net'] for x in ss if x['symbol']==s)for s in SYMS}
        for s,z in slots_per_symbol.items():check('asset',by_asset[(case,tag,s)],dict(net=z))
        largest=max((s for s,v in slots_per_symbol.items() if v>0),key=slots_per_symbol.get,default=None)
        trade=max(ss,key=lambda x:x['net'])
        before=CUT[i];until=CUT[j]
        aa=(before-START)//H;bb=(until-START)//H
        pk,dd,df=draw(totals[aa:bb+1]);mk,md,mf=draw(marks[aa:bb+1])
        hold,ok=passive_cache[(slots,level,j)]
        if i:
            opening,status=passive_cache[(slots,level,i)]
            hold-=opening;ok=ok and status
        best=max(full,key=lambda m:m['net'])if full else None
        worst=min(full,key=lambda m:m['net'])if full else None
        close=mm[-1]
        out=dict(slots=slots,mode=mode,adverse_bp=int(level),period=tag,from_utc=ISO[before],until_utc_exclusive=ISO[until],full_months=f,start_settled=first,
            settled=first+credited-payout,free_cash=close['cash'],cash_delta=close['cash']-firstcash,open_debits=close['open_debits'],
            open_positions=close['open_count'],marked=close['marked'],net=credited,paid=payout,retained=credited-payout,target=target,
            average=credited/f if target else None,goal_difference=credited-target if target else None,
            monthly_difference=credited/f-GOAL if target else None,cash_baseline_gain=0,sol_net=hold,sol_qualified=ok,
            sales=len(ss),wins=sum(x['net']>0 for x in ss),stops=sum(x['reason']=='stop'for x in ss),gap_stops=sum(x['gap']for x in ss),
            trading_cost=total(ss,'move')-credited,gross=total(ss,'move'),taker=total(ss,'fees'),adverse=total(ss,'adjustment'),rounding=total(ss,'rounding'),
            closed_debits=total(ss,'debit'),low_debit=min(x['debit']for x in ss),high_debit=max(x['debit']for x in ss),gain_months=sum(m['net']>0 for m in full),
            loss_months=sum(m['net']<0 for m in full),goal_months=sum(m['net']>=GOAL for m in full),full_payouts=sum(m['paid']==GOAL for m in full),
            positive_payouts=sum(m['paid']>0 for m in full),unpaid=target-payout if target else None,peak=pk,settled_dd=dd,settled_dd_fraction=df,marked_peak=mk,
            marked_dd=md,marked_dd_fraction=mf,missing_marks=0,best_symbol=largest,best_symbol_net=slots_per_symbol.get(largest),
            net_less_symbol=credited-slots_per_symbol.get(largest,0),best_trade=trade['net'],best_trade_asset=trade['symbol'],best_trade_exit=trade['exit_utc'],
            best_month=best and best['month'],best_month_net=best and best['net'],worst_month=worst and worst['month'],worst_month_net=worst and worst['net'],
            peak_positions=max(sizes[aa:bb]),denied_close=sum(before<=t<until and s=='close'for t,s in rejected),
            denied_open=sum(before<=t<until and s=='open'for t,s in rejected),exit_over=sum(x['over']for x in ss),
            combined_over=sum(x['combined_over']for x in ss),**(worst_flag or {}))
        check('account',r,out,key)
        must(first+credited-payout==close['settled'])
        out['assets']=slots_per_symbol
        out['paid_average']=payout/f if target else None
        if tag in ('year','sixteen')and mode=='retain':
            eligible_orders=[x for x in ss]
            out['omit']={kind:omit(eligible_orders,mm,j,a,kind,omissions[(case,str(j)+'/'+kind)])for kind in ('trade','month')}
        result[tag]=out
    return dict(months=ref,periods=result)
def score():
    loadbars()
    rows={k:read('income_retest/ledger/'+k+'USD')for k in SRC['income_retest/ledger'].replace('USD','').split()}
    keys={f'{s}/{a}/{m}'for s,a,m in product((1,3),(0,10,40),('pay','retain'))}
    adm=by(rows['Admission'],'case');sales=by(rows['Sales'],'case');monthly=by(rows['Monthly'],'case')
    must(set(adm)==set(sales)==set(monthly)==keys)
    summaries=unique(rows['Accounts'],'case','period');omitrows=unique(rows['Omissions'],'case','test')
    sol=unique(rows['Passive'],'slots','bp','endpoint');symbols=unique(rows['Concentration'],'case','period','symbol')
    must((len(summaries),len(omitrows),len(sol),len(symbols))==(60,24,18,420))
    alt={(s,str(a),k):passive(s,N(a)/10000,k,sol[(str(s),str(a),ISO[CUT[k]])])for s,a,k in product((1,3),(0,10,40),(12,16,17))}
    return {case:simulate(case,adm[case],sales[case],monthly[case],summaries,alt,omitrows,symbols)for case in sorted(keys)}
