"""Post-score comparison. No changes to the critic's frozen independent replay."""
from calculate import *
import gzip

KEY='group window setup bp flat sale_bp omitted'.split()
INDEX='window setup bp'.split()
def table(p,keys):
    with p.open('r',encoding='ascii',newline='') as f:
        rows={}
        for row in csv.DictReader(f):
            k=tuple(row[s] for s in keys)
            must(k not in rows,'duplicate '+repr(k))
            rows[k]=row
    return rows

def supplement(events,times,setup,fee):
    seen=set()
    balance=INITIAL
    frictionless_limit=10**10
    busy=0
    late=0
    grid,end=times
    p=0
    for i,(symbol,entry,exit_,stake,change,cash) in enumerate(events):
        reserve=setup if symbol not in seen else 0
        seen.add(symbol)
        # Extra side charge through which this exact stake still fits.
        abs_extra=(820000-stake-reserve-2*fee)//2
        avail_extra=(balance-10*(stake+reserve+2*fee))//(2*i+20)
        frictionless_limit=min(frictionless_limit,fee+min(abs_extra,avail_extra))
        eq(balance+change,cash,'entry-level carry')
        balance=cash
        while p<len(grid) and grid[p]<entry-3600:
            late+=int(grid[p]+97*3600>=end)
            p+=1
        must(p<len(grid) and grid[p]==entry-3600,'missing initial decision')
        p+=1
        while p<len(grid) and grid[p]<=exit_:
            busy+=1
            p+=1
    late+=sum(t+97*3600>=end for t in grid[p:])
    return dict(busy=busy,late=late,cap_ceiling=frictionless_limit)

def compare_rows(sales):
    led=table(ROOT/'Cases.csv',KEY)
    independent=table(HERE/'Cases.csv',KEY)
    eq(len(independent),2496,'critic coverage')
    must(led.keys()==independent.keys(),'different case IDs')
    tapes=load_tapes()
    signals=table(FILES/'signals.csv',['group','decision'])
    sig_checked=0
    header='group,window,setup,bp,flat,sale_bp,omitted,symbol,decision,entry,exit,reason,extensions,stake,prior_cash,paid,received,raw,friction,deposit,net,cash'
    eq(sales.readline(),header+'\n','sale header')
    shared=set()
    amount=0
    reduced=Counter()
    for group,members in PAIRS.items():
        ranking_result=ranking(tapes,members)
        active,ranks=ranking_result
        for i in range(FROM,END,6):
            k=(group,str(format_time(i)))
            row=signals[k]
            eq(row['eligible'],'|'.join(sorted(active[i//6])),'eligibility')
            eq(row['ranked'],'|'.join(ranks[i//6]),'rank')
            eq(row['leader'],select(active[i//6],ranks[i//6],'') or '','leader')
            eq(row['first_bar'],str(format_time(i-168)),'signal start')
            eq(row['latest_bar'],str(format_time(i-1)),'signal cutoff')
            sig_checked+=1
        for window,(a,b) in WINDOWS.items():
            for omitted in ('',*members):
                method=from_grid(tapes,*ranking_result,a,b,omitted)
                times=[format_time(k) for k in range(a,b,6) if select(active[k//6],ranks[k//6],omitted)]
                for setup in SETUP:
                    for bp,fee,adverse in RATES:
                        key=(group,window,setup,str(bp),str(fee),str(adverse),omitted)
                        lead,own=led[key],independent[key]
                        result,events=account(tapes,*method,bp,fee,.9985 if adverse else 1.,SETUP[setup])
                        eq(result['digest'],own['sale_digest'],'renewed independent ledger')
                        eq(result['gap'],None,'scope of supplemental equality')
                        previous=INITIAL
                        funded=set()
                        for symbol,entry,exit_,principal,change,balance in events:
                            lock=0 if symbol in funded else SETUP[setup]
                            funded.add(symbol)
                            sell,why,ratio,renewed=method[1](symbol,(entry-ORIGIN)//3600)
                            eq(format_time(sell),exit_,'exit clock')
                            net,raw,recovery,purchase=sale(principal,ratio,bp,fee,.9985 if adverse else 1.,lock)
                            eq(net,change,'event net')
                            wanted=(*key,symbol,entry-3600,entry,exit_,why,renewed,principal,previous,
                                    purchase-lock,recovery,raw,raw-change-lock,lock,change,balance)
                            raw_sale=','.join(map(str,wanted))+'\n'
                            if raw_sale!=sales.readline(): raise ValueError(f'sale mismatch {key} {symbol} {entry}')
                            previous=balance
                        extra=supplement(events,(times,format_time(b)),SETUP[setup],fee)
                        extra.update(asset=own['best_asset'],paid=result['paid']-result['deposit'],
                                 received=result['received'],closed_after_setup=result['closed_net'],
                                 closed_deposit=result['deposit'],gap='',open_symbol='',open_principal=0,open_entry_fee=0)
                        expected=own|{k:str(v) for k,v in extra.items()}
                        must(set(lead).issubset(expected),'unknown columns '+repr(set(lead)-set(expected)))
                        for col,value in lead.items():
                            if expected[col]!=value: raise ValueError(f'{key} {col}: expected {expected[col]} vs {value}')
                        shared.update(lead)
                        amount+=len(events)
                        reduced['tickets']+=int(own['reduced'])
                        reduced['paths']+=int(int(own['reduced'])>0)
                        reduced['skipped']+=int(own['too_small'])
                        reduced['skip_paths']+=int(int(own['too_small'])>0)
                method[1].cache_clear()
    eq(amount,273263,'sale rows')
    must('sale_digest' in shared and 'net' in shared and 'without_asset' in shared,'required audit columns')
    eq(len(signals),sig_checked,'all prior signals')
    eq(sales.readline(),'','unexpected sale')
    return dict(sale_rows=amount,accounts=len(led),columns=sorted(shared),sizing=dict(reduced),signals=sig_checked)

def compare_bounds():
    rows=json.loads((HERE/'Intervals.json').read_bytes())
    grid=table(HERE/'Cases.csv',KEY)
    interval=table(ROOT/'Intervals.csv',INDEX+['lo'])
    bounds=json.loads((ROOT/'Bounds.json').read_bytes())
    if isinstance(bounds,dict):
        bounds=bounds.get('bounds',bounds.get('cases',bounds.get('sweeps')))
    must(isinstance(bounds,list),'bounds structure')
    lead={tuple(str(r[k]) for k in INDEX):r for r in bounds}
    must(len(lead)==len(rows)==len(bounds)==24,'profile count')
    checked=0
    for r in rows:
        key=tuple(str(r[k]) for k in INDEX)
        actual=lead[key]
        eq(actual['group'],'next','frontier group')
        eq(actual['unpriced'],[],'benchmark availability')
        eq(actual['segments'],len(r['segments']),'step count')
        for h,part in r['margins'].items():
            eq(actual['positive_ranges']['joint' if h=='all' else h],part['positive'],(key,h))
        def fields(f):
            first=grid[('next',*key,'0','0','')]
            n=int(first['sales'])
            fee_step=2*f
            return dict(flat=f,net=int(first['net'])-fee_step*n,sales=n,hold_btc=int(first['hold_btc'])-fee_step,
                        hold_first=int(first['hold_first'])-fee_step,reduced=int(first['reduced']),minimum_stake=int(first['minimum_stake']))
        eq(len(r['segments']),1,'constant admission identity')
        for step in r['segments']:
            actual_step=interval[key+(str(step['lo']),)]
            cap=grid[('next',*key,'0','0','')]
            lo,hi=fields(step['lo']),fields(step['hi'])
            expected=dict(gross=cap['raw'],deposit=cap['deposit'],reduced=cap['reduced'],min_stake=cap['minimum_stake'],
                          btc_lo=lo['hold_btc'],btc_hi=hi['hold_btc'],first_lo=lo['hold_first'],first_hi=hi['hold_first'])
            for k,v in (step|expected).items(): eq(actual_step[k],str(v),(key,k))
        for point in actual['checks']:
            eq(point,fields(point['flat']),(key,'actual breakpoint'))
            checked+=1
    eq(len(interval),24,'interval count')
    return dict(profiles=len(rows),segments=len(interval),points=checked)

def primary():
    original=table(HERE/'Cases.csv',KEY)
    ledger=table(ROOT/'Cases.csv',KEY)
    evaluation=table(ROOT/'Primary.csv',KEY)
    eq(len(evaluation),312,'unmodified accounts')
    summary={}
    for group in PAIRS:
        for setup in SETUP:
            passes=[]
            for bp,flat,extra in RATES:
                joint=[]
                for window in WINDOWS:
                    prefix=(group,window,setup,str(bp),str(flat),str(extra))
                    source=original[prefix+('',)]
                    excluded={s:int(original[prefix+(s,)]['net']) for s in PAIRS[group]}
                    weakest=min(PAIRS[group],key=lambda s:(excluded[s],s))
                    n=int(source['net'])
                    tests=dict(test_cash=n>0,test_btc=n>int(source['hold_btc']),test_first=n>int(source['hold_first']),
                          test_sale=int(source['without_sale'])>0,test_month=int(source['without_month'])>0,
                          test_asset=int(source['without_asset'])>0,test_reranked=excluded[weakest]>0)
                    successful=all(tests.values()) and (window!='full' or int(source['sales'])>=100)
                    fields=dict(exclusions_known=len(excluded),positive_exclusions=sum(x>0 for x in excluded.values()),
                                worst_exclusion=weakest,worst_exclusion_net=excluded[weakest],conditions_met=successful,**tests)
                    expected=ledger[prefix+('',)]|{k:str(v) for k,v in fields.items()}
                    eq(evaluation[prefix+('',)],expected,'primary row')
                    joint.append((n,n>0,n>max(0,int(source['hold_btc']),int(source['hold_first'])),successful))
                passes.append(((bp,flat,extra),joint))
            paying=[v for v in passes if min(v[0][:2])>0]
            best,series=min(paying,key=lambda q:(-q[1][0][0],*q[0]))
            summary[f'{group}_{setup}']=dict(
                full_gain=sum(v[0][1] for _,v in passes),full_gain_both_components=sum(v[0][1] for _,v in paying),
                full_beats_cash_and_holds=sum(v[0][2] for _,v in passes),
                all_windows_cash=sum(all(r[1] for r in v) for _,v in passes),
                all_windows_cash_and_holds=sum(all(r[2] for r in v) for _,v in passes),
                all_conditions_all_windows=sum(all(r[3] for r in v) for _,v in passes),
                best_rate=list(best),best_by_window={w:q[0] for w,q in zip(WINDOWS,series)})
    return summary

def assess():
    receipt=json.loads((HERE/'Independent.json').read_bytes())
    eq(digest_check(),receipt['freeze'],'independent precommitment')
    for name,sign in receipt['files'].items(): eq(hash_file(HERE/name),sign,'critic record')
    observed={'critic':hash_file(HERE/'Independent.json'),'comparator':hash_file(Path(__file__).resolve())}
    leader=hash_file(ROOT/'Receipt.json')
    eq(leader,'31f50bfb6b0b933e467b7e97e115937987e27edef1eab3b78dcd93f3122af0e5','published lead')
    lead=json.loads((ROOT/'Receipt.json').read_bytes())['sealed']
    names=lead['files'].keys()
    sources={n:hash_file(ROOT/n) for n in names}
    eq(sources,lead['files'],'lead files')
    with gzip.open(ROOT/'Sales.csv.gz','rt',encoding='ascii',newline='') as sales:
        rows=compare_rows(sales)
    regions=compare_bounds()
    groups=primary()
    totals=receipt['totals']
    summary=dict(code=hash_file(ROOT/'Code.json'),eligible_for_execution=False,independent_new_observations=0,
           scope='historical sensitivity only',groups=groups,
           counts=dict(accounts=rows['accounts'],accounts_resized=rows['sizing']['paths'],reduced_tickets=rows['sizing']['tickets'],
                missing_active=totals['all_unpriced'],missing_passive=totals['unpriced_passive_first']+totals['unpriced_btc'],
                original_roster=312,sale_rows=rows['sale_rows'],segments=regions['segments'],turning_points=regions['points']),
           original_matched=dict(renewal_accounts=totals['original_accounts'],single_holds=totals['original_passives'],
                sales=totals['original_sale_rows'],signals=rows['signals']))
    eq(dump(json.loads((ROOT/'Summary.json').read_bytes())),dump(summary),'full summary')
    observed.update(lead=leader,lead_files=sources,case_checks=rows,fee_checks=regions,summary=summary,all_match=True)
    eq(sources,{n:hash_file(ROOT/n) for n in names},'unchanged lead outputs')
    return observed

if __name__=='__main__':
    result=assess()
    print(json.dumps(result,indent=2))
    if sys.argv[1:] in (['record'],['verify']):
        print(publish('Comparison.json',dump(result),sys.argv[1]=='record'))

