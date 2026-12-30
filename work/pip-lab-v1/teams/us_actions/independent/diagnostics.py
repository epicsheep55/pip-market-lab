"""Independent review of raw pairs, claims, missing quotes and adjusted-ratio differences."""
from pathlib import Path
import sys, csv, io
from datetime import date
from fractions import Fraction as F
from collections import defaultdict,Counter
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from keys import BATCHES,DAYS,ENDS,EXPECTED,FIRST,OBSERVED,RAW,SPLITS,SYMBOLS,BASE,audit_keys,asdate,fmt
from market_source import safe,digest,runtime,obj,check,encode,write_or_check
from action_checks import refs_check,check_dividends,split_check,ratios,bp,quarter,SERIES_END
from basis import entry,ALLOCATION
PINS={
 'Admission.md':'de33e288a35ee7ca771e5e949b533db38b8d56f1792b26e06f40f2d2301fafbf',
 '../discrete/Eligibility.md':'f5df5ff883ada6fc7076858f95f421935cd94fd10a4dbb7db16a787742157089',
 'AnchorReview.json':'5620d4f883598403096b3a88f8848f006aec2a1a155cf21b39c5049e910f9850',
 'action_checks.py':'83ad1559ddb8d295f7a6e4b2040da1c58e1498ae8f8c844b7031280e21bf3638'
}
DATES=set(DAYS)
LOC={d:i for i,d in enumerate(DAYS)}
def rows_csv(header,rows):
    fp=io.StringIO()
    w=csv.writer(fp,lineterminator='\n')
    w.writerow(header.split(','))
    w.writerows(rows)
    return fp.getvalue().encode('ascii')
def put(k,b):return write_or_check(k,b)
def pin(rec):
    for f,h in PINS.items():check(digest(safe((HERE/f).resolve()))==h,'pin '+f)
    check(all(rec['files'][f]==v for f,v in obj(safe(HERE/'AnchorReview.json'))['raw'].items()),'unchanged raw actions and anchors')
def coverage(rec,prices):
    mapping={d:k for k,days in BATCHES.items() if days for d in days}
    check(len(mapping)==len(DAYS),'mapping')
    gaps=[]
    complete=[]
    problems=defaultdict(list)
    for day in DAYS:
        k=mapping[day]
        for sym in SYMBOLS:
            key=(day,sym)
            if key in prices and prices[key][0]>0:continue
            if key in prices:cause='nonpositive'
            elif k not in rec['calls']:cause='not requested'
            elif not rec['calls'][k]['accepted']:cause='request not accepted'
            else:cause='missing from accepted response'
            gaps.append((day,sym,k,cause))
            problems[day].append(sym)
        if not problems.get(day):complete.append(day)
    check(len(complete)+len(problems)==len(DAYS),'calendar partition')
    counts=Counter(sym for _,sym,_,_ in gaps)
    end=complete[-1]if complete else None
    interior=sorted(d for d in problems if end and d<end)
    return dict(start=str(FIRST),target_end=str(OBSERVED),expected_sessions=len(DAYS),
                complete_sessions=len(complete),missing_or_invalid_session_count=len(problems),last_complete=str(end) if end else None,
                raw_quotes=len(prices),valid_quotes=3*len(DAYS)-len(gaps),missing_or_invalid_by_symbol=counts,
                missing_or_invalid=len(gaps),interior_incomplete_sessions=len(interior),
                through_adjusted_cutoff=sum(d<=SERIES_END for d in complete),
                after_adjusted_cutoff=sum(d>SERIES_END for d in complete)),problems,gaps
def affordability(prices,problems):
    details={}
    for sym in SYMBOLS:
        positive=[(v[0],d)for (d,s),v in prices.items()if s==sym and v[0]>0]
        check(positive,'no price')
        cheapest,day=min(positive)
        details[sym]=dict(lowest_price=fmt(cheapest),lowest_day=str(day),positive_quotes=len(positive),per_cost={})
        for bp_ in (5,20):
            q=[entry(8*BASE,p,bp_)[0] for p,d in positive]
            solo=sum(n>0 for n in q)
            check(solo==sum(p*(10000+bp_)<=70000*BASE for p,_ in positive),'standalone check')
            per={'standalone_8_affordable':solo,'standalone_8_max_quantity':max(q),'smallest_one_share_debit':fmt(BASE+cheapest*(10000+bp_)//10000)}
            for cap in (8,40000):
                amount=cap*BASE*ALLOCATION['mix'][SYMBOLS.index(sym)]//10
                units=[entry(amount,p,bp_)[0]for p,_ in positive]
                per[str(cap)+'_mix']=dict(funded=sum(n>0 for n in units),min_quantity=min(units),max_quantity=max(units))
            details[sym]['per_cost'][str(bp_)]=per
    details['simultaneous']={}
    observed=[d for d in DAYS if d not in problems]
    for path in ('mix','index'):
        for cap in (8,40000):
            for rate in (5,20):
                funded=[]
                for d in observed:
                    qty=[entry(cap*BASE*w//10,prices[d,s][0],rate)[0] for s,w in zip(SYMBOLS,ALLOCATION[path],strict=True)]
                    funded.append(sum(q>0 for q in qty))
                details['simultaneous'][f'{path}_{cap}_{rate}']=dict(complete_entries=len(observed),any_funded=sum(x>0 for x in funded),
                        all_planned_legs_funded=sum(x==sum(w>0 for w in ALLOCATION[path]) for x in funded))
    return details
def record_stat(events):
    if not events:return {'pairs':0}
    stats={'pairs':len(events)}
    for j,m in [(1,'adjustment'),(2,'held_share'),(3,'minimum')]:
        k= max(events,key=lambda t:t[j])
        stats[m]={'maximum_gap_bp':bp(k[j]),'date':str(k[0][0]),'symbol':k[0][1],
                  'above_one_bp':sum(x[j]>F(1,10000) for x in events),
                  'above_ten_bp':sum(x[j]>F(1,1000) for x in events)}
    return stats
def inspect(rec,tables):
    pin(rec)
    prices,splits,divs=(tables[k]for k in ('prices','splits','dividends'))
    refs,series=refs_check(prices)
    check(refs['exact_matches']==4,'reference mismatch')
    days,problems,gaprows=coverage(rec,prices)
    dividends=check_dividends(divs)
    conflicts=split_check(splits)
    holds=defaultdict(set)
    for sym,year,q in dividends['missing_quarters']+dividends['extra_quarters']:
        for d in DAYS:
            if quarter(d)==(year,q):
                holds[d,sym].add(f'{sym} unverified dividend {year} Q{q}')
    for d,s,_ in dividends['nonpositive_or_non_session']:
        for dt in DAYS:
            if quarter(dt)==quarter(asdate(d)):holds[dt,s].add(f'{s} invalid dividend {d}')
    for error in conflicts:
        d,s=asdate(error['day']),error['ticker']
        check(d in DATES,'off-session split')
        holds[d,s].add(f'{s} disputed split {d}')
    pairs=[]
    flags=[]
    actionrows=[]
    pair_status=Counter()
    for k in sorted(EXPECTED):
        day,s=k
        split=k in splits
        div=k in divs
        role='split' if split else ('dividend' if div else 'ordinary')
        info=ratios(k,prices,splits,divs,series)
        errs=['','']
        corr=['','']
        state='missing pair'
        if info:
            f,cash,adj,held,ratio=info
            corr=[bp(adj-1),bp(held-1)]
            state='outside comparison'
            if ratio is not None:
                da=abs(adj-ratio)
                dh=abs(held-ratio)
                low=min(da,dh)
                errs=[bp(da),bp(dh)]
                pairs.append((k,da,dh,low,role))
                state='compared'
                if max(da,dh)>F(1,10000):
                    flags.append((day,s,role,*errs,low>F(1,10000),low>F(1,1000)))
                if low>F(1,1000):
                    holds[k].add(f'{s} ratio gap {day}')
                    state='over 10 bp both'
        elif day==FIRST:
            state='first'
        pair_status[state]+=1
        if split or div:
            actionrows.append((day,s,role,('/'.join(map(fmt,splits[k])) if split else ''),
                              fmt(divs[k][0])if div else '',state,*corr,*errs,' | '.join(sorted(holds.get(k,())))))
    check(len(actionrows)==len(set(splits)|set(divs)),'every action on calendar')
    check(sum(pair_status.values())==len(EXPECTED),'pair count')
    older=[x for x in actionrows if x[0]<=SERIES_END]
    later=[x for x in actionrows if x[0]>SERIES_END]
    summary={'daily':days,'reference_check':refs,'adjusted_calendar_end':str(SERIES_END),'dividends':dividends,'split_conflicts':conflicts,
        'affordability':affordability(prices,problems),'action_rows_through_adjusted_cutoff':len(older),
        'action_rows_after_adjusted_cutoff':len(later),'post_cutoff':[[str(x[0]),x[1],x[4]]for x in later],
        'pair_states':pair_status,'pairs':record_stat(pairs),'by_symbol':{s:record_stat([x for x in pairs if x[0][1]==s])for s in SYMBOLS},
        'by_event':{s:record_stat([x for x in pairs if x[4]==s])for s in ('ordinary','dividend','split')},
        'hold_reasons':sorted(set().union(*holds.values())),'flags':len(flags),'method':digest(safe(Path(__file__))),'pins':PINS}
    exports={
        'MissingCloses.csv':rows_csv('day,ticker,batch,reason',gaprows),
        'RatioFlags.csv':rows_csv('day,ticker,event,adjustment_gap_bp,held_share_gap_bp,both_above_one_bp,both_above_ten_bp',flags),
        'ActionRows.csv':rows_csv('day,ticker,event,raw_split,raw_cash,status,adjustment_move_bp,held_share_move_bp,adjustment_gap_bp,held_share_gap_bp,exclusion',actionrows)}
    return summary,problems,holds,exports
def final(rec):
    check(rec['state']in ('all responses','stopped'),'still collecting')
    proof=obj(safe(HERE/'DiscreteSource.json'))
    check({k:v for k,v in proof.items()if k!='bad_rows_rejected'}==rec,'source proof')
def main():
    runtime()
    rec,tables=audit_keys()
    result,problems,holds,exports=inspect(rec,tables)
    if sys.argv[1:]==['final']:
        final(rec)
        result['source']=digest(safe(HERE/'DiscreteSource.json'))
        result['files']={name:put(name,b)for name,b in exports.items()}
        print(put('BasisReview.json',encode(result)))
    else:check(len(sys.argv)==1,'argument')
    print(rec['state'],rec['total_study_attempts'],result['daily'])
    print(result['pairs'],result['hold_reasons'])
    print(exports['RatioFlags.csv'].decode()[:1600])
if __name__=='__main__':main()
