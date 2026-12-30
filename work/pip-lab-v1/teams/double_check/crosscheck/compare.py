"""Read-only comparison of sealed histories, reporting tables and arithmetic examples."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, UTC
from decimal import Decimal as D, localcontext
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
LEAD=HERE.parent
LAB=LEAD.parent.parent
BASE=8_000_000
COUNTS=Counter()


def read(p):
    return json.loads(p.read_bytes())


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def verify(a,b,what):
    if type(a) is not type(b) or a!=b:
        raise ValueError((what,str(a)[:260],str(b)[:260]))


def compare(a,b,category,path='',order=True):
    if type(a) is dict:
        verify(set(a),set(b),path)
        for field in a:
            compare(a[field],b[field],category,path+'/'+field,order)
    elif type(a) is list:
        if not order:
            a,b=sorted(a),sorted(b)
        for i,(x,y) in enumerate(zip(a,b,strict=True)):
            compare(x,y,category,path+'/'+str(i),order)
    else:
        verify(a,b,path)
        COUNTS[category]+=1


def receipts():
    for file in (LEAD/'Receipt.json',LEAD/'Code.json',LEAD/'Publication.json',HERE/'Receipt.json'):
        for relative,value in read(file)['sha256'].items():
            verify(digest(file.parent/relative),value,relative)
    for rel,val in read(HERE/'Seal.json')['evidence']['sha256'].items():
        verify(digest(HERE/rel),val,rel)
    for rel,val in read(HERE/'Seal.json')['evidence']['previous'].items():
        verify(digest(LAB/rel),val,rel)
    verify(digest(LEAD/'Freeze.json'),read(LEAD/'Code.json')['design'],'original design')
    verify(digest(LEAD/'Code.json'),read(LEAD/'Receipt.json')['code'],'code')
    verify(digest(HERE/'Receipt.json'),'e445ca2f18c86747109ede84fc831f6b8ec7a76522bc9a4485174bc8b2d93566','independent')
    verify(digest(LEAD/'Receipt.json'),'9dfa00c24c858b604203a6e562cfd68662f482b3bf037e4c22f1ae044d3f02f6','lead')
    verify((HERE/'Results.json').read_bytes(),(LEAD/'Results.json').read_bytes(),'byte match')


def scan(opening,trades):
    times=[opening]+[t['when'] for t in trades]
    values=list(accumulate((t['net'] for t in trades),initial=BASE))
    falls=[v-u for v,u in zip(accumulate(values,max),values)]
    decline=max(falls)
    i=falls.index(decline)
    previous=values[i]+decline
    reached=next((t for t,v in zip(times,values) if v>=2*BASE),None)
    recovered=next((t for t,v in zip(times[i+1:],values[i+1:]) if v>=previous),None)
    return dict(n=len(trades),first=times[1] if trades else None,last=times[-1] if trades else None,
                peak=max(values),peak_time=times[values.index(max(values))],prefix=values[-1],
                high_before_draw=previous,high_time=times[values.index(previous)],
                low=values[i],low_time=times[i],draw=decline,doubled=reached,
                recovered=recovered if decline else None)


def stamp(t,fmt='%Y-%m-%d %H:%M'):
    return datetime.fromtimestamp(t,UTC).strftime(fmt) if t is not None else ''


def usd(q):
    return '' if q is None else format(D(q)/1_000_000,'.6f')


def pct(part,total):
    return None if total is None else format(D(part)*100/total,'.10f')


def coverage(row):
    if row['unknown'] is not None:
        return 'open_unknown'
    return 'canceled_only' if row['canceled'] else 'complete'


def detail(key,row,extra,ledger,choice,protocol):
    group,role,period=key.split('|')
    opening=extra['opening']
    labels=protocol['periods'][group]
    right=labels[2 if period=='validation' else 3]
    end_time=int(datetime.fromisoformat(right+'-01').replace(tzinfo=UTC).timestamp())
    name='Monthly Growth' if role=='growth' else protocol['arms'][int(role)-1]
    gap=extra['first_missing_hour']
    best=max(ledger,key=lambda t:t['net'])
    best_gain=max(0,best['net'])
    alt=[t for t in ledger if not (best_gain and t is best)]
    reduced=scan(opening,alt) if row['end'] is not None else None
    earlier=scan(opening,[t for t in ledger if gap is None or t['when']<gap])
    fields=('decision','symbol','size','when','kind','net','cash','role')
    expected=dict(observations=[[trade[k] for k in fields] for trade in ledger],below_100=len(ledger)<100,
        cancellations=[d+3600 for d in extra['canceled_decisions']],first_hit_hours=extra['elapsed_to_double_hours'],
        gap=gap,missing_principal=(extra['open_position'] or {}).get('size',0),name=name,
        open_debit=extra['open_debit'],outside_cash=extra['cash_outside'],
        peak_hours=(row['peak_time']-opening)//3600,peak_remaining=extra['closest_shortfall'],
        positive_best=best_gain,reach_target_pct=pct(2*BASE-(row['end'] or 0),row['end']),
        recover_from_low_pct=pct(row['draw'],row['low']),recovered_hours=(
            None if row['recovered'] is None else (row['recovered']-row['low_time'])//3600),
        regain_start_pct=pct(max(0,BASE-(row['end'] or 0)),row['end']),
        reserved_sale_fee=extra['reserve'],settled_draw_pct=pct(row['draw'],row['high_before_draw']),
        stake_max=max(t['size'] for t in ledger),stake_min=min(t['size'] for t in ledger),
        start=opening,status=coverage(row),status_16='unknown' if row['end'] is None else 'not_reached',
        stop_count=sum(t['kind']=='stop' for t in ledger),stop_exclusive=end_time,
        strict=earlier,too_small=0,without_top=reduced)
    if choice:
        expected['funding_reviews']=choice['checked_reviews']
        verify(choice['checked_reviews'],(end_time-opening)//21600,'every growth review')
        verify(len(choice['assignment']),6,'six selection months')
        verify(choice['checked_scores'],72,'monthly scoring coverage')
    return expected


def csv_rows(key,row,detail,calendar):
    group,role,period=key.split('|')
    label=detail['name'] if role=='growth' else f"{int(role):02} "+detail['name']
    desc=['Complete','Entry canceled','Unknown holding'][['complete','canceled_only','open_unknown'].index(coverage(row))]
    bounds=stamp(detail['start'],'%Y-%m')+' to '+stamp(detail['stop_exclusive']-1,'%Y-%m')
    base=dict(portfolio=label,basket='Broad USDT' if group=='majors' else 'Solana USDC',
              period=bounds,coverage=desc)
    peak=dict(**base,sales=str(row['n']),below_100=('Yes' if row['n']<100 else 'No'),
              peak_utc=stamp(row['peak_time']),peak_usd=usd(row['peak']),last_settled_usd=usd(row['prefix']),
              end_usd=usd(row['end']),target_16='Unknown' if row['end'] is None else 'No',
              first_16_utc=stamp(row['doubled']))
    recovery=dict(**base,high_utc=stamp(row['high_time']),high_usd=usd(row['high_before_draw']),
                  low_utc=stamp(row['low_time']),low_usd=usd(row['low']),decline_usd=usd(row['draw']),
                  decline_pct=detail['settled_draw_pct'],regain_high_pct=detail['recover_from_low_pct'],
                  first_recovery_utc=stamp(row['recovered']),end_to_8_pct=detail['regain_start_pct'] or '',
                  end_to_16_pct=detail['reach_target_pct'] or '',
                  end_excluding_top_sale_usd=usd((detail['without_top'] or {}).get('prefix')),
                  same_period_sol_end_usd=usd(row['hold_sol']))
    answer={'Peaks':peak,'Recoveries':recovery}
    if detail['gap'] is not None:
        raw=calendar[f'{group}/{period}/{int(role):02}']['events']
        asset,=[t['symbol'] for t in raw if t['observed']==detail['gap']]
        prefix=detail['strict']
        answer['Gaps']=dict(**base,first_gap_utc=stamp(detail['gap']),asset=asset,
            prior_sales=str(prefix['n']),prior_peak_usd=usd(prefix['peak']),prior_settled_usd=usd(prefix['prefix']),
            later_closed_sales=str(row['n']-prefix['n']),open_debit_usd=usd(detail['open_debit']),
            outside_cash_usd=usd(detail['outside_cash']),reserve_usd=usd(detail['reserved_sale_fee']),
            end_usd=usd(row['end']))
    return answer


def summarize(keys,rows,details,sales):
    supported=[k for k in keys if rows[k]['end'] is not None]
    complete=[k for k in keys if coverage(rows[k])=='complete']
    large=[k for k in complete if rows[k]['n']>=100]
    short=[k for k in keys if rows[k]['n']<100]
    def winner(subset,field):
        if subset:
            best=max(rows[k][field] for k in subset)
            return dict(paths=[k for k in subset if rows[k][field]==best],value=best)
    trades=[t for k in keys for t in sales[k]]
    return dict(above_both=[k for k in supported if rows[k]['end']>max(BASE,rows[k]['hold_sol'])],
        above_cash=[k for k in supported if rows[k]['end']>BASE],
        by_coverage=dict(Counter(coverage(rows[k]) for k in keys)),complete_balances=len(supported),count=len(keys),
        fully_priced=len(complete),gains_after_removal=[k for k in supported if details[k]['without_best']['end']>BASE],
        known_hits=[k for k in keys if rows[k]['doubled'] is not None],largest_draw=winner(keys,'draw'),
        observed_sales=len(trades),priced_100=len(large),priced_100_positive=sum(rows[k]['end']>BASE for k in large),
        short_by_status=dict(Counter(coverage(rows[k]) for k in short)),
        smallest_known_end=min(rows[k]['end'] for k in supported),
        strongest_100_end=winner(large,'end'),strongest_100_peak=winner(large,'peak'),
        strongest_end=winner(supported,'end'),strongest_full_end=winner(complete,'end'),
        strongest_full_peak=winner(complete,'peak'),strongest_peak=winner(keys,'peak'),under_100=short,
        unique_entry_exit_pairs=len({(t['entry'],t['when'],t['symbol'],t['kind']) for t in trades}),
        unique_times_and_assets=len({(t['entry'],t['symbol']) for t in trades}),
        unknown_target=[k for k in keys if rows[k]['end'] is None],zero_sales=[k for k in keys if not rows[k]['n']])


def rates():
    out=dict(deadlines=[],steady=[],year_days=365,months_year=12)
    with localcontext() as ctx:
        ctx.prec=120
        def fmt(v):
            return format(v,'.14f')
        for days in (30,90,365):
            out['deadlines'].append(dict(days=days,daily_pct=fmt(100*(D(2)**(D(1)/days)-1)),
                equivalent_monthly_pct=fmt(100*(D(2)**(D(365)/(12*days))-1)),
                flat_dollars_per_day=fmt(D(8)/days),net_required_pct=100))
        for r in (1,2,5):
            multiplier=D(100+r)/100
            q=1
            while (100+r)**q<2*100**q:
                q+=1
            lo,hi=D(q-1),D(q)
            for _ in range(100):
                mid=(lo+hi)/2
                if multiplier**mid>=2:
                    hi=mid
                else:
                    lo=mid
            verify(fmt(lo),fmt(hi),'month interval')
            verify(fmt(lo*365/12),fmt(hi*365/12),'day interval')
            out['steady'].append(dict(credits=q,crossing_dollars=fmt(8*multiplier**q),days=fmt(hi*365/12),
                days_if_monthly=fmt(D(365)*q/12),months=fmt(hi),net_pct=r,preceding_dollars=fmt(8*multiplier**(q-1))))
    return out


def main():
    verify(sys.version_info[:2],(3,12),'version')
    verify(bool(sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site),True,'isolation')
    receipts()
    protocol=read(LAB/'protocol.json')['data']
    calendars=read(LEAD.parent/'growing_book/Calendars.json')['calendars']
    rows=read(HERE/'Results.json')
    extra=read(HERE/'Details.json')
    sales=read(HERE/'Sales.json')
    choices=read(HERE/'Choices.json')
    lead=read(LEAD/'Detailed.json')
    verify(set(lead),set(rows),'paths')
    compare(rows,read(LEAD/'Results.json'),'outcomes')
    tables=defaultdict(list)
    subsets=defaultdict(list)
    kinds=defaultdict(set)
    for k,row in rows.items():
        g,r,p=k.split('|')
        family='growth' if r=='growth' else 'roles'
        for section in ('all',family,'|'.join((family,g,p))):
            subsets[section].append(k)
        expected=detail(k,row,extra[k],sales[k],choices.get(k),protocol)
        verify(set(lead[k]),set(expected),k)
        for field,value in expected.items():
            category=field if field in ('strict','without_top','observations') else 'other_details'
            compare(value,lead[k][field],category,k+'/'+field)
        for table,entry in csv_rows(k,row,expected,calendars).items():
            tables[table].append(entry)
        for t in sales[k]:
            kinds[(t['entry'],t['when'],t['symbol'])].add(t['kind'])
    for table,entries in tables.items():
        with (LEAD/(table+'.csv')).open(encoding='utf-8-sig',newline='') as stream:
            published=list(csv.DictReader(stream))
        order=lambda t:(t['portfolio'],t['basket'],t['period'])
        compare(sorted(entries,key=order),sorted(published,key=order),table+'.csv',table)
    comparisons={k:summarize(v,rows,extra,sales) for k,v in subsets.items()}
    compare(comparisons,read(LEAD/'Summary.json'),'summary',order=False)
    compare(rates(),read(LEAD/'Rates.json'),'rates')
    receipt=dict(study='PIP-203',fields=dict(COUNTS),total=sum(COUNTS.values()),discrepancies=0,
       same_results=digest(HERE/'Results.json'),paths=len(rows),settlements=sum(map(len,sales.values())),
       unique_asset_entry_exit=len(kinds),unique_asset_entry_exit_kind=sum(len(v) for v in kinds.values()),
       same_times_multiple_exit_types=[dict(asset=k[2],entry=k[0],sale=k[1],kinds=sorted(v))
                                      for k,v in sorted(kinds.items()) if len(v)>1],
       sha256={s:digest(HERE/s) for s in ('Receipt.json','compare.py','../Receipt.json','../Publication.json')})
    data=(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode('ascii')
    dest=HERE/'Agreement.json'
    if not dest.exists():
        with dest.open('xb') as stream:
            stream.write(data)
    verify(dest.read_bytes(),data,'replayed agreement')
    print('Compared',sum(COUNTS.values()),'scalar values.',digest(dest))


if __name__=='__main__':
    main()
