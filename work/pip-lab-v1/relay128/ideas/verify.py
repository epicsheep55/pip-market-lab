"""Verify the precommitted 24/72-hour choice, cash and attribution."""
from collections import Counter
from decimal import Decimal as D,ROUND_CEILING
from fractions import Fraction as F
from io import StringIO
from pathlib import Path
import csv,re,runpy,sys

HERE=Path(__file__).resolve().parent
ledger=runpy.run_path(str(HERE/'reconcile.py'))
read,sha,key,load,pack,save,grouped,OLD,SOURCE,CASES,stamp,HOUR=(
    ledger[n] for n in ('read','sha','key','load','pack','save','grouped','OLD','SOURCE','CASES','stamp','HOUR'))
AGREEMENT='695ea17e93b18e7a034bd4ea28aa9576a4865d387b4545e98c291e35a98f4bd0'
OWNERS='ideas steady breadth dip downside recovery retest critic residual expansion'.split()
STATES='blank busy late close open bought'.split()


def emit(name,rows,create):
    stream=StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    print(name,save(name,stream.getvalue().encode('ascii'),create))


def total(rows,col='net'):
    return sum((D(r[col]) for r in rows),D(0))


def subset(path,k):
    return [r for r in read(HERE/path) if key(r)==k]


def matched(book,trial,k):
    repeated=0
    w,f,m=k
    for label,source in [('PIP-388',book),('PIP-440',trial)]:
        row,=[r for r in read(HERE/'residual/Repeated.csv') if (r['strategy'],r['feed'],r['micro'])==(label,f,m)]
        full=source['Sales']['full',f,m]
        late=source['Sales']['restart',f,m]
        common=full.keys()&late.keys()
        assert len(common)==int(row['repeated']) and total(late[t] for t in common)==D(row['repeated_net'])
        for t in common:
            assert all(v==full[t][n] for n,v in late[t].items() if n not in ('settled','window'))
        if label=='PIP-440' and w=='restart':
            repeated=len(common)
    return repeated


def channel(k,old,new):
    a,b=old['Reviews'][k],new['Reviews'][k]
    assert list(a)==list(b) and all(a[t]['symbol']==b[t]['symbol'] for t in a)
    flow,=subset('expansion/Funnel.csv',k)
    matrix=subset('expansion/Transitions.csv',k)
    changes={r['decision']:r for r in subset('expansion/Displacements.csv',k)}
    journey=Counter((a[t]['status'],b[t]['status']) for t in a)
    assert len(matrix)==36 and len({(r['original'],r['delayed']) for r in matrix})==36
    assert all(journey[r['original'],r['delayed']]==int(r['reviews']) for r in matrix)
    assert changes.keys()=={t for t in a if a[t]['status']!=b[t]['status']}
    assert len(changes)==int(flow['changed'])
    for t,change in changes.items():
        assert (change['symbol'],change['original'],change['delayed'])==(a[t]['symbol'],a[t]['status'],b[t]['status'])
        if change['delayed']=='busy':
            held=new['Sales'][k][change['delayed_blocker']]
            assert held['entry']<t<=held['exit']==change['delayed_exit'] and held['symbol']==change['delayed_held']
        if change['original']=='busy':
            held=old['Sales'][k][change['original_blocker']]
            assert held['entry']<t<=held['exit']==change['original_exit'] and held['symbol']==change['original_held']
        root=change['root_decision']
        if change['root_cause'] in ('shared_stop','shared_expiry'):
            assert root<t and root in old['Sales'][k] and root in new['Sales'][k]
            assert old['Sales'][k][root]['exit']<new['Sales'][k][root]['exit']
    coins=subset('expansion/Coins.csv',k)
    assert len(coins)==7
    for prefix,source in [('original_',old),('delayed_',new)]:
        events=source['Reviews'][k]
        sales=source['Sales'][k]
        statuses=Counter(r['status'] for r in events.values())
        assert all(int(flow[prefix+s])==statuses[s] for s in STATES)
        assert int(flow[prefix+'nominations'])==len(events)-statuses['blank']
        assert D(flow[prefix+'debit'])==total(sales.values(),'debit')
        for row in coins:
            symbol=row['symbol']
            values=[r for r in sales.values() if r['symbol']==symbol]
            assert D(row[prefix+'net'])==total(values)
            assert D(row[prefix+'debit'])==total(values,'debit')
            assert int(row[prefix+'bought'])==len(values)
    return flow


def effects(k,a,b,detail):
    union=a.keys()|b.keys()
    times=a.keys()&b.keys()
    effect,=subset('residual/Attribution.csv',k)
    qty=price=savings=F(0)
    moved=0
    for t in times:
        x,y=a[t],b[t]
        assert stamp(y['entry'])==stamp(x['entry']) and y['symbol']==x['symbol']
        q0,q1=F(x['units']),F(y['units'])
        gross0,gross1=F(x['gross']),F(y['gross'])
        price+=q0*gross1/q1-gross0
        qty+=gross1*(1-q0/q1)
        savings+=gross0-F(x['net'])-gross1+F(y['net'])
        moved+=int(x['reason']==y['reason']=='stop' and x['exit']!=y['exit'])
    assert moved==int(effect['moved_stops'])==0
    for col,n in [('price_effect',price),('quantity_effect',qty),('cost_effect',savings)]:
        assert F(effect[col+'_exact'])==n==F(effect[col])
    assert price+qty+savings==F(effect['shared_delta'])
    assert total(b[t] for t in b.keys()-times)==D(effect['added_delta'])
    assert -total(a[t] for t in a.keys()-times)==D(effect['lost_delta'])
    assert total(b.values())-total(a.values())==D(effect['total_delta'])==D(detail['delta'])
    assert F(effect['total_delta'])==price+qty+savings+F(effect['added_delta'])+F(effect['lost_delta'])
    assert len(times)==int(effect['shared'])==detail['shared']
    assert len(a)-len(times)==int(effect['lost'])==detail['removed']
    assert len(b)-len(times)==int(effect['added'])==detail['added']
    assert sum(D(a[t]['units'])!=D(b[t]['units']) for t in times)==int(effect['resized'])
    for path,fields in [('Symbols.csv',('symbol',)),('Exits.csv',('old_exit','new_exit'))]:
        labels=subset('residual/'+path,k)
        assert len(labels)==(7 if len(fields)==1 else 8)
        for r in labels:
            if len(fields)==1:
                hits={t for t in union if (a.get(t) or b[t])['symbol']==r['symbol']}
            else:
                hits={t for t in union if (a.get(t,{}).get('reason','absent'),b.get(t,{}).get('reason','absent'))==(r['old_exit'],r['new_exit'])}
            assert len(hits&times)==int(r['shared'])
            assert total(a[t] for t in hits if t in a)==D(r['old_net'])
            assert total(b[t] for t in hits if t in b)==D(r['new_net'])
            assert D(r['new_net'])-D(r['old_net'])==D(r['total_delta'])
    return effect


def months(k,book,trial,detail):
    prior=[r for r in read(OLD/'Monthly.csv') if key(r)==k]
    other={r['month']:r for r in subset('critic/Months.csv',k)}
    assert len(prior)==len(other)==(16 if k[0]=='full' else 4)
    rows=[]
    for r in prior:
        month=r['month']
        row=dict(window=k[0],feed=k[1],micro=k[2],month=month,daily_net=r['old_net'])
        for side,source in [('original',book),('delayed',trial)]:
            trades=list(source['Sales'][k].values())
            closed=[s for s in trades if s['exit'][:7]==month]
            entries=[s for s in trades if s['entry'][:7]==month]
            incoming=[s for s in trades if s['entry'][:7]<month<=s['exit'][:7]]
            outgoing=[s for s in trades if s['entry'][:7]<=month<s['exit'][:7]]
            closings=total(closed,'credit')-total(closed,'debit')
            assert closings==total(closed)
            carry_in=total(incoming,'debit')
            carry_out=total(outgoing,'debit')
            assert total(closed,'credit')-total(entries,'debit')==closings+carry_in-carry_out
            row.update({side+'_sales':len(closed),side+'_net':closings,
                        side+'_debit_in':carry_in,side+'_debit_out':carry_out})
        assert row['original_net']==D(r['new_net']) and row['original_sales']==int(r['new_sales'])
        assert row['delayed_net']==D(other[month]['net']) and row['delayed_sales']==int(other[month]['sales'])
        row['delta']=row['delayed_net']-row['original_net']
        rows.append(row)
    assert total(rows,'delta')==D(detail['delta'])
    assert total(rows,'delayed_net')-total(rows,'daily_net')==D(detail['daily_delta'])
    return rows


def turnover(k,before,after,old,new):
    view,=subset('expansion/Turnover.csv',k)
    bridge,=subset('residual/Bridge.csv',k)
    base,newer=before.keys(),after.keys()
    groups={'shared':base&newer,'lost':base-newer,'added':newer-base}
    for slot,book,a,name in [('original_',before,old,'old_'),('delayed_',after,new,'new_')]:
        lower=sum((stamp(s['exit'])-stamp(s['entry']))//HOUR for s in book.values())
        stopped=sum(x['reason']=='stop' for x in book.values())
        assert lower==int(view[slot+'hours_low']) and lower+stopped==int(view[slot+'hours_high'])
        fee=D(k[2])/1000000
        assert D(view[slot+'net'])==D(a['cash'])-8
        assert int(view[slot+'sales'])==len(book) and D(view[slot+'debit'])==total(book.values(),'debit')
        assert D(view[slot+'costs'])==D(a['cost'])
        assert D(bridge[name+'fixed'])==2*len(book)*fee
        assert D(bridge[name+'other_cost'])+2*len(book)*fee==D(a['cost'])
        assert D(bridge[name+'debit'])==D(view[slot+'debit']) and int(bridge[name+'sales'])==len(book)
        for col in ('gross','cost','cash'):
            assert D(bridge[name+col])==D(a[col])
    assert D(view['gross_change'])==D(bridge['gross_delta'])==D(new['gross'])-D(old['gross'])
    assert D(view['cost_saving'])==-D(bridge['cost_delta'])==D(old['cost'])-D(new['cost'])
    assert D(view['net_change'])==D(bridge['cash_delta'])==D(new['cash'])-D(old['cash'])
    assert D(view['net_change'])==D(view['gross_change'])+D(view['cost_saving'])
    reasons=subset('residual/Reasons.csv',k)
    for group,times in groups.items():
        delta=total(after[t] for t in times if t in after)-total(before[t] for t in times if t in before)
        gross=total((after[t] for t in times if t in after),'gross')-total((before[t] for t in times if t in before),'gross')
        assert gross==D(bridge[group+'_gross_delta']) and delta-gross==D(bridge[group+'_cost_saving'])
        if group!='shared':
            rows=[r for r in reasons if r['change']==group]
            assert len(rows)==4 and sum(int(r['count']) for r in rows)==len(times)
            assert total(rows,'signed_delta')==delta and total(rows,'gross_delta')==gross
    return {name:view[name] for name in ('original_debit','delayed_debit','debit_change','gross_change',
            'cost_saving','original_hours_low','original_hours_high','delayed_hours_low','delayed_hours_high')}


def summary(info,create):
    old,trial=({n:grouped(p,n) for n in ledger['FIELDS']} for p in (OLD,HERE))
    out=[]
    cal=[]
    stops=[]
    for k in CASES:
        details=info['comparisons']['|'.join(k)]
        base=dict(window=k[0],feed=k[1],micro=k[2])
        a,b=old['Sales'][k],trial['Sales'][k]
        previous,current=old['Accounts'][k][''],trial['Accounts'][k]['']
        flow=channel(k,old,trial)
        effect=effects(k,a,b,details)
        for t in sorted(a.keys()|b.keys()):
            x,y=a.get(t,{}),b.get(t,{})
            if 'stop' in (x.get('reason'),y.get('reason')):
                stops.append(dict(**base,decision=t,symbol=(x or y)['symbol'],old_exit=x.get('exit',''),
                    new_exit=y.get('exit',''),old_reason=x.get('reason',''),new_reason=y.get('reason',''),
                    old_net=x.get('net',''),new_net=y.get('net',''),
                    delta=D(y.get('net',0))-D(x.get('net',0))))
        repeat=matched(old,trial,k)
        periods=months(k,old,trial,details)
        cal.extend(periods)
        item=dict(**base,days=details['days'],reviews=flow['reviews'],nominations=details['selected'],
            changed=flow['changed'],busy=flow['delayed_busy'],late=flow['delayed_late'],
            close=flow['delayed_close'],opening=flow['delayed_open'],repeated=repeat,
            sales=current['sales'],prior_sales=previous['sales'],cash=current['cash'],prior=previous['cash'],
            delta=details['delta'],daily=current['control'],daily_delta=details['daily_delta'],passive=current['passive'],
            gross=current['gross'],cost=current['cost'],prior_gross=previous['gross'],prior_cost=previous['cost'],
            net=D(current['cash'])-8,no_best=current['no_best'],top=current['top'],no_asset=current['no_asset'],
            no_zec=current['no_zec'],best_month=details['best_month'],no_month=details['no_month'],
            stops=current['stops'],prior_stops=previous['stops'],missing=current['missing'],unresolved=current['unresolved'],
            zec_purchases=sum(r['symbol']=='ZEC' for r in b.values()),
            changes_to_stop=sum(a[t]['reason']!=b[t]['reason'] for t in a.keys()&b.keys()),
            no_sale_months=details['empty_months'],positive_months=sum(r['delayed_net']>0 for r in periods),
            beat_prior_months=sum(r['delta']>0 for r in periods),
            beat_daily_months=sum(r['delayed_net']>D(r['daily_net']) for r in periods),
            failed=' '.join(sorted(n for n,ok in details['tests'].items() if not ok)))
        for name in ('shared','lost','added','price_effect','quantity_effect','cost_effect','shared_delta','added_delta',
                     'lost_delta','zec_delta','other_delta','resized','moved_stops'):
            item[name]=effect[name]
        assert D(item['delta'])==D(item['gross'])-D(item['prior_gross'])+D(item['prior_cost'])-D(item['cost'])
        item.update(turnover(k,a,b,previous,current))
        out.append(item)
    assert len(out)==8 and len(cal)==80 and all(int(r['changed'])>0 for r in out)
    emit('Summary.csv',out,create)
    emit('Monthly.csv',cal,create)
    emit('Stops.csv',stops,create)
    return out


def formatted(x):
    names=[x['window'].title(),{'kucoin':'KuCoin','binance':'Binance'}[x['feed']],
           'Extra' if x['micro']=='200' else 'Base',x['sales']]
    cols=('gross','cost','cash','prior','delta','daily','passive','no_best','no_asset','no_month')
    return '| '+' | '.join(names+[format(D(x[c]),'.4f') for c in cols])+' |'


def duration_checks(info,create):
    controls=read(ledger['shared']['MID']/'Durations.csv')
    rows={(key(x),int(x['hours'])):x for x in controls}
    assert len(rows)==len(controls)==24
    books={h:{n:grouped(path,n) for n in ledger['FIELDS']} for h,path in (
        (24,OLD),(48,ledger['shared']['MID']),(72,ledger['shared']['LONG']),(0,HERE))}
    by_date={(r['feed'],r['decision']):int(r['hours']) for r in read(HERE/'breadth/Schedule.csv') if r['symbol']}
    comparisons=[]
    data=[]
    cohorts=[]
    for k in CASES:
        w,f,m=k
        tag=dict(window=w,feed=f,micro=m)
        a=books[0]['Accounts'][k]['']
        new=books[0]['Sales'][k]
        before=books[24]['Sales'][k]
        branch={int(x['hours']):x for x in subset('expansion/Branches.csv',k)}
        assert set(branch)=={24,72}
        for h in (24,72):
            check=branch[h]
            dates={t for t in books[0]['Reviews'][k] if by_date.get((f,t))==h}
            assert len(dates)==int(check['nominations'])
            for name,side in [('original',24),('delayed',0)]:
                c=Counter(books[side]['Reviews'][k][t]['status'] for t in dates)
                assert all(c[s]==int(check[name+'_'+s]) for s in ('busy','late','close','open','bought'))
            same=dates&new.keys()&before.keys()
            assert int(check['shared'])==len(same)
            assert int(check['lost'])==len(dates&before.keys()-new.keys())
            assert int(check['gained'])==len(dates&new.keys()-before.keys())
            subset_lots=[new[t] for t in dates if t in new]
            direct=books[h]['Sales'][k]
            common=dates&new.keys()&direct.keys()
            for t in common:
                for field in ledger['FIELDS']['Sales'].split():
                    if field!='settled':
                        x,y=new[t][field],direct[t][field]
                        assert (x==y if field in ledger['TEXT'] else D(x)==D(y))
            assert sum(s['reason']=='stop' for s in subset_lots)==int(check['delayed_stops'])
            cohorts.append(dict(**tag,hours=h,named=len(dates),funded=len(subset_lots),
                match_same_fixed=len(common),gross=total(subset_lots,'gross'),cost=total(subset_lots,'gross')-total(subset_lots),
                net=total(subset_lots),zec=total(r for r in subset_lots if r['symbol']=='ZEC')))
        assert sum(x['net'] for x in cohorts[-2:])==D(a['cash'])-8
        assert sum(x['funded'] for x in cohorts[-2:])==len(new)
        for h in (24,48,72):
            prior=rows[k,h]
            old=books[h]['Sales'][k]
            b=books[h]['Accounts'][k]['']
            assert len(old)==int(b['sales'])==int(prior['sales'])
            assert D(b['cash'])==8+total(old.values())==D(prior['cash'])
            assert total(old.values(),'debit')==D(prior['debit'])
            assert all(D(b[col])==D(prior[col]) for col in ('gross','cost','no_asset','no_best','passive'))
            assert D(b['control'])==D(a['control'])==D(prior['daily'])
            assert D(b['passive'])==D(a['passive'])
            common=old.keys()&new.keys()
            lost=old.keys()-new.keys()
            gained=new.keys()-old.keys()
            altered=total(new[t] for t in common)-total(old[t] for t in common)
            added=total(new[t] for t in gained)
            removed=-total(old[t] for t in lost)
            saved=D(b['cost'])-D(a['cost'])
            gross_change=D(a['gross'])-D(b['gross'])
            delta=D(a['cash'])-D(b['cash'])
            assert delta==altered+added+removed==gross_change+saved
            comparisons.append(dict(**tag,fixed_hours=h,fixed_sales=len(old),sales=len(new),fixed_cash=b['cash'],
                cash=a['cash'],delta=delta,fixed_debit=prior['debit'],debit=total(new.values(),'debit'),
                gross_change=gross_change,cost_saving=saved,shared=len(common),lost=len(lost),added=len(gained),
                shared_net_change=altered,lost_net_effect=removed,added_net_effect=added,
                fixed_no_asset=b['no_asset'],no_asset=a['no_asset'],fixed_no_best=b['no_best'],no_best=a['no_best']))
        data.append(dict(**tag,short=cohorts[-2]['funded'],long=cohorts[-1]['funded'],sales=len(new),cash=a['cash'],
                         top=a['top'],no_asset=a['no_asset'],no_best=a['no_best'],daily=a['control'],passive=a['passive'],
                         vs_fixed={str(z['fixed_hours']):str(z['delta']) for z in comparisons[-3:]},
                         failures=[name for name,ok in info['comparisons']['|'.join(k)]['tests'].items() if not ok]))
    emit('Comparisons.csv',comparisons,create)
    emit('Branches.csv',cohorts,create)
    return data


def verify(mode='check'):
    assert sha(HERE/'Agreement.json')==AGREEMENT
    verified_outputs={
        "expansion/Branches.csv": "e1b86aa819ece29651a084257cbc2eef444d1c0160be3e52c2fb32b9666affba",
        "expansion/Coins.csv": "ddc34d8823890c8cf6436d4f6613575111779ba7a83738b36022643067ed151d",
        "expansion/Displacements.csv": "eb68474b8804263d848141f02a332cbac9959cfc91ed74c2bd4288808bbe0f1c",
        "expansion/Funnel.csv": "ddbaba55131fff5eecee74959dd19ae9e6646eb871b60f9cd6eb1d777536ea4e",
        "expansion/Transitions.csv": "522d901083e54319462e76594ecd71bedc2759937c5e5b51eb584d46c202e46e",
        "expansion/Turnover.csv": "04c1ce64f43bf39794e4b8d67857e4165c1bb4c98a2885eb82c5bd2857eb12e7",
        "residual/Attribution.csv": "a7b4e6c4e8fbc85b07e9f8e58e88f624087043aa08fa9bdffe70ac6a2ca57cb9",
        "residual/Bridge.csv": "949a5c8ad2789002736772eda83ee9fbe62a07c9b0956665a9a50377f76c4fbc",
        "residual/Checks.csv": "42cc392f27f06ba5be4f2ad24d9bd60abfc7e88d1948cb4f398751d430a6410d",
        "residual/Exits.csv": "46fd3902aa1e71a9b7a6afbcaa2e05a5ca00fbe5875543ebf6442f62538cfb60",
        "residual/Reasons.csv": "c36584f80e950683981cd41d3ef99cbd3913ac6e78e2d2e7e6841995e9782299",
        "residual/Repeated.csv": "a1f226de18f5f196af821672929b8682de9d36b040fa88fa8b4cce9d536bd3ef",
        "residual/Symbols.csv": "fb9505c837a9d88910d8bb2631db5b0fe7adb9bcf20596f88f846cc18a367700"
    }
    for n,h in verified_outputs.items():
        assert sha(HERE/n)==h,n
    info=ledger['reconcile']()
    rebuilt=runpy.run_path(str(HERE/'breadth/reconstruct.py'))['main']()
    assert rebuilt==load(HERE/'breadth/Receipt.json')
    out=summary(info,mode!='check')
    evidence=duration_checks(info,mode!='check')
    if mode=='summary':
        print(*map(formatted,out),sep='\n')
        return
    review=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    for x in out:
        assert formatted(x) in review
    owners=load(HERE/'Owners.json')
    assert len(owners)==len(OWNERS)==10 and set(OWNERS)=={v['id'] for v in owners}
    assert len({v['file'] for v in owners})==len({v['task'] for v in owners})==10
    for owner in owners:
        path=HERE/owner['file']
        assert path.is_file() and path.resolve().is_relative_to(HERE)
        assert owner['id']=='ideas' or path.parent==HERE/owner['id']
    for path in HERE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if link!='Result.json':
                assert (path.parent/link).exists(),(path,link)
    files={f.relative_to(HERE).as_posix():sha(f) for f in sorted(HERE.rglob('*'))
           if f.is_file() and f.name!='Result.json'}
    full=[r for r in out if r['window']=='full']
    doc=dict(study='PIP-440',predecessor='PIP-388',id='PIP-440',timing='at D on prior 24h closes',historical=True,post_hoc_exploratory=True,
             owners=OWNERS,owner_index=sha(HERE/'Owners.json'),files=files,verified=info['verified'],passed=info['passed'],agreement=AGREEMENT,
             freeze=info['freeze'],cases_passed=info['cases_passed'],matching_diagnostics=3896,
             original_days=487,restart_days=122,matching_choices=info['choices'],schedule=info['schedule'],reused_sales=sum(r['repeated'] for r in out),
             distinct_hours=32018,appointments=info['prices'],changed_reviews=sum(int(r['changed']) for r in out),
             cases=8,monthly_rows=80,entry_delay_hours=1,hold_hours=[24,72],fees=[0,200],key=['window','feed','micro'],
             full_beat_prior=sum(D(r['delta'])>0 for r in full),full_beat_daily=sum(D(r['daily_delta'])>0 for r in full),
             full_above_cash_no_asset=sum(D(r['no_asset'])>8 for r in full),above_cash=sum(D(r['cash'])>8 for r in out),
             above_SOL=sum(D(r['cash'])>D(r['passive']) for r in out),missing=0,unresolved=0,
             met_full_100_sale_minimum=sum(int(r['sales'])>=100 for r in full),
             lower_costs=sum(D(r['cost_saving'])>0 for r in out),evidence_is_overlapping=True,
             improved_on_24h_everywhere=all(D(r['delta'])>0 for r in out),
             case_results=evidence,decision='reject' if not info['passed'] else 'historical pass only',
             accepted_for_live_use=False,new_market_evidence=0)
    doc.update(disproof='Both full Binance accounts trailed daily and dropped below $8 without ZEC. Both Binance restarts lost money.',
        next_test='Check the same frozen rule on a later complete unseen period with prior definitions unchanged.',
        independent_critic='critic',fixed_24_improvements=sum(D(r['delta'])>0 for r in out),
        strongest_month_removed_above_cash=sum(D(r['no_month'])>8 for r in out))
    assert set(info['cases_passed'])=={'|'.join(k) for k in CASES if k[1]=='kucoin'}
    print('Result.json',save('Result.json',pack(doc),mode=='create'))
    print('Evidence verification passed. Economic criteria met:',info['passed'])


if __name__=='__main__':
    if sys.argv[1:]:
        raise SystemExit('Use Python 3.12 -B -I -S relay128/ideas/verify.py')
    verify()
