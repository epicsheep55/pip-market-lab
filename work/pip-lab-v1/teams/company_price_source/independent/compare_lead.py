"""Compare every field of all nine PIP-297 baseline tables with an independent decimal calculation."""
from pathlib import Path
import csv, json, sys, itertools
from decimal import Decimal as D
H=Path(__file__).resolve().parent
BASE=H.parent
sys.path.insert(0,str(H))
import replay as c
MONEY=[];PCT=[];N=0
def compare(left,right,keys,percent,money):
    global N
    def rows(data):
        t={tuple(str(r[k]) for k in keys):r for r in data}
        c.must(len(t)==len(data),'duplicate')
        return t
    a=rows(left);b=rows(right)
    c.must(a.keys()==b.keys(),'keys '+str(a.keys()^b.keys()))
    for k,r in a.items():
        s=b[k]
        c.must(r.keys()==s.keys(),'fields '+str(r.keys()^s.keys()))
        for field in r:
            N+=1
            if field in money:
                MONEY.append(abs(D(r[field])-D(s[field])))
                c.must(MONEY[-1]<D('1e-5'),'dollars '+field)
            elif field in percent:
                PCT.append(abs(D(r[field])-D(s[field])))
                c.must(PCT[-1]<D('1e-6'),'percentage '+field)
            else:c.must(str(r[field])==str(s[field]),'discrete '+field)

def independent_positions(table,slots,cost,start):
    # Use units, lot cash flows and only the reset calendar, no daily dollar ledger.
    fee=c.CHARGES[cost]
    cash=D(40000)
    lots={}; done=[]; old=[]; weights=[]; scope=dict(start=start,cost=cost)
    dates=list(table)
    def proceeds(q,d,s):return q*table[d][s]*(1-fee)-1
    def sell(s,d,q):
        nonlocal cash
        value=proceeds(q,d,s)
        cash+=value; lots[s]['n']-=q;lots[s]['net']+=value
        if not lots[s]['n']:
            x=lots.pop(s)
            done.append(dict(**scope,ticker=s,entered=x['entry'],exited=d,net=x['net']))
    for year in range(int(start[:4]),2027):
        first=start if year==int(start[:4]) else str(year)+'-01'
        sessions=[d for d in dates if d.startswith(first)]
        prior=dates[dates.index(sessions[0])-1]
        names=[r['ticker'] for r in slots if r['year']==str(year)]
        value={s:v['n']*table[prior][s] for s,v in lots.items()}
        sale_limit=(cash+sum(value.values()))/5
        any_sale=False
        for s,v in value.items():
            if s not in names: order=lots[s]['n']
            elif v>=sale_limit+25:order=(v-sale_limit)/table[prior][s]
            else:continue
            if year==2026:
                prev=proceeds(order,prior,s);actual=proceeds(order,sessions[0],s)
                old.append(dict(**scope,ticker=s,date=sessions[0],previous_net=prev,net=actual,change=actual-prev))
            sell(s,sessions[0],order)
            any_sale=True
        checkpoint,entry=(sessions[2],sessions[3]) if any_sale else (prior,sessions[0])
        held={s:x['n']*table[checkpoint][s] for s,x in lots.items()}
        limit=(cash+sum(held.values()))/5
        demand={s:limit-held.get(s,0) for s in names if limit-held.get(s,0)>=25}
        factor=min(D(1),(cash-len(demand))/(1+fee)/sum(demand.values()))
        for s,gap in demand.items():
            qty=gap*factor/table[entry][s]
            bill=qty*table[entry][s]*(1+fee)+1
            cash-=bill
            x=lots.setdefault(s,dict(entry=entry,n=D(0),net=D(0)))
            x['n']+=qty;x['net']-=bill
    end=dates[-1]
    gross=sum(lots[s]['n']*table[end][s] for s in lots)
    for s,v in list(lots.items()):
        q=v['n']; received=proceeds(q,end,s)
        weights.append(dict(**scope,ticker=s,entered=v['entry'],exited=end,spent=-v['net'],received=received,
                            profit=v['net']+received,exit_weight_pct=q*table[end][s]*100/gross))
        sell(s,end,q)
    return done,old,weights,cash

def main():
    audit=json.loads(c.use(BASE/'Audit.json','3ec0310ebbc3c6f21feb5526ad4ea6ca3c1e8af3e2f4aa34a92db6c1c97a3e4c').read_bytes())
    for p,sha in audit['inputs'].items(): c.use(c.L/p,sha)
    c.use(H/'compare_lead.py')
    lead={}
    for p,sha in audit['outputs'].items():
        with c.use(BASE/p,sha).open(encoding='utf-8-sig',newline='') as f:lead[p]=list(csv.DictReader(f))
    stock,table=c.read()
    slots,book,meta=c.qualify(stock,table,c.loadreported()['Signals'])
    rows=[];boundary=[];events=[];large=[];hist={};days=list(table)
    for r in slots:
        yr=int(r['year']);s=r['ticker']
        rows.append(dict(selection=yr,rank=r['rank'],ticker=s,signal_start=r['signal_from'],signal_end=r['signal_to'],
            prior_pct=r['prior']*100,end=r['end'],forward_pct=r['forward']*100,fresh=r['day1'],
            fresh_gross_pct=r['day1_to_end']*100,fourth=r['day4'],fourth_gross_pct=r['day4_to_end']*100,
            was_held=s in book.get(str(yr-1),[])))
        if r['rank']==5:
            boundary.append(dict(selection=yr,eligible=r['eligible'],fifth=s,fifth_pct=r['prior']*100,
                           sixth=r['sixth'],sixth_pct=r['sixth_return']*100,gap_pp=(r['prior']-r['sixth_return'])*100))
        hist[s,yr-1]=r['prior']
        hist[s,yr]=r['forward']
    for (s,yr),ret in hist.items():
        if yr<2026 and (ret>1 or ret<D('-0.4')):large.append(dict(ticker=s,year=yr,change_pct=ret*100))
    for r in meta['moves_ge_25pct']:
        d=r['date'];s=r['ticker']
        events.append(dict(ticker=s,date=d,previous=days[days.index(d)-1],change_pct=100*r['change'],
                           selected_prior=s in book.get(str(int(d[:4])+1),[]),selected_forward=s in book.get(d[:4],[])))
    compare(rows,lead['Slots.csv'],['selection','rank'],['prior_pct','forward_pct','fresh_gross_pct','fourth_gross_pct'],[])
    compare(boundary,lead['Boundary.csv'],['selection'],['fifth_pct','sixth_pct','gap_pp'],[])
    compare(large,lead['LargeYears.csv'],['ticker','year'],['change_pct'],[])
    compare(events,lead['Events.csv'],['ticker','date'],['change_pct'],[])
    summary=dict(slots=len(rows),unique_symbol_periods=len(hist),distinct_issuers=len(set(s for s,y in hist)),
                 daily_intervals=meta['unique_daily_changes'],absolute_25pct_or_more=len(events),outlier_full_years=len(large))
    c.must(summary==audit['summary'],'summary')
    accounts=json.loads(c.use(H/'Bridges.json','962777f446c2a09c754317ac4dc34a6e2b1bbd71b7592f826ab09a9415c9ceb6').read_bytes())
    closed=[]; old=[]; weights=[]; bridges=[]; thresholds=[]
    for cost,v in accounts.items():
        for start,b in v['bridges'].items():
            if start=='delay_only':continue
            scope=dict(start=start,cost=cost)
            history,outgoing,final,cash=independent_positions(table,slots,cost,start)
            closed+=history;old+=outgoing;weights+=final
            c.must(abs(cash-D(b['end']))<D('1e-20'),'independent shares')
            chip=sum(r['profit'] for r in final if r['ticker'] in ('MU','INTC'))
            terminal=sum(r['exit_weight_pct'] for r in final if r['ticker'] in ('MU','INTC'))
            prior=D(b['baseline'])
            bridges.append(dict(**scope,december_or_cash=prior,after_jan2_sales=b['after_old_sales'],
                 outgoing_change=b['old_exit_movement'],incoming_net=b['new_net'],final_cash=cash,
                 six_month_gain=cash-prior,gain_from_start=cash-40000,chips_net=chip,
                 chips_of_six_month_net_pct=100*chip/(cash-prior),chips_of_whole_net_pct=100*chip/(cash-40000),
                 chips_terminal_weight_pct=terminal))
            if start=='2025-03':
                for names in ['+'.join(book['2026']),'MU+INTC','MU','INTC']:
                    chosen=names.split('+')
                    change=sum(r['received']+1 for r in final if r['ticker'] in chosen)
                    thresholds.append(dict(**scope,names=names,baseline=cash,headroom=cash-104000,
                         break_even_drop_pct=(cash-104000)*100/change,down_2pct=cash-change/50,down_3pct=cash-change*3/100))
    keys=['start','cost','ticker']
    compare(closed,lead['Closed.csv'],keys+['entered'],[],['net'])
    compare(old,lead['Outgoing.csv'],keys,[],['previous_net','net','change'])
    compare(weights,lead['Holdings2026.csv'],keys,['exit_weight_pct'],['spent','received','profit'])
    compare(thresholds,lead['Threshold.csv'],['start','cost','names'],['break_even_drop_pct'],['baseline','headroom','down_2pct','down_3pct'])
    compare(bridges,lead['Bridge.csv'],['start','cost'],
            ['chips_of_six_month_net_pct','chips_of_whole_net_pct','chips_terminal_weight_pct'],
            ['december_or_cash','after_jan2_sales','outgoing_change','incoming_net','final_cash','six_month_gain','gain_from_start','chips_net'])
    result=dict(total_fields=N,discrete=N-len(PCT)-len(MONEY),dollars=len(MONEY),max_dollar_error=max(MONEY),
                percentages=len(PCT),max_pp_error=max(PCT),summary=summary,
                rows={k:len(r) for k,r in lead.items()},hash_inputs=c.USED)
    print({k:v for k,v in result.items() if k!='hash_inputs'})
    print(c.emit('Matched.json',result))
if __name__=='__main__':main()
