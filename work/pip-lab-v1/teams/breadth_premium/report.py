"""PIP-249. Reconcile published totals from the immutable ledgers."""
from collections import Counter
import csv
from datetime import date,timedelta
from decimal import Decimal
import itertools
import json
from pathlib import Path
from statistics import median
import sys
from xml.etree import ElementTree
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replay import ROOT,pack,table,write_or_check,digest,require


def get_json(path):
    return json.loads((ROOT/path).read_bytes())


def load(sub=''):
    receipt=get_json(sub+'Receipt.json')
    tables={}
    for name,pin in receipt['files'].items():
        f=ROOT/sub/name
        require(digest(f.read_bytes())==pin,'ledger '+name)
        if name.endswith('.csv'):
            with f.open('r',encoding='ascii') as fp:
                rows=tables[f.stem]=list(csv.DictReader(fp))
            require(len(rows)==receipt['rows'][f.stem],'row count')
    return tables


def dollars(a):
    return int(a)/1_000_000


def cents(a):
    return float(round(Decimal(a)/1_000_000,2))


def money(a):
    return format(Decimal(a)/1_000_000,'.6f')


def cohort(tables,p,b):
    return {k:[r for r in v if r['period']==p and r.get('bps',b)==b] for k,v in tables.items()}


def fixed_review(t,independent):
    fixed=[r for r in t['Trades'] if r['mode']=='fixed']
    by_week=Counter()
    for r in fixed:
        require(int(r['debit'])==3_100_000_000,'fixed size')
        by_week[r['entry']]+=int(r['net'])*(1 if r['arm']=='wide' else -1)
    weeks=t['Pairs']
    require(all(w['matched']=='True' and by_week[w['entry']]==int(w['delta']) for w in weeks),'funding')
    changes=[int(w['delta']) for w in weeks]
    size=len(weeks)
    i=max(range(size-5),key=lambda j:sum(changes[j:j+6]))
    six=sum(changes[i:i+6])
    total=sum(changes)
    peer=next(r for r in independent if r['period']==weeks[0]['period'] and r['bps']==int(weeks[0]['bps']))
    require([weeks[i]['entry'],six]==peer['best_six'] and total-six==peer['excluding_six']
            and total-max(changes)==peer['excluding_week'],'six-week check')
    out=dict(gap=cents(total),without_best_week=cents(total-max(changes)),
             top_six_start=weeks[i]['entry'],
             top_six_end=str(date.fromisoformat(weeks[i+5]['entry'])+timedelta(days=6)),
             top_six_gap=cents(six),other_weeks_gap=cents(total-six),
             swapped=sum(int(r['swapped']) for r in weeks),
             changed_weeks=sum(int(r['swapped'])>0 for r in weeks),
             weeks_ahead=sum(v>0 for v in changes),weeks_behind=sum(v<0 for v in changes))
    return out,(changes,i)


def rollup(t,alt,ind,ind_alt,src,display):
    first=t['Decisions'][0]
    name=first['period']
    bps=int(t['Accounts'][0]['bps'])
    a={(x['mode'],x['arm']):x for x in t['Accounts']}
    alt_a={(x['mode'],x['arm']):x for x in alt['Accounts']}
    def months(mode,arm):
        return [r for r in t['Monthly'] if r['mode']==mode and r['arm']==arm]
    def trades(mode,arm):
        return [r for r in t['Trades'] if r['mode']==mode and r['arm']==arm]
    for (mode,arm),acct in a.items():
        tx=trades(mode,arm)
        mm=months(mode,arm)
        require(int(acct['sales'])==len(tx) and int(acct['unpriced'])==0,'missing sales')
        for r in tx:
            require(int(r['net'])==int(r['credit'])-int(r['debit']),'sales net')
        for r in mm:
            require(int(r['net'])==sum(int(x['net']) for x in tx if x['exit'][:7]==r['month']),'months')
        require(sum(int(x['net']) for x in mm)==int(acct['net'])
                ==int(acct['cash'])+int(acct['paid'])-int(acct['start']),'cash')
        require(int(acct['gross'])-int(acct['costs'])==int(acct['net']),'charge')
    fixed,chart=fixed_review(t,ind)
    fixed_alt,_=fixed_review(alt,ind_alt)
    for arm in ('narrow','wide'):
        fixed[arm+'_net']=cents(a['fixed',arm]['net'])
        fixed[arm+'_worst_week']=cents(min(int(w[arm]) for w in t['Pairs']))
    wide=a['compound','wide']
    narrow=a['compound','narrow']
    mm=months('compound','wide')
    dist=months('payout','wide')
    for x,y,z,w in zip(mm,months('compound','narrow'),dist,months('passive','hold'),strict=True):
        require(len({r['month'] for r in [x,y,z,w]})==1,'calendar')
        display.append(dict(period=name,bps=bps,month=x['month'],wide_net=money(x['net']),
            six_net=money(y['net']),wide_cash=money(x['cash']),wide_open_debits=money(x['basis']),
            wide_at_cost=money(int(x['cash'])+int(x['basis'])),wide_marked=money(x['marked']),
            hold_marked=money(w['marked']),hold_realized=money(w['net']),
            payout_separate=money(z['paid']),after_payment_cash=money(z['cash']),
            after_payment_marked=money(z['marked'])))
    require(12<len(mm) and len(mm) in (16,18),'duration')
    blocks=[sum(int(x['net']) for x in block) if block else None
            for block in (mm[:12],mm[12:16],mm[16:])]
    require(int(wide['m12'])==int(wide['start'])+blocks[0]
            and int(wide['m16'])==int(wide['m12'])+blocks[1],'period gains')
    tx=trades('compound','wide')
    largest=max(tx,key=lambda r:int(r['net']))
    winners=Counter()
    for x in tx:
        winners[x['symbol']]+=int(x['net'])
    best,amount=winners.most_common(1)[0]
    require(best==a['exclude','wide']['omit'] and a['skip','wide']['omit']==largest['entry']+' '+largest['symbol'],'winner')
    known=sum(src[x['symbol']]['reference_min_usd'] is not None for x in tx)
    denials=[x for x in t['Issues'] if x['arm']=='wide' and x['mode']=='pilot']
    require(len(denials)==len(tx) and all(x['reason']=='minimum' for x in denials),'minimum')
    require({(x['day'],x['symbol']) for x in denials}=={(x['entry'],x['symbol']) for x in tx},'pilot size')
    n=[int(x['available']) for x in t['Decisions']]
    payouts=a['payout','wide']
    out=dict(period=name,bps=bps,months=len(mm),weeks=len(n),available_min_median_max=[min(n),median(n),max(n)],
        active_weeks=int(wide['entry_weeks']),trades_per_arm=len(tx),paired_fixed=fixed,
        compound=dict(wide_net=cents(wide['net']),narrow_net=cents(narrow['net']),
            wide_costs=cents(wide['costs']),wide_before_costs=cents(wide['gross']),
            wide_end=cents(wide['cash']),wide_average_month=round(dollars(wide['net'])/len(mm),2),
            wide_dd_pct=round(int(wide['dd_ppm'])/10_000,2),narrow_dd_pct=round(int(narrow['dd_ppm'])/10_000,2),
            wide_worst_month=cents(wide['worst']),wide_best_month=cents(max(int(x['net']) for x in mm)),
            n_losing=int(wide['losing']),n_at_least_4000=int(wide['hits']),wide_m12=cents(wide['m12']),
            wide_m16=cents(wide['m16']),net_first12_next4_rest=[None if v is None else cents(v) for v in blocks],
            top_buy=a['skip','wide']['omit'],top_buy_net=cents(largest['net']),wide_skip=cents(a['skip','wide']['net']),
            top_asset=best,top_asset_net=cents(amount),wide_without_asset=cents(a['exclude','wide']['net']),
            narrow_without_asset=cents(a['exclude','narrow']['net'])),
        passive_net=cents(a['passive','hold']['net']),cash_net=0,target_net=4000*len(mm),
        payout=dict(full=sum(int(x['paid'])==4_000_000_000 for x in dist),
            partial=sum(0<int(x['paid'])<4_000_000_000 for x in dist),total=cents(payouts['paid']),
            remaining=cents(payouts['cash']),economic_net=cents(payouts['net'])),
        pilot_wide=dict(reference_blocked=known,assumed_blocked=len(tx)-known,admitted=0),
        hourly_challenge=dict(changed_lists=sum(x['wide']!=y['wide'] for x,y in zip(t['Decisions'],alt['Decisions'],strict=True)),
            gap=fixed_alt['gap'],without_best_week=fixed_alt['without_best_week'],
            other_weeks_gap=fixed_alt['other_weeks_gap'],wide_net=cents(alt_a['compound','wide']['net']),
            missing_marks=int(alt_a['compound','wide']['missing_marks']),
            wide_without_asset=cents(alt_a['exclude','wide']['net'])))
    return out,chart


def graphic(charts):
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="490" viewBox="0 0 1100 490" role="img" aria-labelledby="title desc">',
           '<title id="title">Cumulative profit difference from widening the list</title>',
           '<desc id="desc">After costs the wider list finished $236 behind earlier and $9,763 ahead later. The best six weeks added $9,861 later.</desc>',
           '<rect width="1100" height="490" fill="#f8f9f7"/>',
           '<g font-family="Arial, sans-serif" fill="#183538">']
    def label(x,y,txt,size=15,weight=400,anchor='start',color='#183538'):
        parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{txt}</text>')
    label(32,42,'How much did the wider search add?',28,700)
    label(32,72,'Cumulative difference after 0.20% each way on identical $3,100 purchases. Above zero favors the wider list.',17)
    for k,(changes,best) in enumerate(charts):
        x0=86+532*k
        xx=lambda j:x0+434*j/len(changes)
        yy=lambda v:312-13*v/1_000_000_000
        label(x0,122,('Feb 2024 to Jul 2025','Aug 2025 to Nov 2026')[k],19,700)
        label(x0+434,122,('−$235.95','+$9,762.67')[k],19,700,'end',('#a04021','#0a7363')[k])
        parts.append(f'<rect x="{xx(best):.2f}" y="148" width="{xx(best+6)-xx(best):.2f}" height="242" fill="#ffe7ac"/>')
        for tick in (12000,6000,0,-6000):
            y=yy(tick*1_000_000)
            stroke='#668283' if tick==0 else '#cdd9d6'
            parts.append(f'<path d="M{x0} {y}h434" stroke="{stroke}" stroke-width="1"/>')
            label(x0-9,y+5,{12000:'$12k',6000:'$6k',0:'$0',-6000:'−$6k'}[tick],14,400,'end')
        coords=[(xx(j),yy(x)) for j,x in enumerate(itertools.accumulate(changes,initial=0))]
        require(all(148<=y<=390 for x,y in coords),'chart bounds')
        points=' '.join(f'{x:.2f},{y:.2f}' for x,y in coords)
        parts.append(f'<polyline points="{points}" fill="none" stroke="#116c65" stroke-width="3.2" stroke-linejoin="round"/>')
        parts.append(f'<circle cx="{coords[-1][0]}" cy="{coords[-1][1]:.2f}" r="5" fill="#116c65"/>')
        for j,txt in enumerate(('Start',f'Week {len(changes)}')):
            label(x0+434*j,416,txt,14,400,('start','end')[j])
    parts.append('<rect x="32" y="449" width="23" height="16" fill="#ffe7ac"/>')
    label(66,463,'Strongest six consecutive weeks in each period, identified after the fact. The later lead falls to −$98.62 without them.',16)
    parts.append('</g></svg>')
    data=('\n'.join(parts)+'\n').encode('utf-8')
    ElementTree.fromstring(data)
    return data


def main(action):
    require(action in ('run','check') and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,'mode')
    orig,alt=load(),load('cadence/')
    ind=get_json('independent/Checks.json')
    ind_alt=get_json('independent/cadence/Checks.json')
    src=get_json('Source.json')['symbols']
    m=[]
    cases=[]
    charts=[]
    for p,b in itertools.product(('early','later'),('20','50')):
        case,chart=rollup(cohort(orig,p,b),cohort(alt,p,b),ind,ind_alt,src,m)
        cases.append(case)
        if b=='20':
            charts.append(chart)
    agreement=get_json('independent/Agreement.json')
    require(agreement['ok'] and not agreement['mismatch_count'],'independent replay')
    require(all(x['compound']['wide_m12']<88000 and x['compound']['wide_m16']<104000
                and x['compound']['wide_net']<x['target_net'] for x in cases),'benchmark claim')
    info=dict(task='PIP-249',decision='Reject reliable breadth premium and income claim',
        units='USD rounded to cents, costs in basis points per side, drawdowns in percent',
        base=40000,initial_ticket=3100,monthly_goal=4000,pilot=8,pilot_ticket=0.62,
        periods={'early':['2024-02-01','2025-07-31'],'later':['2025-08-01','2026-11-30']},
        archive_symbols=len(src),verified_later_minimums=sum(v['reference_min_usd'] is not None for v in src.values()),
        complete_symbol_days=sum(v['complete_days'] for v in src.values()),
        primary_unpriced=sum(int(x['unpriced']) for x in orig['Accounts']),
        primary_missing_marks=sum(int(x['missing_marks']) for x in orig['Accounts']),
        independent_matched_fields=sum(r['fields_compared'] for r in agreement['files'].values()),
        nature='Overlapping historical scenarios on selected archives. No confirmed trades or new prices.',
        cases=cases)
    files={'Summary.json':pack(info),'OwnerMonths.csv':table(m),'Gap.svg':graphic(charts)}
    for n,b in files.items():
        write_or_check(n,b,action=='run')
    print(action,len(cases),'comparisons',len(m),'months',info['independent_matched_fields'],'fields')


if __name__=='__main__':
    main(*sys.argv[1:])
