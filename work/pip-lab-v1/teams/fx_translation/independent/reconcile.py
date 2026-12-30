"""Offline comparison against direct-source calculations and the checked derived cross table."""
import json
from collections import Counter
import audit as a
from audit import Q, HERE, sha, save, loadrows

ROOT=HERE.parent
def read(name):
    return json.loads(name.read_text(encoding='utf8'),parse_float=Q)

def table(name,*keys):
    rows=list(loadrows(ROOT/(name+'.csv')))
    out={tuple(r[k] for k in keys):r for r in rows}
    assert len(rows)==len(out)
    return out

count=Counter()
def check(tag, row, expected):
    assert set(expected)==set(row),(tag,set(row)^set(expected))
    for k,v in expected.items():
        r=row[k]
        if isinstance(v,str) or v is None:
            ok = r == (v or '')
        elif isinstance(v,int):
            ok = Q(r)==v
        else:
            tol=Q('5.001e-7') if k.endswith('_pct') or k=='pct_of_40000_usd' else Q('0.005000001')
            ok=abs(Q(r)-v)<=tol
        assert ok,(tag,k,r,v)
        count[tag]+=1

def main():
    a.sourcechecks()
    closed=read(HERE/'Cross.json')
    assert closed['sha256_derived']==sha(ROOT/'Derived.csv')
    assert closed['sha256_independent']==sha(HERE/'Independent.json')
    first=read(HERE/'Independent.json')
    receipt=read(ROOT/'Receipt.json')
    assert receipt['lock']==sha(ROOT/'Lock.json')
    for f,h in receipt['sha256'].items():
        assert sha(ROOT/f)==h
    fx={r['date']:Q(r['ils_per_usd']) for r in loadrows(ROOT/'Derived.csv')}
    assert len(fx)==closed['matched_days']==187 and not closed['missing']
    sessions=a.examine_dates()
    target=first['basket_ils']
    marks=table('Marks','strategy','cost','month')
    periods=table('Periods','strategy','cost','window')
    held=table('Retained','strategy','cost')
    sends=table('Payments','start','cost','delay_sessions','transfer','pay_date')
    paths=table('Remittances','start','cost','delay_sessions','transfer')
    sensitivities=table('Sensitivity','change_in_ils_per_usd_pct','scenario')
    original=[len(x) for x in (marks,periods,held,sends,paths,sensitivities)]
    assert original==[1386,44,11,360,18,15]
    retained_ref={}
    send_ref={}
    for name_cost,ind in first['retained'].items():
        name,cost=name_cost.rsplit('_',1)
        study='245' if name=='fixed_no_nvda' else '241'
        attrs=dict(strategy=name,cost=cost,study=study)
        rows=a.row_set(a.SOURCES[4 if study=='245' else 3],name,cost,'retain',a.MONTHS[0])
        prev=a.DATE0
        evidence=[]
        for x in rows:
            m=x['month']
            date=sessions[m][-1]
            u0,u1=Q(x['opening']),Q(x['closing'])
            l0,l1=u0*fx[prev],u1*fx[date]
            evidence.append((m,u1-u0,l1-l0))
            check('marks',marks.pop((name,cost,m)),dict(**attrs,month=m,date=date,
                usd_start=u0,usd_end=u1,usd_change=u1-u0,ils_start=l0,ils_end=l1,ils_change=l1-l0,
                ils_met=int(l1-l0>=target)))
            prev=date
        for group,subset in [('first_year',evidence[:12]),('remaining',evidence[12:]),
                             ('from_2021',evidence[60:]),('last_year',evidence[-12:]),('all',evidence)]:
            worst=min(subset,key=lambda rec:rec[2])
            stats=dict(**attrs,num_months=len(subset),priced_changes=len(subset),
                usd_gain=sum(u for m,u,l in subset),ils_gain=sum(l for m,u,l in subset),
                usd_losses=sum(u<0 for m,u,l in subset),ils_losses=sum(l<0 for m,u,l in subset),
                usd_4000_months=sum(u>=4000 for m,u,l in subset),ils_goal_months=sum(l>=target for m,u,l in subset),
                usd_up_ils_down=sum(l<0<u for m,u,l in subset),usd_down_ils_up=sum(l>0>u for m,u,l in subset),
                worst_ils_month=worst[0],worst_ils_change=worst[2])
            if group!='all':
                check('periods',periods.pop((name,cost,group)),dict(**stats,window=group,
                       first=subset[0][0],last=subset[-1][0]))
            else:
                row=held.pop((name,cost))
                check('retained',row,dict(**stats,usd_end=ind['dollars'],ils_end=ind['shekels'],
                    ils_unchanged_rate=ind['dollars']*fx[a.DATE0],ils_currency_effect=ind['versus_flat_cross'],
                    usd_total_pct=100*ind['total_usd'],ils_total_pct=100*ind['total_ils'],
                    usd_cagr_pct=100*ind['annual_usd'],ils_cagr_pct=100*ind['annual_ils'],
                    ils_end_one_example_transfer=ind['net_at_end']['base'],
                    ils_end_one_high_transfer=ind['net_at_end']['stress']))
                if cost=='standard':
                    retained_ref[name]=row
    expenses={'none':'zero','example':'base','high':'stress'}
    for path,ind in first['payouts'].items():
        start,cost=path.split('_')
        prev=a.DATE0 if start=='2016-01' else sessions['2020-12'][-1]
        rows=a.row_set(a.SOURCES[4],'fixed_ai',cost,'delayed',start)
        paid=[r for r in rows if Q(r['paid'])]
        for delay,when in [('0','pay'),('1','next')]:
            for tier,expense in expenses.items():
                attrs=dict(strategy='fixed_ai',study='245',start=start,cost=cost,delay_sessions=delay,transfer=tier)
                key=(start,cost,delay,tier)
                dated=[]
                for r in paid:
                    d=sessions[r['month']][3+int(delay)]
                    p=Q(r['paid'])
                    net=a.net(p,fx[d],expense)
                    dated.append((net,d))
                    check('payments',sends.pop((*key,r['pay_date'])), dict(**attrs,
                        pay_date=r['pay_date'],reference_date=d,paid_usd=p,nominal_ils=p*fx[d],net_ils=net,
                        target_met=int(net>=target),gross_usd_needed=a.required(target,fx[d],expense),
                        uncovered_ils=max(0,target-net)))
                record=paths.pop(key)
                net=ind[when+'_'+expense]
                zero=ind[when+'_zero']
                value=ind['terminal_shekels']
                diff=value-ind['activation_value_ils'] if paid else None
                check('remittances',record,dict(**attrs,num_months=ind['months'],eligible=ind['eligible'],
                    first_payment=paid[0]['pay_date'] if paid else None,pre_payment_mark_date=ind.get('activation_day'),
                    pre_payment_mark_usd=ind.get('activation_value_usd'),pre_payment_mark_ils=ind.get('activation_value_ils'),
                    usd_remaining=ind['terminal_dollars'],ils_remaining_mark=value,
                    full_usd=ind['full'],partial_usd=ind['partial'],zero_months=ind['zero'],usd_paid=ind['total_paid'],
                    priced=net['priced'],missing=len(net['outside_record']),ils_goal_count=net['met'],
                    ils_nominal_subtotal=zero['total_ils'],ils_net_subtotal=net['total_ils'],
                    ils_fee_effect=zero['total_ils']-net['total_ils'],
                    ils_positive_payment_shortfalls=net['deficit_without_carry'],
                    using_end_instead_of_dated_nominal_error_ils=zero['final_date_error'],
                    min_net_ils=net['min_ils'],min_net_date=min(dated)[1] if paid else None,
                    max_net_ils=net['max_ils'],max_net_date=max(dated)[1] if paid else None,
                    min_gross_usd_needed=net['min_needed'],max_gross_usd_needed=net['max_needed'],
                    since_payment_usd_account_change=ind.get('balance_change_usd'),
                    since_payment_ils_account_change=diff,since_payment_ils_gain_incl_paid=diff+net['total_ils'] if paid else None,
                    lifetime_usd_gain_incl_paid=ind['terminal_dollars']+ind['total_paid']-40000,
                    lifetime_ils_gain_incl_paid=value+net['total_ils']-40000*fx[prev]))
                if key[:3]==('2016-01','standard','1'):
                    send_ref[tier]=record
    for change,values in first['scenarios'].items():
        for tier,expense in expenses.items():
            need=values[expense]
            fixed,keep=a.COSTS[expense]
            check('sensitivity',sensitivities.pop((change,tier)),dict(change_in_ils_per_usd_pct=change,
                scenario=tier,fixed_usd=fixed,haircut_pct=(1-keep)*100,
                budget_coverage_pct=a.net(4000,(100+Q(change))/100,expense)/40,
                gross_usd_needed=need,pct_of_40000_usd=need/400))
    assert not any((marks,periods,held,sends,paths,sensitivities))
    small=read(ROOT/'Summary.json')
    for group,key,ref in [('retained','strategy',retained_ref),
                          ('delayed_2016_standard_next_session','transfer',send_ref)]:
        assert len(small[group])==len(ref)
        for item in small[group]:
            src=ref.pop(item[key])
            check('summary_rows',{f:src[f] for f in item},item)
        assert not ref
    assert abs(small['initial_ils_per_usd']-fx[a.DATE0])<Q('0.00000000005')
    assert abs(small['final_ils_per_usd']-fx[a.DATE1])<Q('0.00000000005')
    assert small['missing_closing_marks']==small['missing_dated_comparisons']==[]
    values=dict(nominal_goal_ils=target,initial_ils=first['opening_ils'],end_4000_ils=4000*fx[a.DATE1],
                end_example_4000_ils=a.net(4000,fx[a.DATE1],'base'),end_example_usd_needed=a.required(target,fx[a.DATE1],'base'),
                cross_change_pct=100*(fx[a.DATE1]/fx[a.DATE0]-1),matched_closing_marks=126,months=126,new_trades=0)
    check('summary_items',{k:small[k] for k in values},values)
    save(HERE/'Checks.json',dict(fields=count,total=sum(count.values()),failures=0,
        sha256={f:sha(HERE/f) for f in ('../Receipt.json','AuditLock.json','Before.json','Cross.json',
                                        'Independent.json','test_audit.py','check_cross.py','reconcile.py')}))
    print(count,sum(count.values()))

if __name__=='__main__':
    main()
