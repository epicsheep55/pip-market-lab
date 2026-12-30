"""PIP-378. Reconcile all original records before publication. Dollars, never monthly returns."""
from runpy import run_path
from settlement import (HERE, D, DATES, RULES, CASES, SCOPE, PINS, PRIOR, CONTROL, OWNERS,
                        digest, packed, table, need, inputs, month_set, attribution, strongest)


def pair(key,net,reference,check):
    rule,w,f,m = key
    monthly = {month:v-reference[month] for month,v in net.items()}
    diff = sum(monthly.values())
    sign = (diff>0)-(diff<0)
    daily_best,_ = strongest(reference)
    common_best,_ = strongest({k:sign*v for k,v in monthly.items()})
    adjusted = {k:diff-v for k,v in monthly.items()}
    flips = sum(v*sign<0 for v in adjusted.values())
    ties = sum(v==0 for v in adjusted.values())
    after_daily = adjusted.get(daily_best,diff)
    after_leader = adjusted.get(common_best,diff)
    need({k:D(v) for k,v in check['residuals'].items()}==adjusted and
         (D(check['diff']),check['daily_best_month'],D(check['after_daily_best']),
          check['leader_best_month'],D(check['after_leader_best']),check['reversals'],check['ties'])==
         (diff,daily_best,after_daily,common_best,after_leader,flips,ties),'paired removal')
    return dict(rule=rule,window=w,feed=f,micro=m,diff=diff,daily_best=daily_best,
                after_daily_best=after_daily,leader_best=common_best,after_leader_best=after_leader,
                months=len(adjusted),changed_ahead_after=sum(v>0 for v in adjusted.values()),
                reversals=flips,ties=ties,reversal_months=' '.join(k for k,v in adjusted.items() if v*sign<0))


def account(key,rows,terms,parts,checks):
    rule,w,f,m = key
    label = '|'.join(key)
    cov,old,audit,direct,entry,coin,sale = (checks[name][label] for name in
        ('extension','median_day','critic','drawdown','peer_drop','concentration','omit_jump'))
    dates = month_set(w)
    need(cov['months']=={k:v*4 for k,v in dates.items()} and cov['purchases']==len(rows)
         and not cov['partial'] and cov['missing']==0, 'calendar coverage')
    need(old['checked']==(0 if rule=='r25' else len(dates)), 'historical monthly coverage')
    net = {k:v['net'] for k,v in parts.items()}
    total = sum(net.values())
    best,amount = strongest(net)
    left = total-amount
    need(total==D(terms['cash'])-8==D(audit['net'])==D(coin['net']) and
         len(rows)==sum(r['n'] for r in parts.values())==audit['n'], 'total mismatch')
    need(best==audit['best_month']==direct['weakest_month']==entry['exit_month']==coin['best_month']
         ==sale['best_month'] and amount==D(audit['best_net'])==D(coin['best_month_net'])
         ==D(sale['best_month_net']),'strongest positive month')
    need(left==D(audit['remaining'])==D(entry['exit_remaining'])==D(sale['month_remaining'])-8 and
         D(terms['no_best'])==D(sale['sale_remaining']) and
         D(terms['no_zec'])-8==D(coin['other'])==total-D(coin['zec']), 'independent comparison')
    need(D(coin['best_other'])+D(coin['best_zec'])==amount,'constituent totals')
    positive = sum(v>0 for v in net.values())
    flat = sum(v==0 for v in net.values())
    empty = sum(v['n']==0 for v in parts.values())
    surviving = sum(total-v>0 for v in net.values())
    need(surviving==direct['positive'] and len(net)==direct['positive']+direct['zero']+direct['negative'],
         'surviving months')
    data = dict(rule=rule,window=w,feed=f,micro=m)
    monthly = []
    for month,part in parts.items():
        ref = audit['months'][month]
        need(part['n']==ref['n'] and part['net']==D(ref['net']) and
             total-part['net']==D(direct['residuals'][month]),'independent month arithmetic')
        monthly.append(dict(**data,month=month,calendar_days=dates[month],reviews=cov['months'][month],
                            complete=1,sales=part['n'],wins=part['wins'],gross=part['gross'],
                            cost=part['gross']-part['net'],net=part['net'],net_without=total-part['net'],
                            selected=int(month==best)))
    case = dict(**data,sales=len(rows),months=len(dates),profitable=positive,flat=flat,
                losing=len(net)-positive-flat,no_sales=empty,partial=len(cov['partial']),missing=cov['missing'],
                net=total,cash=total+8,best_month=best,best_net=amount,best_zec=coin['best_zec'],
                month_leader=coin['month_top'],month_leader_net=coin['month_top_net'],
                left_net=left,left_cash=left+8,positive_omissions=surviving,above_cash=int(total>0),
                survives=int(left>0),cash_without_best_sale=sale['sale_remaining'],net_without_zec=coin['other'],
                cross_month=entry['cross_month'],entry_based_best=entry['entry_month'],
                entry_based_net_left=entry['entry_remaining'])
    return case,monthly,net


def evaluate():
    cases,terms = inputs()
    before = digest(packed({'|'.join(k):v for k,v in cases.items()}))
    checks = {}
    for name in OWNERS:
        checks[name] = run_path(str(HERE/name/'module.py'))['analyze'](cases)
        need(digest(packed({'|'.join(k):v for k,v in cases.items()}))==before,'changed source records')
    ledgers,months,paired,base = [],[],[],{}
    for key in CASES:
        ledger,buckets,net = account(key,cases[key],terms[key],attribution(key[1],cases[key]),checks)
        ledgers.append(ledger)
        months.extend(buckets)
        if key[0]=='daily':
            base[key[1:]]=net
        else:
            paired.append(pair(key,net,base[key[1:]],checks['breadth']['|'.join(key)]))
    old = checks['median_day']
    need(sum(v['checked'] for v in old.values())==560 and sum(v['comparisons'] for v in old.values())==960,
         'prior checks')
    need(len(ledgers)==64 and len(months)==640 and len(paired)==56 and sum(r['months'] for r in paired)==560,
         'missing comparisons')
    need(sum(r['reviews'] for r in months)==77952 and sum(r['sales'] for r in months)==
         checks['horizons']['rows']==5900, 'missing history')
    histories = {}
    for window in DATES:
        group = [r for r in ledgers if r['window']==window]
        joint = [r for r in paired if r['window']==window]
        histories[window] = dict(cases=len(group),above_cash=sum(r['above_cash'] for r in group),
            left_above_cash=sum(r['survives'] for r in group),
            lost_gain=['|'.join(r[k] for k in ('rule','feed','micro')) for r in group
                       if r['above_cash'] and not r['survives']],
            no_positive_month=sum(not r['best_month'] for r in group),
            above_daily=sum(r['diff']>0 for r in joint),
            above_daily_without_its_best=sum(r['after_daily_best']>0 for r in joint),
            pairs_with_reversal=sum(r['reversals']>0 for r in joint))
    results = {'Accounts.csv':table(ledgers),'Months.csv':table(months),'Paired.csv':table(paired)}
    programs = ['API.md','settlement.py','report.py','test.py']+[n+'/'+t for n in OWNERS
                                                                for t in ('module.py','test.py')]
    checks['receipt'] = dict(scope=SCOPE,controls=CONTROL,prior=PRIOR,agreements=PINS,histories=histories,
                             programs={p:digest((HERE/p).read_bytes()) for p in programs},
                             files={k:digest(v) for k,v in results.items()},fresh=0)
    results['Checks.json']=packed(checks)
    return results

