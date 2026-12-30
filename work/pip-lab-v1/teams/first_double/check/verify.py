"""Compare the sealed reconstruction to the lead's CSVs, without importing the lead's code."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from independent import (D,P,sha,json,csv,by,fields,calculate,historical,latest,frozen,prod,CAP,F,RATE)

def read(f):
    with (P/f).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))

def confirm(row, expected):
    for col,v in expected.items():
        if isinstance(v,str):
            assert row[col]==v, (row,col,v)
        else:
            assert abs(F(row[col])-v)<=F(1,2_000_000_000), (row,col,float(v))
    return len(expected)

def verify():
    for k,h in json.loads((P/'ScoreLock.json').read_text())['files'].items():
        assert sha(P/k)==h
    ledger,results,tests = calculate()
    raw = frozen()
    bags = {**historical(raw),2026:latest(raw)}
    roster = {y:[r['ticker'] for r in sorted(raw['december_three/Register.csv'],key=lambda r:int(r['rank']))
                 if int(r['year'])==y and int(r['rank'])<=3] for y in range(2016,2026)}
    roster[2026]=['SNDK','WDC','MU']
    mkeys = ['year','horizon','cost','policy','day']
    observed = by(read('Months.csv'),*mkeys)
    sales = by(read('Sales.csv'),*mkeys,'ticker')
    sums = by(read('Summary.csv'),*mkeys[:3])
    groups = by(read('Comparison.csv'),'horizon','cost')
    assert set(ledger)==set(observed)
    assert len(sales)==258 and len(sums)==42 and len(groups)==4
    numbers = {'monthly':0,'sales':0,'summaries':0,'comparisons':0}
    activations = set()
    for key,s in results.items():
        year,n,cost,p = key
        y = int(year)
        rate = RATE[cost]
        prices = bags[y][0]
        dates = list(prices)[:int(n)]
        end = dates[-1]
        prev = F(0)
        for d in dates:
            r = observed[*key,d]
            v = ledger[*key,d]
            event = 'final' if d==end else 'half' if d==s['sale'] else ''
            settled = s['final_settle'] if d==end else s['settle'] if event else ''
            left = 0 if d==end else F(1,2) if s['sale'] and d>=s['sale'] else 1
            numbers['monthly']+=confirm(r,dict(**v,first_hit=int(d==s['first']),event=event,
                settlement=settled,original_fraction_left=left,settled_cash=v['locked']+v['paid_dividends'],
                incoming_dividends=v['paid_dividends']-prev))
            prev = v['paid_dividends']
            if not event:
                continue
            f = F(1,2) if s['sale'] else 1
            for t,ratio in zip(roster[y],prices[d],strict=True):
                split = prod(int(a['split_factor']) for a in raw['monthly_test/cash_dates/Action.csv']
                        if a['year']==year and a['ticker']==t and a['ex_date']<=d)
                if t=='SNDK' and d>='2026-11-20':
                    split = 8
                gross = (CAP-3)*f*ratio/(3+3*rate)
                fee = 1+gross*rate
                basis = CAP*f/3
                numbers['sales']+=confirm(sales.pop((*key,d,t)),dict(event=event,settlement=settled,
                    split_multiple=split,original_fraction_sold=f,gross=gross,fee=fee,sale_due=gross-fee,
                    basis_including_entry=basis,realized_gain=gross-fee-basis))
        sub = sums[year,n,cost]
        last = ledger[*key,end]
        worst = min(dates,key=lambda d:ledger[*key,d]['change'])
        pieces = dict(end=s['net'],gain=s['gain'],losses=s['losses'],hits_4000=s['hits'],worst=worst,
            worst_change=s['worst'],fees=s['fees'],paid=last['paid_dividends'],pending=last['pending_dividends'],
            june=s['june'],after_june=s['net']-s['june'])
        numbers['summaries']+=confirm(sub,{p+'_'+k:v for k,v in pieces.items()})
        if p=='hold':
            continue
        other = year,n,cost,'hold'
        hold = results[other]
        e = s['sale']
        missed = max(ledger[*other,d]['net']-ledger[*key,d]['net'] for d in dates)
        delta = s['net']-hold['net']
        if e:
            activations.add((year,s['first'],e))
            # For these sales all pre-sale dividends were paid by the execution date.
            assert ledger[*other,e]['pending_dividends']==0
            for d in dates:
                if d>=e:
                    a,b=ledger[*other,d]['net'],ledger[*key,d]['net']
                    assert b-a==(ledger[*other,e]['net']-a)/2-3
        numbers['summaries']+=confirm(sub,dict(basket=' '.join(roster[y]), first_hit=s['first'],
            hit_value=ledger[*key,s['first']]['net'] if s['first'] else '',status='sold' if e else 'never',
            half_sale=e,settlement=s['settle'],partial_fee=ledger[*key,e]['sale_fee'] if e else 0,
            net_receipt=s['recovered'],principal_covered=min(CAP,s['recovered']),
            shortfall_if_sold=s['shortfall'] if e else '',excess_over_40000=max(0,s['recovered']-CAP) if e else '',
            realized_on_half=s['realized'] if e else '',sale_to_final=s['net']-ledger[*key,e]['net'] if e else '',
            hold_same_interval=hold['net']-ledger[*other,e]['net'] if e else '',max_missed_at_mark=missed,
            final_difference=delta,cash=CAP,hurdle=CAP+4000*int(n),final_receivable=last['sale_due'],
            final_settlement=s['final_settle'],final_sale_fee=last['sale_fee']))
    assert not sales and len(activations)==1
    for n,c in groups:
        sample = {y:s for (y,m,r,p),s in results.items() if m==n and r==c and p=='half'}
        comp = {y:results[y,n,c,'hold'] for y in sample}
        diff = {y:s['net']-comp[y]['net'] for y,s in sample.items()}
        size=len(sample)
        winner=max(diff,key=diff.get) if max(diff.values())>0 else ''
        numbers['comparisons']+=confirm(groups[n,c],dict(starts=size,
            first_hits=sum(bool(s['first']) for s in sample.values()),
            sales=sum(bool(s['sale']) for s in sample.values()),
            receipts_covering_40000=sum(s['recovered']>=CAP for s in sample.values()),
            improved=sum(d>0 for d in diff.values()),worse=sum(d<0 for d in diff.values()),
            tied=sum(d==0 for d in diff.values()),mean_difference=sum(diff.values())/size,
            omitted_best_year=winner,mean_without_best=(sum(diff.values())-diff[winner])/(size-1) if winner else '',
            hold_hits=sum(s['gain']>=4000*int(n) for s in comp.values()),
            half_hits=sum(s['gain']>=4000*int(n) for s in sample.values()),
            beat_cash=sum(s['net']>CAP for s in sample.values())))
    # Check every normalized price and later quote is necessary, not silently filled.
    deletions=redundant=0
    for file,builder in [('monthly_test/Factors.csv',historical), ('monthly_test/Yields.csv',historical),
                         ('monthly_test/cash_dates/Action.csv',historical), ('article_extension/Funds.csv',latest),
                         ('carry_through_nov/Marks.csv',latest), ('carry_through_nov/crosscheck/Marks.csv',latest),
                         ('carry_through_nov/capital/Events.csv',latest)]:
        rows=raw[file]
        for i in range(len(rows)):
            try:
                builder({**raw,file:rows[:i]+rows[i+1:]})
            except (AssertionError,ValueError,KeyError):
                deletions+=1
            else:
                # July MU is duplicated across the two sealed dividend ledgers.
                assert (file,i)==('carry_through_nov/capital/Events.csv',0)
                assert rows[i]['ticker']=='MU' and rows[i]['ex']=='2026-07-06'
                assert builder({**raw,file:rows[:i]+rows[i+1:]})==latest(raw)
                redundant+=1
    assert redundant==1
    return dict(monthly_rows=len(ledger),runs=len(results),sales_rows=258,summary_rows=len(sums),
               comparison_rows=len(groups),verified_non_key_fields=numbers,distinct_activations=sorted(activations),
               individual_row_deletions_rejected=deletions,duplicate_dividend_retained=redundant,additional_input_challenges=tests,
               max_allowed_absolute_error='0.0000000005',files={k:sha(D/k) for k in
               ('Design.json','CheckV1.py','verify.py','../ScoreLock.json','../Months.csv','../Sales.csv','../Summary.csv','../Comparison.csv')})

if __name__=='__main__':
    result = json.dumps(verify(),indent=2)+'\n'
    fn=D/'Verification.json'
    if sys.argv[1:]==['--record']:
        with fn.open('xb') as f:
            f.write(result.encode())
    else:
        assert fn.read_bytes()==result.encode()
    print(result)

