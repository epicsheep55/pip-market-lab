"""Produce PIP-246 descriptive tables from sealed ledgers. No strategy changes."""
from collections import defaultdict
import math
from pathlib import Path
import statistics as stats
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare import records, verified, EXPECTED
from study import HERE, OUT, PAIRS, NAMED, NAMES, REMOVE, require, sha, freeze, read, pack, csv_bytes

COSTS = ('standard', 'stress', 'lower')
PERIODS = (('2016-01', 126), ('2016-01', 60), ('2021-01', 66))
REFERENCE = ('spy','qqq','blend','equal','prior')
EPS = 1.e-6


def numeric(rows):
    for r in rows:
        yield {k: (v if k in ('strategy','cost','mode','start','end','month') else float(v)) for k,v in r.items()}


def run():
    verified()
    data = list(numeric(records('Accounts')))
    windows = defaultdict(dict)
    payout = {}
    ledger = defaultdict(list)
    for row in data:
        if row['mode'] == 'retain':
            windows[row['cost'],row['start'],int(row['months'])][row['strategy']] = row
        else:
            payout[row['cost'],row['strategy']] = row
    for row in numeric(records('Months')):
        ledger[row['strategy'],row['cost'],row['mode']].append(row)
    populations = {'all': PAIRS}
    for label, removed in REMOVE.items():
        populations[label] = tuple(p for p in PAIRS if not set(p.split('+')) & removed)
    require(list(map(len,populations.values())) == [28,21,21,15], 'universe')
    lottery, concentration, rank_table, year_table, seen, continuing, all_starts = [],[],[],[],[],[],[]
    diagnostics = {}
    for cost in COSTS:
        fresh = sorted(start for c,start,n in windows if c == cost and n == 12)
        jan = [s for s in fresh if s.endswith('-01')]
        require(len(fresh) == 115 and len(jan) == 10, 'full years')
        full = windows[cost,*PERIODS[0]]
        controls = (*full, 'lottery')
        for start,n in list(PERIODS) + [(s,12) for s in fresh]:
            current = windows[cost, start,n]
            cash = {k:r['cash'] for k,r in current.items()}
            ranked = sorted(PAIRS, key=lambda k: -cash[k])
            top = ranked[:7]
            rank = {p:ranked.index(p)+1 for p in PAIRS}
            base = dict(cost=cost, start=start,months=n)
            for key,pool in populations.items():
                values = [cash[p] for p in pool]
                order = sorted(pool,key=lambda k:-cash[k])
                mean = stats.fmean(values)
                against = ('prior' if key == 'all' else 'prior_' + key)
                lottery.append(dict(**base,universe=key, pairs=len(pool), mean=mean, median=stats.median(values),
                                    best=order[0],highest=max(values),worst=order[-1],lowest=min(values),
                                    picker=cash[against],picker_gap=cash[against]-mean,
                                    **{'ahead_of_'+t:sum(v > cash[t]+EPS for v in values) for t in REFERENCE},
                                    target_hits=(sum(v>=88000 for v in values) if n == 12 else '')))
                cash['lottery' if key=='all' else 'lottery_'+key] = mean
            if n != 12:
                for p in ranked:
                    rank_table.append(dict(**base,pair=p,rank=rank[p],cash=cash[p],
                                           drawdown=current[p]['drawdown'],**{'gap_'+r:cash[p]-cash[r] for r in (*REFERENCE,'lottery')}))
                for s in NAMES:
                    yes = [cash[k] for k in ranked if s in k.split('+')]
                    no = [cash[k] for k in ranked if s not in k.split('+')]
                    concentration.append(dict(**base, company=s,members_top_seven=sum(s in p.split('+') for p in top),
                                              min_with=min(yes),max_without=max(no),mean_with=stats.fmean(yes),
                                              mean_without=stats.fmean(no),gap=stats.fmean(yes)-stats.fmean(no)))
            else:
                all_starts.append(dict(**base, named_rank=rank[NAMED],best=ranked[0], worst=ranked[-1],
                                       **{k:cash[k] for k in (*REFERENCE, NAMED, 'lottery')}))
                for p in controls:
                    seen.append(dict(cost=cost,key=p,start=start,cash=cash[p],
                                     **{k:cash[p]-cash[k] for k in (*REFERENCE,'lottery')},
                                     rank=rank[p] if p in PAIRS else None))
        for key in controls:
            rows = [r for r in seen if r['cost']==cost and r['key']==key]
            for group,a in [('all',rows),('january',[r for r in rows if r['start'].endswith('-01')])]:
                worst = min(a,key=lambda r:r['cash'])
                best = max(a,key=lambda r:r['cash'])
                year_table.append(dict(key=key,cost=cost,starts=group,n=len(a),worst_start=worst['start'],
                                       worst=worst['cash'], median=stats.median(x['cash'] for x in a),
                                       best_start=best['start'], best=best['cash'], losses=sum(x['cash']<40000 for x in a),
                                       targets=sum(x['cash']>=88000 for x in a),
                                       **{'beats_'+k:sum(x[k]>EPS for x in a) for k in (*REFERENCE,'lottery')},
                                       ranked_first=sum(r['rank']==1 for r in a) if key in PAIRS else '',
                                       ranked_last=sum(r['rank']==28 for r in a) if key in PAIRS else ''))
            if key == 'lottery':
                continue
            for mode in ('retain','pay'):
                log = ledger[key,cost,mode]
                for label,begin,end in [('year_one',0,12),('remaining',12,126),('early',0,60),('late',60,126),('entire',0,126)]:
                    sample = log[begin:end]
                    high = max(sample,key=lambda r:r['net'])
                    low = min(sample,key=lambda r:r['net'])
                    gained = math.fsum(r['net'] for r in sample)
                    paid = math.fsum(r['paid'] for r in sample)
                    require(abs(sample[-1]['closing'] + paid - sample[0]['opening'] - gained)<EPS, 'monthly identity')
                    continuing.append(dict(key=key,cost=cost,mode=mode,period=label,opening=sample[0]['opening'],
                                           close=sample[-1]['closing'],net=gained,monthly=gained/len(sample),
                                           paid=paid,payment_months=sum(r['paid']>0 for r in sample),
                                           full_payments=sum(r['paid']==4000 for r in sample),
                                           best=high['net'],high_month=high['month'],worst=low['net'],low_month=low['month'],
                                           losses=sum(r['net']<0 for r in sample),hits=sum(r['net']>=4000 for r in sample),
                                           fees=math.fsum(r['fees'] for r in sample)))
        first_best = max(PAIRS,key=lambda p:windows[cost,*PERIODS[1]][p]['cash'])
        later = windows[cost,*PERIODS[2]]
        first_rank_later = sorted(PAIRS,key=lambda p:-later[p]['cash']).index(first_best)+1
        shift = {r['strategy']:r['cash'] for r in numeric(records('Calendar')) if r['cost']==cost}
        timings = [v for k,v in shift.items() if k.startswith('shift_')]
        ahead = full[NAMED]['cash'] - full['spy']['cash']
        no_nvda = full[NAMED]['cash'] - full['spy_no_nvda']['cash']
        no_googl = full[NAMED]['cash'] - full['spy_no_googl']['cash']
        actual = [r for r in seen if r['key'] != 'lottery' and r['cost']==cost]
        best = max(actual,key=lambda r:r['cash'])
        diagnostics[cost] = dict(first_leader=first_best,first_leader_late_rank=first_rank_later,
                                 first_leader_late_cash=later[first_best]['cash'],named_spy_gap=ahead,
                                 nvda_removed=no_nvda,googl_removed=no_googl,
                                 fraction_spy_lead_removed_nvda=no_nvda/ahead,
                                 calendar_min=min(timings),calendar_median=stats.median(timings),calendar_max=max(timings),
                                 calendar_wins={k:sum(v>shift[k] for v in timings) for k in REFERENCE[:-1]+(NAMED,)},
                                 overall_best=dict(key=best['key'],start=best['start'],cash=best['cash']),
                                 starts=len(actual),target_hits=sum(r['cash']>=88000 for r in actual))
    outputs = dict(Lottery=lottery,Concentration=concentration,PairRanks=rank_table,Annual=year_table,
                   Continuing=continuing,NamedStarts=all_starts)
    receipt = dict(evidence=EXPECTED, summary_code=sha(read(HERE/'summarize.py')), diagnostics=diagnostics,
                   tables={k:freeze(OUT/(k+'.csv'),csv_bytes(v)) for k,v in outputs.items()})
    print(freeze(OUT/'Summary.json',pack(receipt)))
    print(diagnostics)


if __name__ == '__main__':
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            '3.12 -B -I -S')
    run()
