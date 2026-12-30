"""Cumulative horizon accounting and exact machine comparison."""
from monitor import *
from fractions import Fraction

SCHEMA=('n','wins','stops','gross','fixed','proportional','debits','credits','draw','minimum',
        'maximum','first_block','net','end','sol','best','best_decision','no_best_net','no_best_n',
        'no_best_block','four','ten','negative','positive')
MONTH_SCHEMA=('month','opening','buys','n','net','end','debits','credits','cash_end','open_cost')

def consistency(policy,case,rate,book,months):
    # Independently reconstruct month-end cash from the dates of each debit and credit.
    open_cash=policy.initial
    accrued=policy.initial
    peak=policy.initial
    highest=Fraction(0)
    worst_time=None
    duration=0
    per_role=Counter()
    for p in book['positions']:
        peak=max(peak,p['settled_after'])
        draw=Fraction(peak-p['settled_after'],peak)
        if draw>highest:
            highest=draw
            worst_time=p['observed']
        duration+=1+(p['observed']-p['entry'])//H
        per_role[p['role']]+=p['net']
    cross=[]
    for label,m in zip(months,book['months']):
        buys=[p for p in book['positions'] if month(p['entry'])==label]
        sales=[p for p in book['positions'] if month(p['observed'])==label]
        cutoff=stamp(following(label))
        carry=[p for p in book['positions'] if p['entry']<cutoff<=p['observed']]
        must(len(carry)<=1)
        debits=sum(p['debit'] for p in buys)
        receipts=sum(p['receipt'] for p in sales)
        net=sum(p['net'] for p in sales)
        cash=open_cash-debits+receipts
        live=sum(p['debit'] for p in carry)
        must(accrued+net==cash+live,'realized and free')
        must(m==dict(month=label,opening=accrued,buys=len(buys),n=len(sales),net=net,end=accrued+net,
                     debits=debits,credits=receipts,cash_end=cash,open_cost=live),'monthly reconstruction')
        if carry:
            p=carry[0]
            cross.append(dict(after_month=label,role=p['role'],symbol=p['symbol'],
                         decision=p['decision'],entry=p['entry'],held_cost=live,free=cash,
                         sale=p['observed'],net_at_sale=p['net']))
        open_cash=cash
        accrued+=net
    anchors=[]
    for label in ('2026-02','2026-08'):
        rows=[m for m in book['months'] if m['month']==label]
        if not rows:
            continue
        index=book['months'].index(rows[0])
        if index==0:
            continue
        predecessor=book['months'][index-1]
        must(rows[0]['opening']==predecessor['end'] and predecessor['open_cost']==0,'archived edge')
        following_lot=next((p for p in book['positions'] if p['entry']>=stamp(label)),None)
        if following_lot:
            must(following_lot['settled_before']==rows[0]['opening'])
            expected=budget(policy,case,rows[0]['opening'],rows[0]['opening'],FEES[rate][1])[0]
            must(expected==following_lot['stake'],'growth reset')
        anchors.append(dict(month=label,previous_end=predecessor['end'],next_open=rows[0]['opening'],
            first_entry=following_lot['entry'] if following_lot else None,
            first_principal=following_lot['stake'] if following_lot else None))
    return dict(carry=cross,rollovers=anchors,settled_peak=peak,worst_fraction_pct=100*float(highest),
                worst_fraction_sale=worst_time,hours_priced=duration,role_totals=dict(per_role))

def limits(summary,book):
    if book['block'] is not None:
        return None
    data=book['months']
    n=len(data)
    return dict(at_least_48k_earnings=summary['net']>=48000*MICRO,
            every_4k=summary['four']==n,every_10k=summary['ten']==n,
            above_cash=summary['net']>0,above_sol=summary['net']>summary['sol'],
            omitted_winner_positive=summary['no_best_net'] is not None and summary['no_best_net']>0,
            mean_monthly_numerator=summary['net'],mean_monthly_denominator=n,
            flat_months=n-summary['positive']-summary['negative'],
            low=min(data,key=lambda m:m['net']),high=max(data,key=lambda m:m['net']))

def examine(policy,case,rate,src,labels,final_phase):
    events=[e for e in src['accepted'] if month(e['decision']) in labels]
    choices=src['choices']
    book=run(policy,case,rate,labels,choices,events)
    comparison=sol(src['controls'],'validation',final_phase,policy,rate)
    score,notes=check_horizon(policy,case,rate,labels,choices,events,book,comparison)
    must(set(score)==set(SCHEMA) and all(set(m)==set(MONTH_SCHEMA) for m in book['months']))
    notes['allocation']=compare_cashflow(policy,case,rate,events,book)
    notes['balances']=consistency(policy,case,rate,book,labels)
    notes['goals']=limits(score,book)
    if book['block'] is None:
        missing=score['best_decision']
        reduced=[e for e in events if e['decision']!=missing]
        rebuilt,failed,_=mirror(policy,case,rate,reduced)
        must(rebuilt==notes['resized_ledger'] and failed==score['no_best_block'])
        must(len(rebuilt)==score['no_best_n'])
        must(sum(p[11] for p in rebuilt)==score['no_best_net'] if not failed else score['no_best_net'] is None)
        must(score['n']==len(events)==notes['ceiling'])
        notes['resized_omission_effect']=None if failed else score['net']-score['no_best_net']
    return book,score,notes

def checkpoints(policy,case,rate,src):
    annual,year,short=examine(policy,case,rate,src,MONTHS[:12],'later')
    continuous,full,long=examine(policy,case,rate,src,MONTHS,'extension')
    edge=stamp(MONTHS[12])
    for key,date in [('positions','decision'),('reviews','decision'),('funding','decision')]:
        must(annual[key]==[r for r in continuous[key] if r[date]<edge],'cumulative prefix '+key)
    must(annual['months']==continuous['months'][:12],'cumulative month prefix')
    must(short['benchmark']['entry']==long['benchmark']['entry'] and
         short['benchmark']['debit']==long['benchmark']['debit'] and
         short['benchmark']['entry_price']==long['benchmark']['entry_price'],'SOL purchase')
    audit=change_later_prices(policy,case,rate,MONTHS,src['choices'],src['accepted'],continuous)
    tail=None
    if full['first_block'] is None:
        tail=sum(m['net'] for m in continuous['months'][12:])
        must(tail==full['net']-year['net'])
    path=dict(trades=[trade_vector(p) for p in continuous['positions']],monthly=continuous['months'],
              year=year,full=full)
    diagnostics=dict(year=short,full=long,prefix_identical=True,tail=tail,mutations=audit,
                checks=len(continuous['reviews']),actions=dict(Counter(x['action'] for x in continuous['reviews'])),
                funding=continuous['funding'],openings=continuous['extras'])
    return path,diagnostics

def differences(paths,rate,window):
    moving=paths['moving|'+rate]
    flat=paths['flat|'+rate]
    if any(p[window]['first_block'] is not None for p in (moving,flat)):
        return None
    n=moving[window]['n']
    pairs=list(zip(moving['trades'][:n],flat['trades'][:n],strict=True))
    must(all(left[:6]==right[:6] for left,right in pairs),'different prices')
    gain=sum(x[11]-y[11] for x,y in pairs)
    must(gain==moving[window]['net']-flat[window]['net'])
    return dict(delta=gain,shared=n,larger=sum(x[7]>y[7] for x,y in pairs),
                smaller=sum(x[7]<y[7] for x,y in pairs),above=gain>0,
                changed_after_cost_wins=sum(x[11]>y[11] for x,y in pairs),
                changed_after_cost_losses=sum(x[11]<y[11] for x,y in pairs))

def rows(paths):
    months=[]
    summaries=[]
    for k,path in paths.items():
        case,rate=k.split('|')
        for row in path['monthly']:
            months.append(dict(case=case,rate=rate,**row))
        for horizon in ('year','full'):
            summaries.append(dict(case=case,rate=rate,horizon=horizon,**path[horizon]))
    return months,summaries

def csv_bytes(raw):
    out=io.StringIO(newline='')
    writer=csv.DictWriter(out,fieldnames=list(raw[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(raw)
    return out.getvalue().encode('utf-8')

def same_csv(ours,raw,tags):
    ours_text=read_csv(csv_bytes(ours))
    other=read_csv(raw)
    def by_id(rows):
        keyed={tuple(r[k] for k in tags):r for r in rows}
        must(len(keyed)==len(rows),'duplicate row')
        return keyed
    left,right=by_id(ours_text),by_id(other)
    must(set(left)==set(right),'CSV keys')
    for k,v in left.items():
        must(v==right[k],'CSV field mismatch '+str(k))
    return len(other)

def compare(paths,receipt):
    files=json.loads(reader(LEAD/'Computed.json',receipt))['files']
    def fetch(name):
        return reader(LEAD/name,files[name])
    theirs=json.loads(fetch('Paths.json'))
    must(set(theirs)==set(paths),'path roster')
    for key in paths:
        expected=paths[key]
        match=theirs[key]
        must(set(expected)==set(match),'path fields')
        for field in expected:
            must(expected[field]==match[field],key+' '+field)
    months,accounts=rows(paths)
    a=same_csv(accounts,fetch('Accounts.csv'),('case','rate','horizon'))
    m=same_csv(months,fetch('Monthly.csv'),('case','rate','month'))
    return dict(computed=receipt,matched=len(paths),trades=sum(len(p['trades']) for p in paths.values()),
              account_rows=a,month_rows=m,files={k:files[k] for k in ('Paths.json','Monthly.csv','Accounts.csv')})
