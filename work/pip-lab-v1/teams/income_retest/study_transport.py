"""Compute hypothetical account windows and export USD records."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from model import *
import csv

def passive(books,rules,slots,bp,end):
    bank=INITIAL*ALLOC*slots
    s='SOL'
    meta=dict(unavailable=None,qualified=False,net=None,over=None)
    b=books[s]
    if any(t not in b for t in range(START-H,end,H)):
        return {**meta,'unavailable':'missing'}
    close=buy_test(b[START-H].c,b[START-H].t,rules[s],bp,bank)
    opn=buy_test(b[START+H].o,b[START].t,rules[s],bp,bank)
    gate=close['fail'] or opn['fail']
    if gate and gate!='turnover':
        return {**meta,'unavailable':gate}
    if opn['fail'] and opn['fail']!='turnover':
        return {**meta,'unavailable':opn['fail']}
    px=adjust(b[end-H].o,rules[s],bp)
    q=opn['quantity']
    if leg(rules[s],px,q): return {**meta,'unavailable':'sell'}
    over=q*px*100>b[end-2*H].t
    credit=q*px*(1-FEE)
    return dict(end=utc(end),qualified=not gate and not over,unavailable=gate or ('sale_turnover' if over else None),
                over=over,buy=opn['price'],sell=px,qty=q,debit=opn['debit'],credit=credit,net=credit-opn['debit'],
                close_gate=close['fail'],open_gate=opn['fail'])

def strongest(sales):
    best_sales=[s for s in sales if s['net']>0]
    sale=max(best_sales,key=lambda s:s['net'],default=None)
    months=Counter()
    for s in sales: months[month(s['exit'])]+=s['net']
    chosen=max((m for m in sorted(months) if months[m]>0),key=months.get,default=None)
    return [sale['D'] if sale else None,chosen]
def omissions(books,spec,slots,bp,sales):
    answer={}
    for length,end in [(12,YR),(16,PRIOR)]:
        subset=[s for s in sales if s['exit']<end]
        for label,choice in zip(('trade','month'),strongest(subset)):
            key=f'{length}/{label}'
            keep={}
            omitted=[]
            for s in subset:
                v=s['D'] if label=='trade' else month(s['exit'])
                if v==choice: omitted.append(s)
                else: keep[s['D']]=s['symbol']
            rerun=replay(books,spec,None,slots,bp,'retain',end=end,fixed=keep)
            net=sum((s['net'] for s in rerun['sales']),ZERO) if not rerun['unresolved'] else None
            answer[key]=dict(omitted=choice,removed_trades=len(omitted),removed_net=sum((s['net'] for s in omitted),ZERO),net=net,
                             kept=len(rerun['sales']),rejected=len(keep)-len(rerun['sales']),unresolved=rerun['unresolved'],
                             over=sum(s['over'] for s in rerun['sales']),meets=net is not None and net>=length*TARGET)
    return answer

def summarize(a,passives,label,start,end,length):
    pts=[x for x in a['points'] if start<=x[0]<end]
    if not pts or pts[-1][0]<end-H:
        return dict(period=label,unresolved=a['unresolved'],net=None)
    prev=a['points'][(start-START)//H-1] if start>START else (None,INITIAL,INITIAL,INITIAL,INITIAL,INITIAL,ZERO,0)
    t,x,mark,cash,settled,total_mark,cum_pay,n=pts[-1]
    sales=[s for s in a['sales'] if start<=s['exit']<end]
    scans=Counter(s['status'] for s in a['scans'] if start<=s['D']<end)
    months=[m for m in a['months'] if month(start)<=m['month']<=month(end-H) and m['complete']]
    assert len(months)==length or (label=='all' and len(months)==16)
    paid=cum_pay-prev[6]
    net=x-prev[1]
    assert sum((s['net'] for s in sales),ZERO)==net
    assert settled-prev[4]==net-paid
    gross=sum((s['move'] for s in sales),ZERO)
    fees=sum((s['fees'] for s in sales),ZERO)
    adverse=sum((s['adjustment'] for s in sales),ZERO)
    ticks=sum((s['rounding'] for s in sales),ZERO)
    assert gross-fees-adverse-ticks==net
    dd=risk([(e[0],e[1]) for e in pts],start,prev[1])
    mv=risk([(e[0],e[2]) for e in pts if e[2] is not None],start,prev[2] or prev[1])
    agg={s:sum((k['net'] for k in sales if k['symbol']==s),ZERO) for s in SYMS}
    best=max((s for s in SYMS if agg[s]>0),key=agg.get,default=None)
    largest=max((s for s in sales if s['net']>0),key=lambda s:s['net'],default={})
    win=max(months,key=lambda m:m['net'],default={})
    loss=min(months,key=lambda m:m['net'],default={})
    violations=[s for s in sales if s['over']]
    earlier=[s for s in a['sales'] if s['over'] and s['exit']<end]
    exit_limit=earlier[0] if earlier else None
    sol=passives[end]
    prior=passives.get(start,{'net':ZERO,'qualified':True})
    passive_change=sol['net']-prior['net'] if sol['net'] is not None and prior['net'] is not None else None
    dollars=sum((s['debit'] for s in sales),ZERO)
    debits=[s['debit'] for s in sales]
    return dict(period=label,from_utc=utc(start),until_utc_exclusive=utc(end),full_months=len(months),start_settled=prev[4],
                settled=settled,free_cash=cash,cash_delta=cash-prev[3],open_debits=settled-cash,open_positions=n,marked=total_mark,
                net=net,paid=paid,retained=settled-prev[4],target=length*TARGET if length else None,
                average=net/length if length else None,goal_difference=net-length*TARGET if length else None,monthly_difference=net/length-TARGET if length else None,
                cash_baseline_gain=0,sol_net=passive_change,sol_qualified=prior['qualified'] and sol['qualified'],
                sales=len(sales),wins=sum(s['net']>0 for s in sales),stops=sum(s['reason']=='stop' for s in sales),gap_stops=sum(s['gap'] for s in sales),
                trading_cost=fees+adverse+ticks,gross=gross,taker=fees,adverse=adverse,rounding=ticks,closed_debits=dollars,low_debit=min(debits,default=None),high_debit=max(debits,default=None),
                gain_months=sum(m['net']>0 for m in months),loss_months=sum(m['net']<0 for m in months),goal_months=sum(m['net']>=TARGET for m in months),
                full_payouts=sum(m['paid']==TARGET for m in months),positive_payouts=sum(m['paid']>0 for m in months),unpaid=length*TARGET-paid if length else None,
                peak=dd['peak'],peak_at=dd['peak_hour'],settled_dd=dd['drawdown'],settled_dd_fraction=dd['drawdown_fraction'],marked_peak=mv['peak'],marked_peak_at=mv['peak_hour'],
                marked_dd=mv['drawdown'],marked_dd_fraction=mv['drawdown_fraction'],missing_marks=sum(e[2] is None for e in pts),
                best_symbol=best,best_symbol_net=agg.get(best),net_less_symbol=net-agg.get(best,ZERO),
                best_trade=largest.get('net'),best_trade_asset=largest.get('symbol'),best_trade_exit=utc(largest['exit']) if largest else None,
                best_month=win.get('month'),best_month_net=win.get('net'),worst_month=loss.get('month'),worst_month_net=loss.get('net'),
                peak_positions=max(x[-1] for x in pts),denied_close=scans['close_turnover'],denied_open=scans['open_turnover'],
                exit_over=len(violations),combined_over=sum(s['combined_over'] for s in sales),
                strict_earliest_block=utc(exit_limit['exit']) if exit_limit else None,strict_earliest_asset=exit_limit['symbol'] if exit_limit else None,
                strict_earliest_gross=exit_limit['sell']*exit_limit['quantity'] if exit_limit else None,
                strict_earliest_limit=exit_limit['exit_turnover']/100 if exit_limit else None,
                strict_prior_net=sum((s['net'] for s in a['sales'] if s['exit']<exit_limit['exit']),ZERO) if exit_limit else None,
                assets=agg,settled_path=dd,marked_path=mv,reviews=dict(scans))

def table(path,rows):
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w',encoding='utf8',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=keys,lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def export(books,meta,dest):
    spec=rules()
    pick=Picker(books)
    detail={}
    groups={f:[] for f in ['AccountsUSD','MonthlyUSD','SalesUSD','AdmissionUSD','OmissionsUSD','PassiveUSD','ConcentrationUSD','RiskUSD']}
    for slots in (1,3):
        for bp in (10,0,40):
            passive_results={e:passive(books,spec,slots,bp,e) for e in [YR,PRIOR,END]}
            for e,result in passive_results.items():
                groups['PassiveUSD'].append(dict(slots=slots,bp=bp,endpoint=utc(e),**result))
            for mode in ('retain','pay'):
                key=f'{slots}/{bp}/{mode}'
                a=replay(books,spec,pick,slots,bp,mode)
                tags=dict(case=key,slots=slots,adverse_bp=bp,mode=mode)
                periods=[summarize(a,passive_results,*args) for args in PERIODS]
                for r in periods:
                    groups['AccountsUSD'].append({**tags,**{k:v for k,v in r.items() if not isinstance(v,dict)}})
                    if r.get('net') is None: continue
                    for sym,net in r['assets'].items():
                        groups['ConcentrationUSD'].append({**tags,'period':r['period'],'symbol':sym,'net':net})
                    for path in ('settled_path','marked_path'):
                        groups['RiskUSD'].append({**tags,'period':r['period'],'type':path,**r[path]})
                for s in a['sales']:
                    groups['SalesUSD'].append({**tags,'decision_utc':utc(s['D']),'entry_utc':utc(s['E']),'exit_utc':utc(s['exit']),**s})
                for m in a['months']:
                    groups['MonthlyUSD'].append({**tags,**m})
                for scan in a['scans']: groups['AdmissionUSD'].append({**tags,**scan})
                no_best=omissions(books,spec,slots,bp,a['sales']) if mode=='retain' and not a['unresolved'] else {}
                for k,row in no_best.items():
                    groups['OmissionsUSD'].append({**tags,'test':k,**row})
                result={k:v for k,v in a.items() if k not in ('points','scans','sales','months')}
                result['sales']=[[s[k] for k in ('D','symbol','E','exit','reason','quantity','buy','sell','debit','credit','net','over')] for s in a['sales']]
                result['months']=[[m[k] for k in ('month','settled','cash','net','paid','sales','stops')] for m in a['months']]
                result['periods']=periods
                result['settled_dd']=periods[-1].get('settled_dd')
                result['marked_dd']=periods[-1].get('marked_dd')
                result['no_best']={k:[r['omitted'],r['net'],r['kept']] for k,r in no_best.items()}
                result['passive']=[[e,p['net'],p['over']] for e,p in passive_results.items()]
                detail[key]=result
                print(key,len(a['sales']),'sales',a['unresolved'] or 'complete',periods[0].get('net'),flush=True)
    dest.mkdir(exist_ok=False)
    for name,rows in groups.items(): table(dest/(name+'.csv'),rows)
    for name,values in [('Results',detail),('Coverage',meta)]:
        (dest/(name+'.json')).write_text(json.dumps(values,indent=1,default=str)+'\n',encoding='ascii')
    receipt={p.name:digest(p) for p in sorted(dest.iterdir())}
    (dest/'Receipt.json').write_text(json.dumps(dict(utc=datetime.now(UTC).isoformat(),sha256=receipt),indent=2)+'\n',encoding='ascii')

if __name__=='__main__':
    pins('Transport.json')
    pins('Freeze.json')
    released=pins('Source.json')
    for s in SYMS: assert '../../venue_public/'+s+'.csv' in released['sha256']
    books,meta=load()
    export(books,meta,ROOT/(sys.argv[1] if len(sys.argv)>1 else 'ledger'))
