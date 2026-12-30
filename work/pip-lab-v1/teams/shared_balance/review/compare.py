"""Match ten external ledger formats to the independently sealed calculation."""
from collections import Counter,defaultdict
from contextlib import ExitStack
from datetime import UTC,datetime
import csv
import json
import sys
from observations import (BEGIN, END, HERE, INITIAL, INPUT, PRIORITY, RULES, TRACKS, WINDOWS,
                          curve, historical, require, sha, tindex, utc, verify)
from rebuild import Account, screen, summary
from lock import locked, record

ROOT=HERE.parent
DEST=ROOT/'results'
TABLES='signals cases trades renewals admissions events sleeves months comparisons passive'.split()
CORE='43e23d32ddac30439b2c3bb10f1df151df4ab3adc04ca87c6240cebb45df1073'


def display(t):
    return datetime.fromtimestamp(utc(t),UTC).strftime('%Y-%m')

def additional(a):
    """Regroup purchase and settlement records by hour, action, sleeve and month."""
    buys,sales=defaultdict(list),defaultdict(list)
    months={display(i):Counter() for i in range(a.start,a.end,24)}
    allocations={g:Counter() for g in a.groups}
    for g,sym,i,amount,before,after in a.orders:
        buys[i].append((g,sym,amount))
        allocations[g]['entries']+=1
        allocations[g]['paid']+=before-after
    for item in a.done:
        i=tindex(item['exit'])
        sales[i].append(item)
        m=months[display(i)]
        m['sales']+=1
        m[item['group']]+=item['net']
        m['closed_net']+=item['net']
        box=allocations[item['group']]
        box['sales']+=1
        for col in ('received','net','raw','friction','extensions'):
            box[col]+=item[col]
    for p in a.book.values():
        allocations[p.group]['open_paid']=p.amount+a.fee
        allocations[p.group]['extensions']+=p.renewals
    month_rows=[]
    for name,recording in months.items():
        settled=a.gap is None or name<display(a.gap)
        month_rows.append(dict(month=name,complete=settled,sales=recording['sales'],
                               closed_net=recording['closed_net'],net=recording['closed_net'] if settled else None,
                               **{g:recording[g] if settled else None for g in PRIORITY}))
    ordered=defaultdict(list)
    for datum in a.scores:
        ordered[datum[0]].append(datum)
    events,admissions,votes=[],[],[]
    active={}
    cash=settled=INITIAL
    scheduled={}
    marked={t:(n,gross,liquid) for t,n,gross,liquid,_ in a.marks}
    relevant=sorted(set(ordered)|{i+1 for i in ordered}|set(buys)|set(sales)
                    |(set() if a.gap is None else {a.gap}))
    for t in relevant:
        if a.gap is not None and t>a.gap:
            break
        before=cash
        if t in ordered:
            occupied=len(active)
            for _,g,n,sym,why,amount,available,roll in ordered[t]:
                counts=allocations[g]
                counts['reviews']+=1
                counts['missing_histories']+=7-n
                counts['committed' if why=='commit' else why]+=1
                if roll:
                    name,entry,stake=active[g]
                    event=next((tr for i in (t,t+1) for tr in sales.get(i,[]) if tr['group']==g),None)
                    if event:
                        status=('sold' if event['reason']=='time' else
                                'stop_before_due' if tindex(event['exit'])==t else 'stop_at_due')
                    elif a.gap in (t,t+1):
                        status='halt_gap'
                    else:
                        status='continued'
                    votes.append(dict(group=g,entry=utc(entry),symbol=name,stake=stake,decision=utc(t),
                                      latest_bar=utc(t-1),due=utc(t+1),leader=sym,observed=n,reason=roll,
                                      approved=int(roll=='same'),
                                      effective=int(status in ('continued','stop_at_due')),
                                      disposition=status,cash=before))
                if why in ('no_quorum','no_pick','busy','too_late'): continue
                row=dict(group=g,decision=utc(t),entry=utc(t+1),symbol=sym,occupied=occupied,
                         available=available,stake=amount,reason='committed' if amount else why,
                         disposition='skipped',liquid_at_entry=None)
                if amount:
                    if a.gap==t: row['disposition']='halt_gap'
                    else: scheduled.setdefault(t+1,[]).append(row)
                    occupied+=1
                admissions.append(row)
        for row in scheduled.get(t,[]):
            row['liquid_at_entry']=cash
            g=row['group']
            item=(g,row['symbol'],row['stake'])
            if item in buys.get(t,[]):
                cash-=row['stake']+a.fee
                active[g]=row['symbol'],t,row['stake']
                row['disposition']='entries'
            elif a.market[row['symbol']][0][t]==0:
                allocations[g]['missed_entry']+=1
                row['disposition']='missed_entry'
            else:
                row['disposition']='unaffordable'
        liquid=cash
        if t==a.gap: gross=None
        else:
            gross=sum(int(stake*(a.market[s][0][t]/a.market[s][0][start])) for s,start,stake in active.values())
            require(marked[t]==(len(active),gross,liquid),'cash replay or opening exposure')
        for sale in sales.get(t,[]):
            del active[sale['group']]
            cash+=sale['received']
            settled+=sale['net']
        if t in buys or t in sales or t==a.gap:
            events.append(dict(utc=utc(t),before=before,bought='|'.join(x[0] for x in buys.get(t,[])),
                               debit=before-liquid,after_buys=liquid,gross_open=gross,
                               sold='|'.join(x['group'] for x in sales.get(t,[])),
                               credit=cash-liquid,after=cash,settled=settled,
                               held='|'.join(active[g][0] for g in PRIORITY if g in active),
                               missing='|'.join(a.gap_names) if t==a.gap else ''))
    require(cash==a.balance and settled==a.settled,'end cash')
    require(sum(v['effective'] for v in votes)==a.tally['extensions'],'renewal attribution')
    columns=('reviews missing_histories no_quorum no_pick busy too_late duplicate full too_small '
             'committed entries missed_entry sales extensions paid received net raw friction open_paid').split()
    sleeves=[dict(group=g,**{k:allocations[g][k] for k in columns}) for g in a.groups]
    return dict(months=month_rows,events=events,renewals=votes,admissions=admissions,sleeves=sleeves)


def decisions(window,active,passive):
    gates=screen(active,passive,window)
    rows={p:active[p,'standard'] for p in TRACKS}
    p=rows['three']
    peers=[x for x in rows if x!='three']
    miss=sum(r['net'] is None for r in active.values())
    miss_p=sum(r['net'] is None for r in passive.values())
    checks=dict(active_complete=miss==0,passive_complete=miss_p==0,count_met=gates['count_gate'])
    for k in ['cash','first','anchor']+peers:
        checks['beat_'+k]=gates[k]
    for k,v in [('stress_positive','stress'),('sale15_positive','sale15'),('drop_sale','without_sale'),
                ('drop_month','without_month'),('drop_asset','without_base'),
                ('efficiency_one','relative_one'),('efficiency_two','relative_two')]:
        checks[k]=gates[v]
    require(all(checks.values())==gates['passes'],'verdict projection')
    return dict(window=window,net=p['net'],sales=p['sales'],at_least_100=gates['at_least_100'],
                **{ref+'_net':passive['three','standard',ref]['net'] for ref in ('first','anchor')},
                **{k+'_net':active['three',k]['net'] for k in ('stress','sale15','lower')},
                **{k+'_net':rows[k]['net'] for k in peers},
                unpriced_active=miss,unpriced_passive=miss_p,**checks,
                failures='|'.join(k for k,v in checks.items() if v is False),
                unknown='|'.join(k for k,v in checks.items() if v is None),passes=gates['passes'])


def calculate(tape,signal,emit):
    for i in range(BEGIN,END,6):
        for g in PRIORITY:
            count,pick=signal[i,g]
            emit('signals',dict(group=g,decision=utc(i),first_bar=utc(i-168),last_bar=utc(i-1),
                                observed=count,leader=pick))
    output={}
    matched=Counter()
    for window,(start,end) in WINDOWS.items():
        active,passive={},{}
        key_points={}
        for name in TRACKS:
            for cost in RULES:
                key=dict(plan=name,window=window,scenario=cost)
                act=Account(tape,signal,name,start,end,cost).run()
                result=summary(act)
                if not result['peak_share']: result['peak_time']=None
                active[name,cost]=result
                emit('cases',dict(**key,**result))
                for tr in act.done:
                    emit('trades',dict(**key,**tr))
                extra=additional(act)
                for label,rows in extra.items():
                    for r in rows:
                        emit(label,dict(**key,**r))
                if name in PRIORITY:
                    matched['paths']+=1
                    matched['sales']+=len(act.done)
                    matched['renewals']+=len(act.votes)
                if cost=='standard':
                    key_points[name]={field:result[field] for field in (
                        'sales','net','cash','raw','friction','draw','stake_hours','peak_share','mean_share',
                        'min_cash','multiple_buys','multiple_sales','buy_and_sale','duplicate',
                        'sale_days','sale_hours','sale_months','disjoint','both_lost_pairs',
                        'overlap_sales','overlap_pairs','sync_days','sync_hours','open_paid','unpriced_at')}
                for ref in ('anchor','first'):
                    hold=Account(tape,signal,name,start,end,cost,ref).run()
                    z=summary(hold)
                    passive[name,cost,ref]=z
                    emit('passive',dict(**key,reference=ref,**z))
        verdict=decisions(window,active,passive)
        output[window]=dict(verdict=verdict,standard=key_points)
        emit('comparisons',verdict)
    return output,dict(matched)


def adapter(create=False):
    seal=locked()
    require(seal==CORE,'core changed')
    return record('adapter.json',dict(seal=seal,checks=sha(HERE/'compare.py')),create)


def review():
    pre=adapter()
    proof=sha(DEST/'receipt.json')
    published=json.loads((DEST/'receipt.json').read_bytes())['sealed']
    require(published['code']==sha(ROOT/'code.json'),'lead code version')
    require(published['code']=='2f44d78bab0d465e371eabb39029db8accb65dc8fa812fcf4ec174d1429880cc',
            'lead release digest')
    receipts=published['files']
    require(set(receipts)=={k+'.csv' for k in TABLES},'unexpected tables')
    for name,stats in receipts.items():
        require(stats['sha256']==sha(DEST/name),'ledger hash '+name)
    tape=historical()
    schedule=curve(tape)
    counts=Counter()
    cells=Counter()
    with ExitStack() as context:
        streams={k:csv.DictReader(context.enter_context((DEST/(k+'.csv')).open(newline='',encoding='ascii')))
                 for k in TABLES}
        def emit(label,wanted):
            counts[label]+=1
            key=f'{label} #{counts[label]}'
            received=next(streams[label],None)
            require(received is not None and None not in received,'missing or malformed '+key)
            for field,value in received.items():
                require(field in wanted,'unmatched field '+field+' '+key)
                expected='' if wanted[field] is None else str(wanted[field])
                require(value==expected,f'{key} {field} expected {expected!r}, observed {value!r}')
                cells[label]+=1
        findings,checks=calculate(tape,schedule,emit)
        for label,stream in streams.items():
            require(next(stream,None) is None,'unexpected row '+label)
            require(counts[label]==receipts[label+'.csv']['rows'],'row count '+label)
    verify()
    require(proof==sha(DEST/'receipt.json') and pre==adapter(),'receipt changed')
    require(checks==published['result']['original_controls'],'single-sleeve totals')
    passes={w:d['verdict']['passes'] for w,d in findings.items()}
    require(passes==published['result']['windows'] and all(passes.values())==published['result']['passed'],
            'overall verdicts')
    data=dict(adapter=pre,lead=proof,inputs=INPUT,fields=dict(cells),rows=dict(counts),
              singles=checks,findings=findings)
    result=record('receipt.json',data,True)
    print(result,dict(counts),sum(cells.values()),passes)


if __name__=='__main__':
    require(sys.argv[1:] in (['--bind'],['--verify']),'choose --bind or --verify')
    if sys.argv[1:] == ['--bind']: print(adapter(True))
    else: review()
