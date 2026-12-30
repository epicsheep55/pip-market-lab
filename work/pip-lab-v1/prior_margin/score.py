"""Retained-stake rebooking against the sealed coverage, with no new decisions."""
import sys, json
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from count import check, books, H, HERE, CASH, PERIODS, assign, read, once

ADMISSIONS='c15e3c41d51217787728b3a49375b4110250e585ca4faefe76b77af6096c834f'

def capital(rows, charge):
    cash=CASH
    for sale in rows:
        if not (420000<=sale[5]<=620000 and sale[5]+2*charge<=min(cash//10,820000)):
            return False
        cash+=sale[7]
    return True

def positive(a):
    return None if a is None else a>0

def compute(d, phase, decisions):
    original=d[phase,'standard']
    changed=d[phase,'stress']
    check((changed['bps'],changed['fee'])==(50,6200))
    admission=decisions['admissions']
    gap=decisions['unresolved']
    all_rows=original['trades']
    check(len(admission)==len(all_rows) and gap==(original['net'] is None))
    keep=[x for x,a in zip(all_rows,admission,strict=True) if a=='keep']
    num=len(keep)
    n=len(all_rows)
    book=sum(x[7] for x in keep)
    feasible=capital(keep,original['fee'])
    earn=book if feasible and not gap else None
    best=max([0]+[r[7] for r in keep]) if earn is not None else None
    trimmed=None if earn is None else earn-best
    diff=None if earn is None else earn-original['net']
    m={tuple(y[:6]):y for y in changed['trades']}
    check(len(m)==len(changed['trades']))
    expensive=[m[tuple(x[:6])] for x in keep if tuple(x[:6]) in m]
    missed=num-len(expensive)
    stress_ok=capital(expensive,changed['fee']) if not missed else None
    s=sum(t[7] for t in expensive) if stress_ok and not gap else None
    ctrl={'cash':0,'sol':original['hold_sol'],'original':original['net']}
    wins={k:None if earn is None or v is None else earn>v for k,v in ctrl.items()}
    enough=all(wins.values()) and positive(trimmed) is True and positive(s) is True
    return dict(net=earn,improvement=diff,retained_booked_net=book,affordable=feasible,stress=s,stress_affordable=stress_ok,
        stress_matched=len(expensive),stress_unmatched=missed,beats=wins,best_positive=best,without_best=trimmed,
        positive_without_best=positive(trimmed),positive_stress=positive(s),original=original['net'],original_stress=changed['net'],
        hold_sol=original['hold_sol'],stress_hold_sol=changed['hold_sol'],cash_control=0,original_sales=n,retained=num,
        skipped=n-num,original_100=n>=100,retained_100=num>=100,kept_and_skipped=0<num<n,
        unresolved=gap,unresolved_decision=decisions['final_decision'],meets_window_conditions=enough,
        **{k:v for k,v in decisions['counts'].items() if k!='keep'}),dict(Counter(y[1] for y in keep))

def run():
    prior=json.loads(read(HERE/'Counts.json', ADMISSIONS))
    check(prior==assign())
    check(all(q['completed_mixed'] for q in prior['summary'].values()))
    scores={}
    symbols={}
    passes={}
    for name,d in books():
        for phase in PERIODS[1:]:
            k=name+'/'+phase
            scores[k],symbols[k]=compute(d,phase,prior['paths'][k])
        passes[name]=all(scores[name+'/'+p]['meets_window_conditions'] for p in PERIODS[1:]) and scores[name+'/later']['retained_100']
    check(len(scores)==48 and len(passes)==24)
    summary={}
    for phase in PERIODS[1:]:
        rows=[v for k,v in scores.items() if k.endswith('/'+phase)]
        done=[r for r in rows if r['net'] is not None]
        active=[r for r in done if r['retained']]
        summary[phase]=dict(resolved=len(done),unresolved=len(rows)-len(done),idle=len(done)-len(active),
             won=sum(r['net']>0 for r in active),lost=sum(r['net']<0 for r in active),flat=sum(r['net']==0 for r in active),
             ahead=sum(r['improvement']>0 for r in done),reached100=sum(r['retained_100'] for r in done),
             meets_other_checks=sum(r['meets_window_conditions'] for r in done),max_trades=max(r['retained'] for r in done),
             retained=sum(r['retained'] for r in done),original=sum(r['original_sales'] for r in done))
    return dict(coverage=ADMISSIONS,method=H(Path(__file__).read_bytes()),units='microdollars',summary=summary,eligible=passes,paths=scores,symbols=symbols)

if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    x=run()
    print(once('Scores.json',x),x['summary'])
    for k,v in x['paths'].items():
        if v['retained']:print(k,v['retained'],v['net'],v['stress'],v['without_best'],x['symbols'][k])
