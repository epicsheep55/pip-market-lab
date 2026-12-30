"""Earlier calendars and the related small tests remain separate."""
from proof import *
import book,math

def groupkey(r,names):return '/'.join(r[k]for k in names.split())
def loadouts(path,names):
    rows=read(path)
    result=defaultdict(list)
    for r in rows:result[groupkey(r,names)].append(r)
    return result
def moving():
    sales=loadouts('moving_size/Sales','case rate')
    months=loadouts('moving_size/MonthlyUSD','case rate')
    recap=unique(read('moving_size/AccountsUSD'),'case','rate','months')
    results={}
    for key,items in sales.items():
        case,rate=key.split('/')
        cash=settled=N(40000)
        for i,month in enumerate(months[key],1):
            start=settled
            sub=[x for x in items if stamp(int(x['sale']))[:7]==month['utc_month']]
            purchases=[x for x in items if stamp(int(x['entry']))[:7]==month['utc_month']]
            net=total(sub,'net')/1000000
            spent=total(purchases,'debit')/1000000
            recovered=total(sub,'credit')/1000000
            must(all(N(x['credit'])-N(x['debit'])==N(x['net'])for x in sub))
            cash+=recovered-spent;settled+=net
            check('moving month',month,dict(opening_usd=start,purchases=len(purchases),sales=len(sub),net_usd=net,
                  settled_close_usd=settled,cash_close_usd=cash,open_debit_usd=settled-cash,spent_usd=spent,
                  recovered_usd=recovered,reached_4000=net>=4000,reached_10000=net>=10000),key)
            if i in (12,16):
                allm=months[key][:i]
                allx=[x for x in items if stamp(int(x['sale']))[:7]<=month['utc_month']]
                rr=recap[case,rate,str(i)]
                result=dict(net_usd=settled-40000,end_usd=settled,gross_usd=total(allx,'gross')/1000000,
                    best_sale_usd=max(N(x['net'])for x in allx)/1000000,sales=len(allx),positive_sales=sum(N(x['net'])>0 for x in allx),
                    positive_months=sum(N(m['net_usd'])>0 for m in allm),negative_months=sum(N(m['net_usd'])<0 for m in allm),
                    months_reaching_4000=sum(N(m['net_usd'])>=4000 for m in allm),months_reaching_10000=sum(N(m['net_usd'])>=10000 for m in allm))
                check('moving total',rr,result,key)
                result.update(average=result['net_usd']/i,goal=4000*i,shortfall=4000*i-result['net_usd'],monthly=[x['net_usd']for x in allm])
                results[f'{key}/{i}']=result
    must(len(results)==12)
    return results
def bounds():
    cols='calendar cost share mode policy'
    rr=unique(read('income_bound/Summary'),*cols.split(),'window')
    decisions=loadouts('income_bound/Decisions',cols)
    months=loadouts('income_bound/Months',cols)
    results={}
    for key,items in decisions.items():
        a,b,c,d,e=key.split('/')
        balance=N(40000)
        for x in items:
            actual=N(x['potential'])>0 or e=='all'
            must(bool(int(x['kept']))==actual)
            check('bound row',x,dict(opening=balance,net=N(x['credit'])-N(x['debit']),closing=balance+N(x['net'])),key,N('1e-8'))
            balance=N(x['closing'])
        for m in months[key]:
            aa=[x for x in items if x['kept']=='1' and x['sale'][:7]==m['month']]
            net=total(aa,'net')
            check('bound month',m,dict(net=net,sales=len(aa),closing=N(m['opening'])+net,gained_4000=int(net>=4000)),key,N('1e-8'))
        for tag,i,j in [('year',0,12),('next4',12,16),('full',0,16)]:
            mm=months[key][i:j]
            aa=[x for x in items if mm[0]['month']<=x['sale'][:7]<=mm[-1]['month']]
            kk=[x for x in aa if x['kept']=='1']
            start=N(mm[0]['opening']);end=N(mm[-1]['closing'])
            net=end-start
            best=max(mm,key=lambda m:N(m['net']));worst=min(mm,key=lambda m:N(m['net']))
            hits=sum(N(m['net'])>=4000 for m in mm)
            data=dict(start=start,end=end,net=net,average_month=net/(j-i),goal_net=(j-i)*4000,goal_end=start+(j-i)*4000,
                      shortfall=(j-i)*4000-net,best=best['month'],best_net=N(best['net']),worst=worst['month'],worst_net=N(worst['net']),
                      hits=hits,available=len(aa),sales=len(kk),skips=len(aa)-len(kk),at_least_100=int(len(kk)>=100))
            check('bound total',rr[a,b,c,d,e,tag],data,key,N('1e-8'))
            results[key+'/'+tag]=data
    must(len(results)==96)
    return results
def older():
    chosen=unique(read('net_hold/Accounts'),'window','costs','rule')
    orders=loadouts('net_hold/Sales','window costs rule')
    months=loadouts('net_hold/Monthly','window costs rule')
    ex=json.loads(raw(TEAMS/'net_hold/Exclusions.json'))
    results={}
    for bp,r,f in ((10,'lower',310),(20,'standard',3100),(50,'stress',6200)):
        for method in ('baseline','persist'):
            key='continuous/'+r+'/'+method
            trades=orders[key]
            recap=chosen['continuous',r,method]
            bal=8000000;gross=0
            for x in trades:
                p=int(N(x['principal_usd'])*1000000)
                price=float(x['price_ratio'])
                gross+=math.floor(p*price)-p
                debit=p+f
                gain=int(N(x['net_usd'])*1000000)
                must(gain+debit==math.floor(p*((10000-bp)/10000)**2*price)-f,'price charges',key)
                bal+=gain
                check('net hold trades',x,dict(debit_usd=N(debit)/1000000,credit_usd=N(debit+gain)/1000000,settled_usd=N(bal)/1000000))
            mm=months[key]
            must(len(mm)==16 and total(mm,'net_usd')==N(bal)/1000000-8)
            rec=dict(end_usd=N(bal)/1000000,net_usd=N(bal)/1000000-8,gross_usd=N(gross)/1000000,fixed_usd=N(len(trades)*2*f)/1000000,
                     proportional_usd=N(gross-len(trades)*2*f+8000000-bal)/1000000,sales=len(trades))
            if key in ex and ex[key]['account'] is not None:
                xx=ex[key]
                s=xx['account']['trades']
                must(not any(x[1]==xx['excluded']for x in s))
                rec.update(best_positive_asset=xx['excluded'],reranked_net_usd=N(sum(x[7]for x in s))/1000000,reranked_sales=len(s))
            check('net hold total',recap,rec,key)
            results[key]=rec
    return results
def small():
    acc=read('quantity_hold/Accounts')
    detail=json.loads(raw(TEAMS/'quantity_hold/Accounts.json'))
    sales=by(read('quantity_hold/Sales'),'case')
    months=by(read('quantity_hold/Monthly'),'case')
    checks=[z for z in read('quantity_hold/Checkpoints')if z['path']=='primary']
    offsets=by(checks,'case')
    reviews=by(read('quantity_hold/Reviews'),'case')
    transfers=unique(read('quantity_hold/Transfers'),'case')
    out={}
    for r in acc:
        key=groupkey(r,'window adverse_bp kind')
        window,level,kind=key.split('/')
        tx=sales.get(key,[]);rr=reviews[key]
        settled=N(8)
        best=None
        for x in tx:
            p=N(x['units'])*N(x['buy'])
            q=N(x['units'])*N(x['sale'])
            gain=q*N('.999')-p*N('1.001')
            settled+=gain
            check('small sale',x,dict(principal=p,debit=p*N('1.001'),credit=q*N('.999'),fees=(p+q)/1000,net=gain,settled=settled),key)
            if best is None or gain>N(best['net']):best=x
        rejected={stage:sum(v['stage']==stage for v in rr)for stage in ('close','open')}
        rec=dict(cash=settled,net=settled-8,sales=len(tx),closed_net=settled-8,wins=sum(N(x['net'])>0 for x in tx),
                 stops=sum(x['reason']=='stop'for x in tx),debit=total(tx,'debit'),credit=total(tx,'credit'),fees=total(tx,'fees'),
                 gross=total(tx,'gross'),adverse_and_ticks=total(tx,'adverse_and_ticks'),rejected_close=rejected['close'],rejected_open=rejected['open'],
                 unresolved='',missed_history=0,missed_entry=0,missing_marks=0)
        if best and kind!='sol'and r['no_best']:
            bb=epoch(best['decision_utc'])
            rec['best_d']=bb
            if kind=='lot':
                bal=N(8)
                for x in tx:
                    t=epoch(x['decision_utc'])
                    if t==bb:continue
                    name=x['symbol'];a=N(level)/10000
                    cap=min(N('.62'),bal/10)
                    close=book.BARS[name][t-3600]['close']
                    proposal=book.offer(cap,name,close,a)
                    candidate=book.offer(cap,name,N(x['raw_open']),a)
                    if not all(z[2]>=N('.42')and book.eligible(name,z[1],z[0])and book.eligible(name,z[1],book.round_tick(z[0]*N('.85')*(1-a),name,False))for z in (proposal,candidate)):continue
                    bal+=N(x['sale'])*candidate[1]*N('.999')-candidate[3]
                rec['no_best']=bal
        if r['exclusion_cash']:
            alt=detail[key]['rerank']
            rec['exclusion_cash']=8+N(alt['money']['credit'])-N(alt['money']['debit'])
            rec['exclusion_sales']=len(alt['sales'])
            must(abs(rec['exclusion_cash']-8-sum(N(z[-2])for z in alt['sales']))<N('1e-28'))
            assets=by(tx,'symbol')
            rec['best_asset']=max(assets,key=lambda s:total(assets[s],'net'))
        check('small recap',r,rec,key)
        check('small transfer',transfers[key,],dict(max_positive_transfer_cost=max(N(0),settled-8),one_time_example=N('.5'),after_example=settled-N('.5')),key)
        rec['one_50cent_expense']=settled-N('.5')
        rec['contribution']=dict()
        for s,g in by(tx,'symbol').items():rec['contribution'][s]=total(g,'net')
        rec['milestones']={}
        for m in months[key]:
            selected=[x for x in tx if x['exit_utc'][:7]==m['month']]
            purchases=[x for x in tx if x['entry_utc'][:7]==m['month']]
            closed=[x for x in tx if x['exit_utc'][:7]<=m['month']]
            debits=[x for x in tx if x['entry_utc'][:7]<=m['month']]
            credit=total(closed,'credit');debit=total(debits,'debit')
            economic=8+total(closed,'net')
            cash=8+credit-debit
            check('small month',m,dict(sales=len(selected),debits=total(purchases,'debit'),credits=total(selected,'credit'),closed_net=total(selected,'net'),
                cash_remaining=cash,start_plus_closed_net=economic,unsettled_debit=economic-cash),key)
        for m in offsets.get(key,[]):
            edge=m['cutoff_exclusive']
            closed=[x for x in tx if x['exit_utc'][:10]<edge]
            purchases=[x for x in tx if x['entry_utc'][:10]<edge]
            credit=total(closed,'credit');debit=total(purchases,'debit')
            cash=8+credit-debit;econ=8+total(closed,'net')
            dd=dict(purchases=len(purchases),sales=len(closed),all_debits=debit,closed_credits=credit,closed_gain=econ-8,
                    start_plus_closed_net=econ,available_cash=cash,outstanding_debit=econ-cash)
            check('small checkpoint',m,dd,key)
            rec['milestones'][edge]=dd
        out[key]=rec
    must(len(out)==54)
    return out
