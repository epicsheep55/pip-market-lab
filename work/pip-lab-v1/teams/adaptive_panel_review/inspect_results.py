"""Re-read the frozen exports. No recalibration or operator files."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal as D, getcontext
from itertools import groupby
import json
from pathlib import Path
import runpy
import statistics
import sys

from reconstruct import check, fingerprint, save, sources, HERE, OLD, TEAM, PANEL, FEES, MODES, PICK, ym

getcontext().prec=40
EVIDENCE='3e244e2caff8b019d6fddc5ea068adc1180a556ededb2ff6d52d837c2e21e6a3'
CAPITAL = D(40000)
def near(a,b):
    check(abs(D(a)-D(b))<=D('1e-9'), f'export mismatch {a}, {b}')

def table(name):
    path=HERE/(name+'.csv')
    original=json.loads((HERE/'Evidence.json').read_bytes())['files'][path.name]
    check(fingerprint(path)==original['sha256'],name)
    with path.open(encoding='ascii',newline='') as fh:
        rows=list(csv.DictReader(fh))
    check(len(rows)==original['rows'],name+' length')
    return rows

def split(data):
    out=defaultdict(list)
    for row in data:
        out[row['strategy'],row['cost'],row['mode']].append(row)
    check(set(out)=={(s,c,m) for s in PANEL for c in FEES for m in MODES},'missing cohort')
    return out

def verify_path(path,total,first,n):
    check(total['start']==first and total['end']=='2026-06' and len(path)==int(total['months'])==n,'span')
    prior=CAPITAL
    distributed=D(0)
    draw=D(0)
    for j,row in enumerate(path):
        check(row['month']==ym(first,j),'month gap')
        near(row['opening'],prior)
        prior=D(row['closing'])
        payment=D(row['paid'])
        distributed+=payment
        check(0<=payment<=4000 and payment*100==int(payment*100),'distribution')
        check(payment==0 or (row['mode']=='pay' and prior>=CAPITAL),'payout floor')
        near(row['net'],prior+payment-D(row['opening']))
        economic=prior+distributed
        check(D(row['daily_min'])-D('1e-9')<=economic<=D(row['daily_max'])+D('1e-9'),'net liquidation')
        check(draw<=D(row['drawdown'])<=1,'risk')
        draw=D(row['drawdown'])
        check(int(row['sales'])>=int(row['closures']),'closure')
        if row['mode']=='pay':
            check(int(row['buys'])==int(row['closures'])==int(row['sales']),'monthly liquidation')
    near(total['cash'],prior)
    near(total['net'],prior+distributed-CAPITAL)
    near(total['drawdown'],draw)
    for label in ('net','paid','turnover','fees','sales','buys','closures'):
        near(total[label],sum(D(r[label]) for r in path))
    check(int(total['loss_months'])==sum(D(r['net'])<0 for r in path),'loss months')
    check(int(total['goal_months'])==sum(D(r['net'])>=4000 for r in path),'gain months')
    check(int(total['full_payouts'])==sum(D(r['paid'])==4000 for r in path),'payout months')

def validate_choices():
    choices=table('Choices')
    weights=defaultdict(dict)
    for row in table('Weights'):
        slot=weights[row['strategy'],row['month']]
        check(row['symbol'] not in slot,'duplicate target')
        slot[row['symbol']]=D(row['weight'])
    check(len(weights)==3*114,'adaptive target coverage')
    for j,row in enumerate(choices):
        check(row['known_at'][:7]==row['end']==ym(row['month'],-1) and row['known_at']<row['first_session'],
              'ranking timing')
        check(row['month']==ym('2017-01',j) and row['first_session'][:7]==row['month'],'entry')
        positive=[s for s in TEAM if D(row[s])>0]
        positive.sort(key=lambda s:D(row[s]),reverse=True)
        check(row['leader']=='|'.join(positive[:1]) and row['two']=='|'.join(positive[:2]) and
              row['exclude']=='|'.join([s for s in positive if s!='ai_growth'][:1]),'ranking')
        for s in PICK:
            allocation=weights[s,row['month']]
            check(all(v>=0 for v in allocation.values()) and sum(allocation.values())==1,'cash and exposure')
            if not row[s]:
                check(allocation=={'CASH':D(1)},'idle mandate')
        if len(positive)==1:
            check(weights['two',row['month']]['CASH']>=D('.5'),'vacant half')
    return dict(leader_months=Counter(r['leader'] or 'cash' for r in choices),
                changes_including_cash=sum(r['leader']!=q['leader'] for r,q in zip(choices,choices[1:])),
                single_available=sum(bool(r['two']) and '|' not in r['two'] for r in choices),
                leader_partial_cash=sum(0<x['CASH']<1 for (s,k),x in weights.items() if s=='leader'))

def shock_clock():
    # Alter the final close of each selected decision month in memory only.
    # The next month may respond, while decisions through the changed date cannot.
    ledger=runpy.run_path(str(OLD/'model.py'))
    market=ledger['archive']()
    baseline=ledger['decisions'](market)
    out={}
    for pos in (12,28,51,60,82,101,124,125):
        month=baseline[pos][0]
        revised=market.copy()
        day,px=market[month][-1]
        shock={s:p*(1.7 if i%2 else .35) for i,(s,p) in enumerate(px.items())}
        revised[month]=market[month][:-1]+[(day,shock)]
        other=ledger['decisions'](revised)
        check([x[2] for x in baseline[:pos+1]]==[x[2] for x in other[:pos+1]],'same-month target leak')
        check(baseline[pos][1][-1]!=other[pos][1][-1],'price shock')
        pre=baseline[pos-12:pos]
        alt=other[pos-12:pos]
        for team in TEAM:
            exact=ledger['replay'](pre,team,'standard','retain')[0]
            changed=ledger['replay'](alt,team,'standard','retain')[0]
            check(exact==changed,'future price leak')
        next_count=None
        if pos<len(baseline)-1:
            next_count=sum(baseline[pos+1][2][s]!=other[pos+1][2][s] for s in TEAM)
        out[day]=next_count
    check(any(n for n in out.values()),'inert shock')
    return out

def num(x):
    return format(x,'.2f')

def diagnostics():
    check(sys.dont_write_bytecode and sys.version_info[:2]==(3,12),'Python 3.12 -B required')
    check(fingerprint(HERE/'Evidence.json')==EVIDENCE,'frozen exports')
    check(json.loads((HERE/'Lock.json').read_bytes())['sources']==sources(),'frozen sources')
    for path in json.loads((HERE/'Evidence.json').read_bytes())['files']:
        check(fingerprint(HERE/path)==json.loads((HERE/'Evidence.json').read_bytes())['files'][path]['sha256'],'table hash')
    a,l,m,r,y,g=(split(table(k)) for k in ('Accounts','Late','Months','LateMonths','Starts','Rolling'))
    for key in a:
        check(len(a[key])==len(l[key])==1,'account count')
        verify_path(m[key],a[key][0],'2017-01',114)
        verify_path(r[key],l[key][0],'2021-01',66)
        check(len(y[key])==len(g[key])==103,'annual count')
        for i,(yr,carry) in enumerate(zip(y[key],g[key])):
            check(yr['start']==carry['start']==m[key][i]['month'] and
                  yr['end']==carry['end']==m[key][i+11]['month'],'annual calendar')
            near(carry['opening'],m[key][i]['opening'])
            near(carry['net'],sum(D(k['net']) for k in m[key][i:i+12]))
            near(yr['net'],D(yr['cash'])+D(yr['paid'])-CAPITAL)
    summary={}
    for s in ('leader','two','exclude','blend','spy','qqq','fixed_ai','ai_growth'):
        for c in ('standard','stress'):
            key=(s,c,'retain')
            fresh=y[key]
            growing=g[key]
            high=max(growing,key=lambda v:D(v['net']))
            low=min(fresh,key=lambda v:D(v['net']))
            best=max(fresh,key=lambda v:D(v['net']))
            high_fresh=next(x for x in fresh if x['start']==high['start'])
            runs=[len(list(k)) for yes,k in groupby(m[key],key=lambda z:D(z['net'])>=4000) if yes]
            summary[s+' '+c]=dict(
                fresh_beats={alt:sum(D(x['net'])>D(z['net']) for x,z in zip(fresh,y[alt,c,'retain']))
                             for alt in ('blend','spy','qqq')},
                fresh_goal_years=sum(D(x['net'])>=48000 for x in fresh),
                fresh_median_gain=num(statistics.median(D(x['net']) for x in fresh)),
                fresh_losses=sum(D(x['net'])<0 for x in fresh),
                best_fresh_start=best['start'],best_fresh_gain=num(D(best['net'])),
                worst_fresh_start=low['start'],worst_fresh_gain=num(D(low['net'])),
                best_growing_start=high['start'],best_growing_gain=num(D(high['net'])),
                best_growing_initial=num(D(high['opening'])),same_period_fresh_gain=num(D(high_fresh['net'])),
                growing_goal_years=sum(D(x['net'])>=48000 for x in growing),
                consecutive_months_at_goal=max(runs,default=0))
    path=m['leader','standard','retain']
    top=max(path,key=lambda x:D(x['net']))
    worst=min(path,key=lambda x:D(x['net']))
    # Mask the original marked return ratio. All other realized ratios are held fixed.
    # This is an attribution sensitivity, never another ledger or executable strategy.
    def mask(first,length):
        out={}
        for s in ('leader','blend','spy','qqq'):
            key=s,'standard','retain'
            seq=m[key]
            left=next(j for j,row in enumerate(seq) if row['month']==first)
            before=D(seq[left]['opening'])
            after=D(seq[left+length-1]['closing'])
            out[s]=num(D(a[key][0]['cash'])*before/after)
        return out
    max_year=summary['leader standard']['best_growing_start']
    return dict(script_sha256=fingerprint(Path(__file__).resolve()),source_sha256=EVIDENCE,
                compared_continuous_and_late_months=15120,paired_year_windows=8652,
                choices=validate_choices(),changed_next_month_targets_after_final_close_shock=shock_clock(),
                strongest_month=top['month'],strongest_month_net=num(D(top['net'])),
                weakest_month=worst['month'],weakest_month_net=num(D(worst['net'])),
                mask_strongest_dollar_month=mask(top['month'],1),mask_strongest_dollar_year=mask(max_year,12),
                annual=summary)

if __name__=='__main__':
    data=(json.dumps(diagnostics(),sort_keys=True,indent=2)+'\n').encode('ascii')
    print(save('Diagnostics.json',data))
