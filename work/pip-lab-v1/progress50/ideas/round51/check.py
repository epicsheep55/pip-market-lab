"""Read-only verification of the sealed one-hour timing change, cash and attribution."""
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
AGREEMENT='2a6628e8b74f1f2b499a4dbf777d179e14e4a57c87d1e15b3402781b30ec6dad'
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
    for label,source in [('PIP-388',book),('PIP-403',trial)]:
        row,=[r for r in read(HERE/'residual/Repeated.csv') if (r['strategy'],r['feed'],r['micro'])==(label,f,m)]
        full=source['Sales']['full',f,m]
        late=source['Sales']['restart',f,m]
        common=full.keys()&late.keys()
        assert len(common)==int(row['repeated']) and total(late[t] for t in common)==D(row['repeated_net'])
        for t in common:
            assert all(v==full[t][n] for n,v in late[t].items() if n not in ('settled','window'))
        if label=='PIP-403' and w=='restart':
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
            assert a[change['root_decision']]['status']=='open'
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
        assert stamp(y['entry'])==stamp(x['entry'])+HOUR and y['symbol']==x['symbol']
        q0,q1=F(x['units']),F(y['units'])
        gross0,gross1=F(x['gross']),F(y['gross'])
        price+=q0*gross1/q1-gross0
        qty+=gross1*(1-q0/q1)
        savings+=gross0-F(x['net'])-gross1+F(y['net'])
        moved+=int(x['reason']==y['reason']=='stop' and x['exit']!=y['exit'])
    assert moved==int(effect['moved_stops'])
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


def displacement_check():
    # The only changed admission. Check the economic boundary at both fee levels.
    prices=ledger['shared']['tape'](OLD/'critic/Hours.csv')
    later=ledger['shared']['tape'](HERE/'recovery/Hours.csv')
    rule=load(ledger['shared']['RULES'])['SOL']
    step,tick=D(rule['step']),D(rule['tick'])
    assert step==D('.001') and tick==D('.01')
    for hour,market,expected in [('13',prices,'0.41870'),('14',later,'0.42370')]:
        opening=market['binance','SOL','2025-09-03T'+hour+':00Z'][0]
        buy=(opening*D('1.001')/tick).to_integral_value(rounding=ROUND_CEILING)*tick
        assert buy*step*2==D(expected)
        for extra in [D(0),D('.0002')]:
            assert buy*step*2*D('1.001')+extra<=D('.62')<buy*step*3*D('1.001')+extra
            assert (buy*step*2>=D('.42'))==(hour=='14')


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
        out.append(item)
    assert len(out)==8 and len(cal)==80 and sum(int(r['changed']) for r in out)==4
    displacement_check()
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
    doc=dict(study='PIP-403',predecessor='PIP-388',historical=True,post_hoc_exploratory=True,
             owners=OWNERS,files=files,verified=info['verified'],passed=info['passed'],agreement=AGREEMENT,
             freeze=info['freeze'],cases_passed=info['cases_passed'],matching_diagnostics=3896,
             original_days=487,restart_days=122,matching_choices=info['schedule'],reused_sales=sum(r['repeated'] for r in out),
             distinct_hours=20126,appointments=info['prices'],changed_reviews=sum(int(r['changed']) for r in out),
             cases=8,monthly_rows=80,entry_delay_hours=2,hold_hours=24,fees=[0,200],key=['window','feed','micro'],
             full_beat_prior=sum(D(r['delta'])>0 for r in full),full_beat_daily=sum(D(r['daily_delta'])>0 for r in full),
             full_above_cash_no_asset=sum(D(r['no_asset'])>8 for r in full),above_cash=sum(D(r['cash'])>8 for r in out),
             above_SOL=sum(D(r['cash'])>D(r['passive']) for r in out),missing=0,unresolved=0,
             accepted_for_live_use=False,new_market_evidence=0)
    print('Release.json',save('Release.json',pack(doc),mode=='create'))
    print('Evidence verification passed. Economic criteria met:',info['passed'])


if __name__=='__main__':
    if sys.argv[1:]:
        raise SystemExit('Use Python 3.12 -B -I -S check.py')
    verify()
