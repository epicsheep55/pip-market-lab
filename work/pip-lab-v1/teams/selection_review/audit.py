"""Account timing, unresolved exposure, gate reproduction and evidence export."""
from date_checks import *
def inspect_accounts(g,packet,book,seen,rows,tests,halts):
    roster=modes if g=='majors' else modes[:-1]
    spec={(p,c,d) for p,c,d in product(roster,terms,splits)}
    data={(r['policy'],r['scenario'],r['division']):r for r in packet['portfolios']}
    assert len(data)==len(packet['portfolios']) and set(data)==spec
    expected_gap=None
    total=Counter()
    packet_time=(utc(seen[0]['asof'])+3600,utc(seen[-1]['end'])-3600)
    assert packet['sol_bounds']==list(packet_time)
    info=read(LAB/'inputs'/(g+'.json'))
    sol=info['symbols'].index('SOLUSDT' if g=='majors' else 'SOLUSDC')
    def opened(file_,t):
        hour=(t-info['start'])//3600
        assert 0<=hour<info['hours']
        file_.seek((sol*info['hours']+hour)*56)
        import struct
        return struct.unpack('<d',file_.read(8))[0]
    with (LAB/'inputs'/(g+'.bin')).open('rb') as f:
        entry,exit=[opened(f,t) for t in packet_time]
    assert entry>0 and exit>0
    assert packet['sol']=={tag:money(620000,exit/entry,tag) for tag in terms}
    for (policy,tag,split),account in data.items():
        cash=8000000
        high=cash
        under=0
        locked=0
        trades=account['trades']
        cursor=0
        events=Counter()
        reports=account['reports']
        for j,mon in enumerate(reports):
            chosen=seen[j]['decision'][policy]
            start=seen[j]['asof']
            end=seen[j]['end']
            assert mon['month']==start and mon['arm']==chosen
            beginning=cash
            piece=trades[cursor:cursor+mon['closes']]
            assert len(piece)==mon['closes']
            if chosen is None:
                assert mon['audit']=={'cash_month':1} and not piece
            else:
                hist=book[chosen][j+6]
                assert hist['start']==start
                rehearsal=hist['values'][tag]
                assert mon['closes']==rehearsal['n']
                expected=Counter(rehearsal['audit'])
                expected.pop('reviews')
                if 'window_end' in expected: expected['month_end']=expected.pop('window_end')
                assert expected==Counter(mon['audit'])
                assert bool(rehearsal['unresolved'])==(mon['net'] is None)
                if rehearsal['unresolved']:
                    found=rehearsal['unresolved']
                    expected_gap=dict(symbol=found['asset'],month=start,entry=found['entry'],ticket=found['size'],unknown=found['unknown'])
                    assert account['first_gap']==expected_gap and j==len(reports)-1
            for sale in piece:
                review,sym,a,b,kind,arm,ticket,gain,balance,reserve,cost=sale
                assert arm==chosen and utc(start)<=review<a<=b<utc(end) and a-review==3600
                assert review%21600==0 and (not cursor or review>trades[cursor-1][3])
                assert a+holds[arm-1]*3600<utc(end)
                assert (kind=='stop' and b-a<holds[arm-1]*3600) or (kind=='time' and b-a==holds[arm-1]*3600)
                if policy=='exclude': assert sym!='ZECUSDT'
                expected_ticket=min(620000,(min((cash-locked)//10,820000)-2*terms[tag][1])//10000*10000)
                assert ticket==expected_ticket and 420000<=ticket<=620000 and cost>=0
                cash+=gain
                high=max(cash,high)
                under=max(under,high-cash)
                assert cash==balance and locked<=reserve<=cash and 0<=reserve-locked<=max(gain,0)
                locked=reserve
                cursor+=1
            events.update(mon['audit'])
            assert mon['settled']==cash and mon['held']==locked
            assert mon['net'] is None or mon['net']==cash-beginning
            total['months_in_account_records']+=1
        gap=account['first_gap']
        if gap is not None:
            assert account['net'] is None and account['without_trade'] is None and account['without_month'] is None
            assert reports[-1]['net'] is None and reports[-1]['audit']['unpriced']==1
            assert all(r[3]<gap['entry']<gap['unknown'] for r in trades)
            assert account['month_count']==len(reports)-1
            open_ticket=gap['ticket']
            fee=terms[tag][1]
            halts.append(dict(basket=g,policy=policy,cost=tag,split=split,first_gap_month=gap['month'],
                asset=gap['symbol'],entry=stamp(gap['entry']),missing=stamp(gap['unknown']),
                balance_after_last_closed_sale=cash,held=locked,ticket=open_ticket,
                spendable_growth_if_two_fixed_fees_reserved=cash-locked-open_ticket-2*fee,
                last_priced_month=reports[-2]['month'],unused_schedule_dates=len(seen)-len(reports)))
            total['unresolved_accounts']+=1
        else:
            assert account['net']==cash-8000000 and len(reports)==len(seen)==account['month_count']
            assert account['without_trade']==account['net']-max([0]+[r[7] for r in trades])
            assert account['without_month']==account['net']-max([0]+[r['net'] for r in reports])
            total['completed_accounts']+=1
        assert len(trades)==cursor==account['closes']
        assert high==account['settled_high'] and locked==account['locked'] and under==account['draw']
        assert events==Counter(account['events']) and events['cash_month']==account['skip']
        assert sum(r[10] for r in trades)==account['cost'] and account['closed_net']==cash-8000000
        total['trade_rows_including_repeated_cases']+=cursor
        total['accounts']+=1
        if high>=16000000: total['reached_16']+=1
        rows.append({'basket':g,'policy':policy,'cost':tag,'split':split,'closes':cursor,
                     'months_priced':account['month_count'],'months_fully_idle':account['skip'],
                     'cash_after_closed_sales':cash,'net':account['net'],'draw':under,'locked':locked,'high':high,
                     'not_priced':int(bool(gap)),'without_best_sale':account['without_trade'],'without_best_month':account['without_month']})
    relative={}
    for policy in roster:
        std,stress,lower=[data[(policy,t,'no_split')] for t in terms]
        n=std['net']
        refs={'cash':0,'sol':packet['sol']['standard'],'fixed':data['fixed','standard','no_split']['net'],
              'leader':data['leader','standard','no_split']['net'],'positive':data['positive','standard','no_split']['net']}
        differences={k:n-v if n is not None and v is not None else None for k,v in refs.items()}
        flags={'complete':n is not None and stress['net'] is not None,'history':std['closes']>=100,
               'beats_cash':(n or 0)>0,'beats_fixed':(differences['fixed'] or 0)>0,'beats_sol':(differences['sol'] or 0)>0,
               'omit_best':(std['without_trade'] or 0)>0,'omit_month':(std['without_month'] or 0)>0,'resilient':(stress['net'] or 0)>0}
        passed=all(flags.values())
        assert packet['tests'][policy]==dict(vs=differences,tests=flags,research_only=passed)
        tests.append({'basket':g,'policy':policy,'standard':n,'stress':stress['net'],'lower':lower['net'],'closed':std['closes'],
            'unpriced':bool(std['first_gap']),'vs_cash':differences['cash'],'vs_sol':differences['sol'],'vs_fixed':differences['fixed'],
            'vs_leader':differences['leader'],'vs_positive':differences['positive'],
            'without_best':std['without_trade'],'without_month':std['without_month'],'passes':passed,
            'failed_checks':' '.join(k for k,ok in flags.items() if not ok)})
        relative[policy]=dict(standard=n,stress=stress['net'],lower=lower['net'],vs=differences,passes=passed)
    return {'checks':dict(total),'max_settled_high':max(a['settled_high'] for a in data.values()),
            'max_locked':max(a['locked'] for a in data.values()),'sol_entry_utc':stamp(packet_time[0]),
            'sol_exit_utc':stamp(packet_time[1]),'sol':packet['sol'],'relative':relative}
def main():
    receipt={'source_checks':check_sources(),'scope':'PIP-30/31 historical simulation only. USD amounts are microdollars. No live execution or authorization.',
             'audit_workers':[{'role':'dates, exclusions, eligibility, historical cutoffs','agent':'/root/race_review_dec27','folder':'teams/selection_review'},
                              {'role':'independent account arithmetic and execution sensitivities','agent':'/root/race_review_dec27/selection_cash','folder':'teams/selection_review/cash'}],
             'baskets':{}}
    original=read(RUN/'results.json')
    assert original['protocol']==PIN and set(original['outcome'])==set(groups)
    details=[]; gaps=[]; date_rows=[]; candidate_rows=[]; disallowed=[]; bans=[]; paths=[]; tests=[]; halts=[]
    for g in groups:
        hist,recon=rehearse(g,details,gaps)
        packet=original['outcome'][g]
        dated,recomputed=dated_results(g,hist,packet,date_rows,candidate_rows,disallowed,bans)
        chronology=guard_tests(g,hist,packet['months'])
        compared=inspect_accounts(g,packet,hist,recomputed,paths,tests,halts)
        receipt['baskets'][g]={'rehearsals':recon,'date_checks':dated,'leakage_and_boundaries':chronology,'accounts':compared}
    shortlist=[p for p in modes[:-1] if all(receipt['baskets'][g]['accounts']['relative'][p]['passes'] for g in groups)]
    assert original['research_shortlist']==shortlist
    receipt['cross_basket_shortlist']=shortlist
    assert len(date_rows)==35 and len(candidate_rows)==420 and len(paths)==225 and len(details)==1764
    cases={'dates.csv':date_rows,'ranking.csv':candidate_rows,'rehearsals.csv':details,'suspensions.csv':bans,'rehearsal_gaps.csv':gaps,
           'disqualifications.csv':disallowed,'open_positions.csv':halts,'accounts.csv':paths,'comparisons.csv':tests}
    for filename,rows in cases.items(): export(filename,rows)
    receipt['row_counts']={k:len(rows) for k,rows in cases.items()}
    receipt['hashes']={f:h(HOME/f) for f in [*cases,'workers.csv','audit.py','rehearsals.py','date_checks.py']}
    receipt['hashes']['cash_receipt']=h(HOME/'cash/receipt.json') if (HOME/'cash/receipt.json').is_file() else None
    write('receipt.json',receipt)
    print('Counts',receipt['row_counts'],'shortlist',shortlist)
    print('Run',h(HOME/'receipt.json'))
    print('Comparison',[(k,v['accounts']['checks']) for k,v in receipt['baskets'].items()])
    print('Suspension cost',sum(x['retire_minus_positive'] for x in bans if x['basket']=='majors'))
    print('Monthly active sensitivity',[(r['basket'],r['asof'],r['positive'],r['posthoc_active_every_month_positive']) for r in date_rows if r['positive']!=r['posthoc_active_every_month_positive']])
if __name__=='__main__':
    main()

