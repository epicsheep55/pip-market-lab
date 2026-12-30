"""Read-only verification of the sealed three-day holding period, cash and attribution."""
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
AGREEMENT='8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb'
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
    for label,source in [('PIP-388',book),('PIP-426',trial)]:
        row,=[r for r in read(HERE/'residual/Repeated.csv') if (r['strategy'],r['feed'],r['micro'])==(label,f,m)]
        full=source['Sales']['full',f,m]
        late=source['Sales']['restart',f,m]
        common=full.keys()&late.keys()
        assert len(common)==int(row['repeated']) and total(late[t] for t in common)==D(row['repeated_net'])
        for t in common:
            assert all(v==full[t][n] for n,v in late[t].items() if n not in ('settled','window'))
        if label=='PIP-426' and w=='restart':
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


def verify(mode='check'):
    assert sha(HERE/'Agreement.json')==AGREEMENT
    verified_outputs={
        "residual/Attribution.csv": "5732024d9c5ba107805a76a87ca2a239a933fb62679d49c2efdea074cef98330",
        "residual/Bridge.csv": "615fc20b6000f2fa74ae0afcb458c2ace500f91774391918ac0fc9687c00bb19",
        "residual/Checks.csv": "abc641e58fd7ad2eb4e56fe745c93e3847ca9d62c476083fd02bee6334c9e23c",
        "residual/Exits.csv": "58e4819d2f7a6e8dd51c47d98364fec93c1035dbfed56598cfc9b362962dfdc1",
        "residual/Reasons.csv": "9b73b780f573daaaf94f8f5ead91fe820137141370fa6709edfb0e1f148229b8",
        "residual/Repeated.csv": "5d5e8c49866b071fc21bef2c1793b2f8eaea2b9ef0924b8ebc51c33d43c8178c",
        "residual/Symbols.csv": "f406f273ce7da7d34bd947385086fc0ee2ea925ed55f991f35cd0fe080dc6162",
        "expansion/Coins.csv": "c3a0fd4568971e428fdec336cfedc4d63e68cca02249c0c6b9918488edff1b38",
        "expansion/Displacements.csv": "36991ce57338c9e6cc3af97459791d7c1c9a98fc037879d00efb028035067a66",
        "expansion/Funnel.csv": "eab2fe209a92fcad9e5e7fdff27b0ed0e8854625541b5461956af564fb1b5031",
        "expansion/Transitions.csv": "52a12d1d777f3d6653043b43a5f8f6a17eb1a328fee125e9cb80646bda27c65f",
        "expansion/Turnover.csv": "45d6b6cb321efb42293f21d7d280694e47b3d5321aff030368bdd808145b5793"
    }
    for n,h in verified_outputs.items():
        assert sha(HERE/n)==h,n
    info=ledger['reconcile']()
    rebuilt=runpy.run_path(str(HERE/'breadth/reconstruct.py'))['main']()
    assert rebuilt==load(HERE/'breadth/Receipt.json')
    out=summary(info,mode!='check')
    if mode=='summary':
        print(*map(formatted,out),sep='\n')
        return
    review=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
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
    doc=dict(study='PIP-426',predecessor='PIP-388',historical=True,post_hoc_exploratory=True,
             owners=OWNERS,files=files,verified=info['verified'],passed=info['passed'],agreement=AGREEMENT,
             freeze=info['freeze'],cases_passed=info['cases_passed'],matching_diagnostics=3896,
             original_days=487,restart_days=122,matching_choices=info['schedule'],reused_sales=sum(r['repeated'] for r in out),
             distinct_hours=42792,appointments=info['prices'],changed_reviews=sum(int(r['changed']) for r in out),
             cases=8,monthly_rows=80,entry_delay_hours=1,hold_hours=72,fees=[0,200],key=['window','feed','micro'],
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
