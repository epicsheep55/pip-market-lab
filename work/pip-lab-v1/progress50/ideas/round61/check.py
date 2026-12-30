"""Read-only verification of the sealed two-day holding period, cash and attribution."""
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
AGREEMENT='5196d7631b49e0998d108d497fa9cc6f977883530d6b433fc1d794a3f31b8d2f'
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
    for label,source in [('PIP-388',book),('PIP-433',trial)]:
        row,=[r for r in read(HERE/'residual/Repeated.csv') if (r['strategy'],r['feed'],r['micro'])==(label,f,m)]
        full=source['Sales']['full',f,m]
        late=source['Sales']['restart',f,m]
        common=full.keys()&late.keys()
        assert len(common)==int(row['repeated']) and total(late[t] for t in common)==D(row['repeated_net'])
        for t in common:
            assert all(v==full[t][n] for n,v in late[t].items() if n not in ('settled','window'))
        if label=='PIP-433' and w=='restart':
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


def durations(create):
    # Reconcile all three unmodified books to a single table without pricing again.
    book={}
    passes={}
    released=read(HERE/'residual/Horizons.csv')
    assert len(released)==24
    horizons={(key(r),int(r['hours'])):r for r in released}
    summary=[]
    for hours,label,folder in [(24,'PIP-388',OLD),(48,'PIP-433',HERE),(72,'PIP-426',ledger['shared']['LONG'])]:
        data={n:grouped(folder,n) for n in ledger['FIELDS']}
        book[hours]=data
        passes[str(hours)]=0
        for k in CASES:
            values=list(data['Sales'][k].values())
            a=data['Accounts'][k]['']
            row=horizons[k,hours]
            assert row['strategy']==label
            assert not int(a['missing']) and not int(a['unresolved'])
            cost=total(values,'gross')-total(values)
            fixed=len(values)*D(k[2])/500000
            best=max(D(0),*(D(r['net']) for r in values))
            calendar=Counter()
            coins=Counter()
            low=0
            stops=0
            for lot in values:
                utc=stamp(lot['decision'])
                assert stamp(lot['entry'])==utc+HOUR and utc+(1+hours)*HOUR<ledger['END']
                duration=(stamp(lot['exit'])-stamp(lot['entry']))//HOUR
                assert 0<=duration<=hours and (duration==hours)==(lot['reason']=='time')
                low+=duration
                stops+=int(duration<hours)
                assert D(lot['net'])==D(lot['credit'])-D(lot['debit'])
                calendar[lot['exit'][:7]]+=D(lot['net'])
                coins[lot['symbol']]+=D(lot['net'])
            cash=D(8)+total(values)
            strongest=max(D(0),*coins.values())
            peak=max(D(0),*calendar.values())
            top=min((s for s,v in coins.items() if v==strongest and v>0),default='')
            month=min((s for s,v in calendar.items() if v==peak and v>0),default='')
            assert row['top']==a['top']==top and row['best_month']==month
            assert total(values)==sum(coins.values())==sum(calendar.values())
            factors=dict(sales=len(values),stops=stops,debit=total(values,'debit'),debit_over_start=total(values,'debit')/8,
                         gross=total(values,'gross'),fixed=fixed,other_cost=cost-fixed,cost=cost,
                         net=cash-8,cash=cash,daily=D(a['control']),passive=D(a['passive']),best=best,
                         no_best=cash-best,top_net=strongest,no_asset=cash-strongest,
                         zec_count=sum(r['symbol']=='ZEC' for r in values),zec_net=coins['ZEC'],
                         no_zec=cash-coins['ZEC'],month_net=peak,no_month=cash-peak,
                         empty_months=(16 if k[0]=='full' else 4)-len(calendar))
            ok=cash>max(D('8'),D(a['control']),D(a['passive']))
            if k[0]=='full':
                ok=ok and len(values)>=100 and cash-best>8 and cash-strongest>8
            assert int(row['passed'])==int(ok)
            passes[str(hours)]+=int(ok)
            for col,v in factors.items():
                assert D(row[col])==v,(k,hours,col,row[col],v)
                if col in a and col not in ('best','debit','top_net','zec_net','net'):
                    assert D(a[col])==v,(k,hours,col)
            assert D(a['control'])==D(book[24]['Accounts'][k]['']['control'])
            assert D(a['passive'])==D(book[24]['Accounts'][k]['']['passive'])
            assert all(r['symbol']==book[24]['Reviews'][k][t]['symbol'] for t,r in data['Reviews'][k].items())
            summary.append(dict(window=k[0],feed=k[1],micro=k[2],hours=hours,strategy=label,**factors,
                                top=top,best_month=month,hours_low=low,hours_high=low+stops,passed=int(ok)))
    movements=[]
    for k in CASES:
        pair,=subset('expansion/Pair72.csv',k)
        for start,end in ((24,48),(48,72),(24,72)):
            x,y=book[start]['Sales'][k],book[end]['Sales'][k]
            shared=x.keys()&y.keys()
            assert all(x[t]['symbol']==y[t]['symbol'] and x[t]['entry']==y[t]['entry'] for t in shared)
            if (start,end)==(48,72):
                for col,v in [('sales48',len(x)),('sales72',len(y)),('shared',len(shared)),
                              ('removed',len(x)-len(shared)),('added',len(y)-len(shared))]:
                    assert int(pair[col])==v
            gain=total(y.values())-total(x.values())
            gross=total(y.values(),'gross')-total(x.values(),'gross')
            changed=total(y[t] for t in shared)-total(x[t] for t in shared)
            lost=-total(x[t] for t in x.keys()-shared)
            added=total(y[t] for t in y.keys()-shared)
            assert gain==changed+lost+added
            movements.append(dict(window=k[0],feed=k[1],micro=k[2],from_hours=start,to_hours=end,
                shared=len(shared),removed=len(x)-len(shared),added=len(y)-len(shared),
                gross_change=gross,cost_saving=gain-gross,net_change=gain,
                changed_shared_net=changed,removed_net_effect=lost,added_net_effect=added))
    emit('Durations.csv',summary,create)
    emit('Changes.csv',movements,create)
    return passes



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


def compact_rows():
    rows=read(HERE/'Durations.csv')
    result=[]
    for window,feed,m in CASES[::2]:
        for h in ('24','48','72'):
            pair=[r for r in rows if r['window']==window and r['feed']==feed and r['hours']==h]
            low,high=sorted(pair,key=lambda r:int(r['micro']))
            assert low['sales']==high['sales'] and low['stops']==high['stops']
            labels=[window.title(),{'kucoin':'KuCoin','binance':'Binance'}[feed],h,low['sales'],low['stops']]
            for col in ('debit','cost','cash','no_best','no_asset'):
                digits=2 if col=='debit' else 4
                labels.append(' / '.join(format(D(r[col]),'.'+str(digits)+'f') for r in (low,high)))
            result.append('| '+' | '.join(labels)+' |')
    return result


def verify(mode='check'):
    assert sha(HERE/'Agreement.json')==AGREEMENT
    verified_outputs={
        "residual/Attribution.csv": "700094c649b707e7c565ae1752f17558e9cbd88e7bbfd0090ea0b16d077aeec9",
        "residual/Bridge.csv": "6de88ce913367a7ca4f54b14d3789b817e39a0d1d8c3b7da01d7f9cb97da64e4",
        "residual/Checks.csv": "b4a6419b604bb02ff7feea69591d0b2ff07e551440ea3c80730b29bfacbea580",
        "residual/Exits.csv": "0fc58e07ae89dde878c5d1299dbb1ea0f9f70d59b749dc9a4a563c5a155d7123",
        "residual/Horizons.csv": "15c42bb4ec8120a0397c9efb9680081f764409ded4190b36231b8accc93a454b",
        "residual/Reasons.csv": "7e16b02e762956e1b84dc37f8a7df9c9f65deee1786d04d72a30fdc8e5858a00",
        "residual/Repeated.csv": "03f2d8e50373cc8fc143501156808257bdbd876c4a86be2c8d0a1d62ffe73cae",
        "residual/Symbols.csv": "e64c636ec1655218e738e590a8c05312ea3d567a0db7bf29c2ff894eabff0cac",
        "expansion/Coins.csv": "6a6b475d94af580f056da51eef207be96fff5eba1505d41fc7b0589c61ee0854",
        "expansion/Displacements.csv": "71c5aa8209be9792a8e8a7ec16dd5acb1eb5132d427e6b31ca35bad2f2a6b7ae",
        "expansion/Funnel.csv": "a54f01d7c87dfb0783f7ffa47270ffbe3abbeb87449df048e86df7fe4cd0d2cb",
        "expansion/Pair72.csv": "fadf97d601c7826fd364c120f24944e5a418e05800d5ed4422aa1ce6eff77464",
        "expansion/Transitions.csv": "ead3e901b72c3d829c42f8a724aba875d29d9cd3fe87f7445779a3c19190721e",
        "expansion/Turnover.csv": "73aee6b82b201fadabbd24040b5861dc9292af66b10c57497903a5016709935c"
    }
    for n,h in verified_outputs.items():
        assert sha(HERE/n)==h,n
    info=ledger['reconcile']()
    rebuilt=runpy.run_path(str(HERE/'breadth/reconstruct.py'))['main']()
    assert rebuilt==load(HERE/'breadth/Receipt.json')
    out=summary(info,mode!='check')
    duration_totals=durations(mode!='check')
    if mode=='summary':
        print(*map(formatted,out),sep='\n')
        return
    review=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    assert all(row in review for row in compact_rows())
    for x in out:
        assert formatted(x) in review
    owners=(HERE/'Owners.md').read_text(encoding='utf-8')
    assert len(OWNERS)==len(set(OWNERS))==10 and all('| '+s+' |' in owners for s in OWNERS)
    for path in HERE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if link!='Release.json':
                assert (path.parent/link).exists(),(path,link)
    files={f.relative_to(HERE).as_posix():sha(f) for f in sorted(HERE.rglob('*'))
           if f.is_file() and f.name!='Release.json'}
    full=[r for r in out if r['window']=='full']
    doc=dict(study='PIP-433',predecessor='PIP-388',historical=True,post_hoc_exploratory=True,
             owners=OWNERS,files=files,verified=info['verified'],passed=info['passed'],agreement=AGREEMENT,
             freeze=info['freeze'],cases_passed=info['cases_passed'],matching_diagnostics=3896,
             durations=[24,48,72],longer_comparator=ledger['shared']['LONG_SHA'],duration_records=24,
             duration_passes=duration_totals,original_days=487,restart_days=122,matching_choices=info['schedule'],reused_sales=sum(r['repeated'] for r in out),
             distinct_hours=32572,appointments=info['prices'],changed_reviews=sum(int(r['changed']) for r in out),
             cases=8,monthly_rows=80,entry_delay_hours=1,hold_hours=48,fees=[0,200],key=['window','feed','micro'],
             full_beat_prior=sum(D(r['delta'])>0 for r in full),full_beat_daily=sum(D(r['daily_delta'])>0 for r in full),
             full_above_cash_no_asset=sum(D(r['no_asset'])>8 for r in full),above_cash=sum(D(r['cash'])>8 for r in out),
             above_SOL=sum(D(r['cash'])>D(r['passive']) for r in out),missing=0,unresolved=0,
             met_full_100_sale_minimum=sum(int(r['sales'])>=100 for r in full),
             lower_costs=sum(D(r['cost_saving'])>0 for r in out),evidence_is_overlapping=True,
             accepted_for_live_use=False,new_market_evidence=0)
    print('Release.json',save('Release.json',pack(doc),mode=='create'))
    print('Evidence verification passed. Economic criteria met:',info['passed'])


if __name__=='__main__':
    if sys.argv[1:]:
        raise SystemExit('Use Python 3.12 -B -I -S check.py')
    verify()
