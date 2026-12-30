"""Reconcile saved settled simulation comparisons without market loads, repricing or new decisions."""
from collections import Counter
from decimal import Decimal as D
from io import StringIO
from pathlib import Path
import csv
import re
import runpy
import sys

HERE=Path(__file__).resolve().parent
check=runpy.run_path(str(HERE/'reconcile.py'))
read,sha,key,pack,save,grouped,SOURCE,CASES=[check[x] for x in ('read','sha','key','pack','save','grouped','SOURCE','CASES')]
SEAL='2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a'
OWNERS=['ideas','steady','dip','breadth','downside','recovery','retest','critic','expansion','residual']


def table(name):
    rows=read(HERE/name)
    joined={key(row):row for row in rows}
    assert set(joined)==set(CASES) and len(rows)==len(CASES)
    return joined


def calendar(case,side,records,reviews,monthly,cash):
    rows=[r for r in monthly if key(r)==case]
    assert len(rows)==len({r['month'] for r in rows})==(16 if case[0]=='full' else 4)
    free=D(8)
    totals=Counter()
    for r in rows:
        m=r['month']
        bills=[s for s in records.values() if s['entry'][:7]==m]
        sales=[s for s in records.values() if s['exit'][:7]==m]
        incoming=[s for s in records.values() if s['entry'][:7]<m<=s['exit'][:7]]
        outgoing=[s for s in records.values() if s['entry'][:7]<=m<s['exit'][:7]]
        slots=[s for t,s in reviews.items() if t[:7]==m]
        signals=sum(bool(s['symbol']) for s in slots)
        credits=sum(D(s['credit']) for s in sales)
        debits=sum(D(s['debit']) for s in bills)
        net=sum(D(s['net']) for s in sales)
        values=dict(reviews=len(slots),signals=signals,buys=len(bills),sales=len(sales),
                    credits=credits,debits=debits,cash_start=free,cash_end=free+credits-debits,
                    net=net,debit_in=sum(D(s['debit']) for s in incoming),
                    debit_out=sum(D(s['debit']) for s in outgoing),no_signals=int(not signals),
                    no_sales=int(not sales),fully_idle=int(not bills and not incoming))
        assert len(slots)==int(r[side+'_days'])*4 and len(outgoing)<=1
        for col,value in values.items():
            assert D(r[side+'_'+col])==value,(case,side,m,col)
        free=values['cash_end']
        totals.update(months=1,positive_months=int(net>0),negative_months=int(net<0),
                      months_no_signal=values['no_signals'],months_no_sale=values['no_sales'],
                      idle_months=values['fully_idle'],boundary_lots=len(outgoing))
    assert free==D(cash)
    return dict(totals)


def output(name, rows, create):
    buffer=StringIO(newline='')
    writer=csv.DictWriter(buffer,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    print(name,save(name,buffer.getvalue().encode('ascii'),create))


def amounts(rows, field):
    return sum((D(x[field]) for x in rows),D(0))


def changes(case,old,new,effect,reasons,comparison):
    before,after=old['Sales'][case],new['Sales'][case]
    common=before.keys() & after.keys()
    same={t for t in common if before[t]['symbol']==after[t]['symbol']}
    groups=dict(common=same,substituted=common-same,removed=before.keys()-after.keys(),
                added=after.keys()-before.keys())
    change=D(0)
    for name,tags in groups.items():
        label='common_daily_lots' if name=='common' else name
        assert comparison[label]==int(effect[name])==len(tags)
        delta=amounts((after[t] for t in tags if t in after),'net')-amounts((before[t] for t in tags if t in before),'net')
        assert D(effect[name+'_delta'])==delta
        change+=delta
        if name in ('added','removed'):
            part=[r for r in reasons if key(r)==case and r['change']==name]
            assert len(part)==4 and sum(int(r['count']) for r in part)==len(tags)
            assert amounts(part,'signed_delta')==delta
            opposite=(new if name=='removed' else old)['Reviews'][case]
            base=before if name=='removed' else after
            for r in part:
                dates=[t for t in tags if opposite[t]['status']==r['other_review']]
                assert int(r['count'])==len(dates)
                assert int(r['same_coin'])==sum(opposite[t]['symbol']==base[t]['symbol'] for t in dates)
                assert int(r['different_coin'])==sum(bool(opposite[t]['symbol']) and opposite[t]['symbol']!=base[t]['symbol'] for t in dates)
                assert D(r['signed_delta'])==amounts((base[t] for t in dates),'net')*(-1 if name=='removed' else 1)
    assert change==D(effect['total_delta'])==D(comparison['delta'])
    assert D(effect['zec_delta'])+D(effect['other_delta'])==change


def shares(case,data,side,tables):
    coins,sources,layers,checks,blocks=tables
    names=('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
    table={r['symbol']:r for r in coins if key(r)==case}
    active={r['layer']:r for r in layers if key(r)==case}
    assert set(table)==set(names)
    prefix=side+'_'
    sales=data['Sales'][case]
    reviews=data['Reviews'][case]
    leaders={}
    entries={}
    busy=Counter()
    held=None
    for t,r in sorted(reviews.items()):
        if held and t>held['exit']:
            held=None
        if r['symbol']:
            assert (held is not None)==(r['status']=='busy')
            if held:
                busy[r['symbol'],held['symbol']]+=1
        if t in sales:
            held=sales[t]
    recorded={(r['nominee'],r['held']):int(r[side]) for r in blocks if key(r)==case}
    assert busy==Counter(recorded)
    for s in names:
        counts=Counter(r['status'] for r in reviews.values() if r['symbol']==s)
        rows=[r for r in sales.values() if r['symbol']==s]
        metrics={f:counts[f] for f in ('busy','late','close','open','bought')}
        assert metrics['bought']==len(rows)
        metrics.update(nominations=counts.total(),principal=sum(D(r['units'])*D(r['buy']) for r in rows),
                       debit=amounts(rows,'debit'),busy_same=busy[s,s],busy_other=counts['busy']-busy[s,s])
        for field,value in metrics.items():
            assert D(table[s][prefix+field])==value
        entries[s]=metrics
    for field in entries[names[0]]:
        assert sum(r[field] for r in entries.values())==D(sources[case][prefix+field])
    for layer in ('nominations','bought','debit'):
        values={s:D(entries[s][layer]) for s in names}
        total=sum(values.values())
        top=max(names,key=values.get)
        row=active[layer]
        assert row[prefix+'top']==top and D(row[prefix+'top_value'])==values[top] and D(row[prefix+'total'])==total
        assert int(row[prefix+'active'])==sum(v>0 for v in values.values())
        ratio=(100*values[top]/total).quantize(D('1e-12'))
        hhi=(sum(x*x for x in values.values())/(total*total)).quantize(D('1e-12'))
        assert D(row[prefix+'top_pct'])==ratio and D(row[prefix+'hhi'])==hhi
        leaders[prefix+layer+'_pct']=ratio
        leaders[prefix+layer+'_leader']=top
    metrics=entries['ZEC']
    leaders[prefix+'zec_reached']=sum(metrics[f] for f in ('close','open','bought'))
    leaders[prefix+'reached']=sum(r[f] for r in entries.values() for f in ('close','open','bought'))
    leaders[prefix+'zec_bought']=metrics['bought']
    strategy='daily' if side=='old' else 'revised'
    item,=[x for x in checks if key(x)==case and x['strategy']==strategy]
    a=data['Accounts'][case]['']
    best=max(sales.values(),key=lambda r:D(r['net']))
    assert D(item['best'])==max(0,D(best['net']))==D(a['cash'])-D(item['no_best'])
    assert D(item['top_net'])==D(a['cash'])-D(a['no_asset'])
    assert item['top']==a['top']
    assert all(D(item[f])==D(a[f]) for f in ('sales','cash','no_best','no_asset','no_zec'))
    assert int(item['zec_count'])==metrics['bought']
    assert D(item['zec_net'])==amounts((x for x in sales.values() if x['symbol']=='ZEC'),'net')
    assert D(item['other_net'])==D(item['cash'])-8-D(item['zec_net'])
    assert D(item['no_zec'])==8+D(item['other_net'])
    leaders.update({prefix+field:item[field] for field in ('best','zec_net','other_net')})
    leaders[prefix+'best_symbol']=best['symbol']
    leaders[prefix+'best_decision']=best['decision']
    return leaders


def summarize(info,create):
    module=HERE.parent/'round29/expansion/months.py'
    assert sha(module)=='0d5145bf3d65d4856f857fd26abcd1ecd9949027a5d06d7736a0e7af369e0be5'
    calc=runpy.run_path(str(module))
    before,after=calc['read'](SOURCE),calc['read'](HERE)
    old,new=({n:grouped(folder,n) for n in check['FIELDS']} for folder in (SOURCE,HERE))
    effects=table('residual/Attribution.csv')
    reasons=read(HERE/'residual/Reasons.csv')
    tables=(read(HERE/'expansion/Coins.csv'),table('expansion/Causes.csv'),
            read(HERE/'expansion/Layers.csv'),read(HERE/'residual/Checks.csv'),read(HERE/'expansion/Busy.csv'))
    assert len(reasons)==64 and [len(t) for t in tables[:4]]==[56,8,24,16]
    records,monthly=[],[]
    for case in CASES:
        w,f,m=case
        row=dict(window=w,feed=f,micro=m)
        detail=info['comparisons']['|'.join(case)]
        first,last=before[case][0],after[case][0]
        assert list(first)==list(last)
        months=[calc['paired'](dict(row,month=stamp),first[stamp],last[stamp]) for stamp in first]
        monthly.extend(months)
        assert amounts(months,'delta_net')==D(detail['delta'])
        a,b=old['Accounts'][case][''],new['Accounts'][case]['']
        previous=calendar(case,'old',old['Sales'][case],old['Reviews'][case],months,a['cash'])
        current=calendar(case,'new',new['Sales'][case],new['Reviews'][case],months,b['cash'])
        assert detail['empty_months']==current['months_no_sale']
        for side,cash in [('old',a['cash']),('new',b['cash'])]:
            entries={item['month']:D(item[side+'_net']) for item in months}
            maximum=max(D(0),*entries.values())
            label=min((month for month,x in entries.items() if x==maximum and x>0),default='')
            if side=='new':
                assert label==detail['best_month'] and maximum==D(detail['removed_month_net'])
                assert D(cash)-maximum==D(detail['no_month'])
                row.update(best_month=label,removed_month_net=maximum,no_month=D(cash)-maximum)
            else:
                row.update(daily_best_month=label,daily_no_month=D(cash)-maximum)
        effect=effects[case]
        changes(case,old,new,effect,reasons,detail)
        for data,side in ((old,'old'),(new,'new')):
            row.update(shares(case,data,side,tables))
        for label in ('zec','other'):
            assert D(effect[label+'_delta'])==D(row['new_'+label+'_net'])-D(row['old_'+label+'_net'])
        reduced=detail['deployment']
        assert reduced['lower_count']==(row['new_bought_pct']<row['old_bought_pct'])
        assert reduced['lower_debit']==(row['new_debit_pct']<row['old_debit_pct'])
        repeated=0
        if w=='restart':
            initial=new['Sales']['full',f,m]
            for t,lot in new['Sales'][case].items():
                repeated+=int(t in initial and all(initial[t][k]==v for k,v in lot.items() if k not in ('settled','window')))
        failed=sorted(k for k,v in detail['tests'].items() if not v)
        for name in ('BTC','BNB','ZEC'):
            entries=[r for r in new['Reviews'][case].values() if r['symbol']==name]
            coins=[r for r in new['Sales'][case].values() if r['symbol']==name]
            statuses=Counter(r['status'] for r in entries)
            assert statuses['bought']==len(coins)
            row[name+'_selected']=len(entries)
            row[name+'_reached']=statuses['bought']+statuses['close']+statuses['open']
            row[name+'_bought']=len(coins)
            row[name+'_net']=amounts(coins,'net')
            assert row[name+'_net']==D(detail['net_by_symbol'][name])
        row.update(days=detail['days'],hours=detail['hours'],reviews=sum(detail['counts'].values()),
                   old_nominations=detail['original'],nominations=detail['selected'],
                   matching_picks=detail['selection']['same'],switched=detail['selection']['switched'],
                   busy=detail['counts'].get('busy',0),late=detail['counts'].get('late',0),
                   refused_close=b['refused_close'],refused_open=b['refused_open'],
                   sales=b['sales'],original_sales=a['sales'],restart_repeated=repeated,
                   cash=b['cash'],daily=a['cash'],delta=detail['delta'],passive=b['passive'],
                   net=D(b['cash'])-8,gross=b['gross'],cost=b['cost'],original_cost=a['cost'],
                   original_gross=a['gross'],positive=b['positive'],stops=b['stops'],
                   no_best=b['no_best'],top=b['top'],no_asset=b['no_asset'],no_zec=b['no_zec'],
                   daily_no_best=a['no_best'],daily_no_asset=a['no_asset'],
                   zec_change=effect['zec_delta'],other_change=effect['other_delta'],
                   common=detail['common_daily_lots'],substituted=detail['substituted'],
                   removed=detail['removed'],added=detail['added'],
                   beat_daily_months=sum(x['delta_net']>0 for x in months),
                   original_positive_months=previous['positive_months'],**current,
                   missing=b['missing'],unresolved=b['unresolved'],outstanding_debit=b['outstanding_debit'],
                   failed=' '.join(failed))
        assert D(row['gross'])-D(row['original_gross'])-D(row['cost'])+D(row['original_cost'])==D(row['delta'])
        check_symbols(case,old['Sales'][case],new['Sales'][case],detail)
        records.append(row)
    assert sum(r['restart_repeated'] for r in records)==info['appointment_statuses'].get('overlap_ok',0)
    assert len(monthly)==80 and len(records)==8
    output('Monthly.csv',monthly,create)
    output('Summary.csv',records,create)
    return records

def check_symbols(case,old,new,detail):
    entries=[r for r in read(HERE/'residual/Symbols.csv') if key(r)==case]
    assert len(entries)==7 and {x['symbol'] for x in entries}==set(detail['net_by_symbol'])
    for row in entries:
        s=row['symbol']
        before={t for t,r in old.items() if r['symbol']==s}
        after={t for t,r in new.items() if r['symbol']==s}
        delta=D(0)
        for label,times,source,multiplier in (
            ('switched_out',(before&new.keys())-after,old,-1),
            ('switched_in',(after&old.keys())-before,new,1),
            ('added',after-old.keys(),new,1),
            ('removed',before-new.keys(),old,-1)):
            assert len(times)==int(row[label])
            effect=multiplier*sum(D(source[t]['net']) for t in times)
            assert effect==D(row[label+'_delta'])
            delta+=effect
        assert int(row['exact'])==len(before&after)
        assert D(row['revised_net'])==D(detail['net_by_symbol'][s])==sum(D(new[t]['net']) for t in after)
        assert D(row['daily_net'])==sum(D(old[t]['net']) for t in before)
        assert D(row['delta'])==delta==D(row['revised_net'])-D(row['daily_net'])


def usage(info):
    expected={
        "expansion/Busy.csv": "bd553f5602d7ec780e648c33bbe6eb711919157ad8212c8aa4feef6be737afe5",
        "expansion/Causes.csv": "f3222e2ff8e32ef063337e59c109670334cd8c06b61de4b76a7639513ca9e20d",
        "expansion/Coins.csv": "6e0189885771769f2dfcef4dad26b4c5d93acb1fcd7146d3857c8975f91531d4",
        "expansion/Eligibility.csv": "802dff4e597bd6e210cf52fd8a67ea9aa4c213542f5e6b89e24008a7b3a9dd40",
        "expansion/Layers.csv": "c92169a8362c950834dc7a514f5973464ec188d8a9c3f8e28472b470ef018db1",
        "residual/Attribution.csv": "2cb4995efecc13900e4b947d81ac2dbe2a41abcdd26545e0f7188937116e3a0a",
        "residual/Checks.csv": "e4a6af0378baf2e1e863e75822221ab023df729617e24bd3fa1cb3ff9e43c788",
        "residual/Reasons.csv": "e9d3c8885bcfbba6050afae0dedf01091902a3917ec8981c76c7d064b9970b9c",
        "residual/Symbols.csv": "6898f5b24218a3778b45338a324606761a31e7c6bb2fd085c66060568a105aef"
    }
    for path,digest in expected.items():
        assert sha(HERE/path)==digest,path
    for coin,detail in zip(read(HERE/'expansion/Coins.csv'),read(HERE/'expansion/Eligibility.csv'),strict=True):
        assert key(coin)==key(detail) and coin['symbol']==detail['symbol']
        for prefix in ('old_','new_'):
            assert all(coin[prefix+col]==detail[prefix+label] for col,label in
                       [('close','refused_close'),('open','refused_open'),('bought','funded')])
            assert int(detail[prefix+'at_close'])==sum(int(coin[prefix+s]) for s in ('close','open','bought'))
            assert int(detail[prefix+'at_open'])==sum(int(coin[prefix+s]) for s in ('open','bought'))
    lookups=read(HERE/'retest/Usage.csv')
    def identity(r):
        return (r['feed'],r['micro'],r['decision'],r['symbol'],D(r.get('cap','.62')))
    gaps={identity(r) for r in read(HERE/'recovery/Gaps.csv')}
    added={identity(r) for r in read(HERE/'recovery/Supplement.csv')}
    peers={identity(r) for r in read(HERE.parent/'round39/Terms.csv')}
    recent={identity(r) for r in read(HERE.parent/'round41/retest/New.csv')}
    assert not gaps & (peers|recent|added) and not added&(peers|recent)
    seen=set()
    all_groups=Counter()
    for r in lookups:
        k=identity(r)
        duplicate=k in seen
        assert duplicate==(r['repeated']=='1')
        seen.add(k)
        origin=('reduced' if k[-1]<D('.62') else 'new' if k in gaps else 'round39' if k in peers
                else 'round41' if k in recent else 'supplement' if k in added else 'older')
        assert (r['calculated']=='1')==(origin in ('reduced','new') and not duplicate)
        if not duplicate:
            all_groups[origin]+=1
    assert all_groups.total()==info['appointments']==len(seen)
    assert all_groups['new']+all_groups['reduced']==info['newly_priced']
    all_groups['repeated']=len(lookups)-len(seen)
    all_groups['unused_gaps']=len(gaps-seen)
    return dict(all_groups)


def verify(mode):
    assert sha(HERE/'Agreement.json')==SEAL
    info=check['reconcile'](False)
    for group in (check['load'](HERE/'steady/Check.json')['inputs'],check['load'](HERE/'recovery/Pins.json')):
        for name,digest in group.items():
            assert sha(HERE.parents[1]/name)==digest,name
    additional=runpy.run_path(str(HERE/'previous.py'))['run']()
    assert additional==check['load'](HERE/'Additional.json') and not additional['reject']
    trace=usage(info)
    rows=summarize(info,mode!='check')
    if mode=='summary':
        return
    report=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    for x in rows:
        labels=[x['window'].title(),{'kucoin':'KuCoin','binance':'Binance'}[x['feed']],
                'Base' if x['micro']=='0' else 'Extra',x['sales']]
        values=[format(D(x[k]),'.4f') for k in ('gross','cost','cash','daily','passive','no_best','no_asset','no_month')]
        assert '| '+' | '.join(labels+values)+' |' in report,labels
    assert len(OWNERS)==len(set(OWNERS))==10
    owners=(HERE/'Owners.md').read_text(encoding='utf-8')
    assert all('| '+owner+' |' in owners for owner in OWNERS)
    for path in HERE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if link!='Release.json':
                assert (path.parent/link).exists(),(path,link)
    files={f.relative_to(HERE).as_posix():sha(f) for f in sorted(HERE.rglob('*'))
           if f.is_file() and f.name!='Release.json'}
    full=[x for x in rows if x['window']=='full']
    result=dict(historical=True,passed=info['passed'],new_quote_pairs=0,accepted_for_live_use=False,
                key=['window','feed','micro'],agreement=SEAL,verified=info['verified'],
                cash_tests=info['cash_tests'],cleared_full_sales_minimum=sum(int(x['sales'])>=100 for x in full),
                cases=8,completed_month_pairs=80,original_days=487,restart_days=122,overlapping=True,
                distinct_priced_records=info['appointments'],archive_trace=trace,
                new_historical_calculations=info['newly_priced'],new_market_evidence=0,
                matching_diagnostics=3896,prior_comparisons=468,reconstructed_catalogue_histories=21,
                schedule=info['schedule'],ranks=info['ranks'],owners=OWNERS,files=files,
                lower_largest_purchase_and_debit_share=sum(
                    x['new_bought_pct']<x['old_bought_pct'] and x['new_debit_pct']<x['old_debit_pct'] for x in full),
                gross_positive=sum(D(x['gross'])>0 for x in rows),
                full_beat_daily=sum(D(x['delta'])>0 for x in full),
                restart_reused_sales=sum(x['restart_repeated'] for x in rows), 
                above_cash_without_best_month=sum(D(x['no_month'])>8 for x in rows),
                above_cash=sum(D(x['cash'])>8 for x in rows),above_passive=sum(D(x['cash'])>D(x['passive']) for x in rows))
    print('Release.json',save('Release.json',pack(result),mode=='create'))


if __name__=='__main__':
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:]:
        raise SystemExit('Use Python 3.12 -B -I -S check.py')
    verify('check')
