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
SEAL='d09a41ccb9be4fae0c25fc27ac359cd43e6f00f1d2939789ce4323d745006b04'
RAW=HERE.parent/'round47'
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
    leaders[prefix+'best_symbol']=best['symbol'] if D(item['best'])>0 else ''
    leaders[prefix+'best_decision']=best['decision'] if D(item['best'])>0 else ''
    return leaders


def repeat_check(daily,raw,new):
    repeats=read(HERE/'residual/Repeated.csv')
    assert len(repeats)==12
    for label,books in (('daily',daily),('PIP-388',raw),('PIP-419',new)):
        for w,f,m in CASES[4:]:
            assert w=='restart'
            full=books['Sales']['full',f,m]
            late=books['Sales'][w,f,m]
            ref,=[r for r in repeats if (r['strategy'],r['feed'],r['micro'])==(label,f,m)]
            shared=late.keys()&full.keys()
            assert len(shared)==int(ref['repeated'])
            assert int(ref['restart_only'])==len(late)-len(shared)
            for t in shared:
                for k in check['FIELDS']['Sales'].split():
                    if k=='settled':
                        continue
                    a,b=full[t][k],late[t][k]
                    assert (a==b if k in check['TEXT'] else D(a)==D(b))
            assert amounts((late[t] for t in shared),'net')==D(ref['repeated_net'])


def raw_change(case,raw,new,detail,months):
    baseline=raw['Accounts'][case]['']
    revised=new['Accounts'][case]['']
    old_sales,new_sales=raw['Sales'][case],new['Sales'][case]
    old_rev,new_rev=raw['Reviews'][case],new['Reviews'][case]
    assert old_rev.keys()==new_rev.keys()
    direct=table('residual/R47.csv')[case]
    compared=table('expansion/R47.csv')[case]
    causes=read(HERE/'residual/R47Reasons.csv')
    names=[r for r in read(HERE/'expansion/R47Coins.csv') if key(r)==case]
    assert len(names)==7
    assert detail['PIP388']['cash']==baseline['cash']
    delta=D(revised['cash'])-D(baseline['cash'])
    assert delta==D(detail['PIP388']['delta'])==amounts(months,'delta_pip388')
    assert delta==D(revised['gross'])-D(baseline['gross'])+D(baseline['cost'])-D(revised['cost'])
    same={t for t in old_rev if old_rev[t]['symbol'] and old_rev[t]['symbol']==new_rev[t]['symbol']}
    assert len(same)==int(direct['same_choice'])==int(compared['same_pick'])
    purchased=old_sales.keys()&new_sales.keys()
    latent={t for t in same if old_rev[t]['status']=='busy' and t in new_sales}
    blocked={t for t in same if new_rev[t]['status']=='busy' and t in old_sales}
    assert len(latent)==int(compared['new_only_former_busy'])
    assert len(blocked)==int(compared['old_only_now_busy'])
    matching=len(same&purchased)
    assert matching==int(compared['both_funded'])
    summary=dict(common_daily_lots=matching,substituted=len(purchased-same),
                 removed=len(old_sales.keys()-new_sales.keys()),added=len(new_sales.keys()-old_sales.keys()),delta=delta)
    changes(case,raw,new,direct,causes,summary)
    check_symbols(case,old_sales,new_sales,detail,'R47')
    for label,rev,sales,account in [('old',old_rev,old_sales,baseline),('new',new_rev,new_sales,revised)]:
        assert D(compared[label+'_net'])==D(account['cash'])-8==amounts(sales.values(),'net')
        assert D(compared[label+'_net_without_top'])==D(account['no_asset'])-8
        for r in names:
            symbol=r['symbol']
            statuses=Counter(x['status'] for x in rev.values() if x['symbol']==symbol)
            assert sum(statuses.values())==int(r[label+'_nominations'])
            for k in ('busy','late','close','open','bought'):
                assert statuses[k]==int(r[label+'_'+k])
            lots=[x for x in sales.values() if x['symbol']==symbol]
            for k in ('debit','net'):
                assert amounts(lots,k)==D(r[label+'_'+k])
    assert D(direct['zec_delta'])==D(baseline['no_zec'])-D(revised['no_zec'])+delta
    return dict(pip388=baseline['cash'],delta_pip388=delta,pip388_gross=baseline['gross'],pip388_cost=baseline['cost'],
                pip388_sales=len(old_sales),pip388_nominations=compared['old_nominations'],
                pip388_matching_picks=len(same),pip388_matching_buys=matching,
                pip388_former_busy=len(latent),pip388_now_busy=len(blocked),
                pip388_zec_delta=direct['zec_delta'],pip388_other_delta=direct['other_delta'],
                beat_pip388_months=sum(x['delta_pip388']>0 for x in months))


def summarize(info,create):
    module=HERE.parent/'round29/expansion/months.py'
    assert sha(module)=='0d5145bf3d65d4856f857fd26abcd1ecd9949027a5d06d7736a0e7af369e0be5'
    calc=runpy.run_path(str(module))
    before,after=calc['read'](SOURCE),calc['read'](HERE)
    old,new=({n:grouped(folder,n) for n in check['FIELDS']} for folder in (SOURCE,HERE))
    raw={n:grouped(RAW,n) for n in check['FIELDS']}
    repeat_check(old,raw,new)
    raw_months={(key(x),x['month']):x for x in read(RAW/'Monthly.csv')}
    assert len(raw_months)==80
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
        for month in months:
            month_label=month['month']
            prior=raw_months[case,month_label]
            lots=[r for r in raw['Sales'][case].values() if r['exit'][:7]==month_label]
            assert len(lots)==int(prior['new_sales'])
            assert D(prior['new_net'])==amounts(lots,'net')
            assert D(prior['old_net'])==D(month['old_net'])
            month.update(pip388_sales=len(lots),pip388_net=prior['new_net'],delta_pip388=D(month['new_net'])-D(prior['new_net']))
        row.update(raw_change(case,raw,new,detail,months))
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
            assert ('full',*case[1:]) in new['Sales']
            initial=new['Sales']['full',*case[1:]]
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
                   matching_picks=detail['selection'].get('same',0),switched=detail['selection'].get('switched',0),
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
        strongest=D(b['cash'])-D(b['no_asset'])
        assert strongest==max([D(0),*map(D,detail['net_by_symbol'].values())])
        row.update(strongest_contribution=strongest,
                   strongest_share_of_net_pct=100*strongest/row['net'] if row['net']>0 else '',
                   strongest_gain_share_defined=int(row['net']>0),under_cash_without_top=int(D(b['no_asset'])<8))
        records.append(row)
    assert sum(r['restart_repeated'] for r in records)==info['appointment_statuses'].get('overlap_ok',0)
    assert len(monthly)==80 and len(records)==8
    output('Monthly.csv',monthly,create)
    output('Summary.csv',records,create)
    return records

def check_symbols(case,old,new,detail,prefix=''):
    entries=[r for r in read(HERE/('residual/'+prefix+'Symbols.csv')) if key(r)==case]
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
        "residual/Attribution.csv": "17517f74111bc3fec218fbb35fa3c4e25acbe908501d924b6dbb2e8395a1c1c0",
        "residual/Checks.csv": "5675db264ef26f6fbfd7e4ba25d77ff75572bca30eefa3bfb9334f052c4c4b6a",
        "residual/FeeBridge.csv": "61d84331c138bfa2d907be8c4e3aab56727d55f56a12e3f07df953b98b65549d",
        "residual/R47.csv": "593248aa2286e68101fd68a72b666a83c4bdf2eb827b7a9fb4144d7d0ea3d393",
        "residual/R47Checks.csv": "2396566c6820936e88ec6233883fbcb022f5cb9a3ce7043a3f9e42880af1096a",
        "residual/R47Reasons.csv": "6b00b7cc94fc7b6ea44c32b44e957791ef5cdb94fcb559cc2799e9ecfd02c075",
        "residual/R47Symbols.csv": "08c801aa2c110e95d91a9301a5a01317c3d47ea650d1718e7ea2f9e1b915a247",
        "residual/Reasons.csv": "c09081897e65d96f9e017ce3816c49f93842ce847887fd0e6629df1c24d996f4",
        "residual/Repeated.csv": "d5b0b47e9c1d4fb1615206e064fb45cd95dc8b780e8c610f14e1e5386f51e359",
        "residual/Symbols.csv": "704608e5ff470ac9c078bef4f3020acddd0bee594d6472cbc94162991e3618bd",
        "expansion/Busy.csv": "498900ece6ffbf298f87e454db7e67d734fb903a031d94d7ba128ffe223ec814",
        "expansion/Causes.csv": "e5bb9d90dc49ca8d035a82dbfcc8f7a087bc6cd1da86b6ff2f0d3fcb38ad6680",
        "expansion/Changes.csv": "895913a06887e226cca00b17ee92a94715fda751863aa95b587eb2d72ad1b15a",
        "expansion/Coins.csv": "e5564b9cf79dec1b101e2245f8ea118f03d8675a6308386766d4bd44cea40a53",
        "expansion/Eligibility.csv": "81526470705c3836c4f6dd124cbb88f515d1b582533def7cb246035c7ac3e11d",
        "expansion/Layers.csv": "280a54f93a4ce6ea436873f49ff8fb5408f94b931c06b8dc40eadadedc88ca56",
        "expansion/Logic.csv": "bb7ef2e78910dcdc76064db08349d9410d87043a22d240ad0e69f27c6df2081b",
        "expansion/R47.csv": "6bbe685cedd45e820c04762df6aebcb7219a0a5389acffa742f1e89004bf3f9e",
        "expansion/R47Coins.csv": "92c489b3fd28f18832c604ee0799681f39f67e68f9b3d0bd4506f0062e590909",
        "expansion/Veto.csv": "5ccdd94030b50ee1e7e01728ffe1c38db7fa6a7768e384cc163024534e8c644e"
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
    last={identity(r) for r in read(RAW/'retest/New.csv')}
    newest={identity(r) for r in read(HERE.parent/'round49/retest/New.csv')}
    r55={identity(r) for r in read(HERE.parent/'round55/retest/New.csv')}
    assert not gaps & (peers|recent|last|newest|r55|added) and not added&(peers|recent|last|newest|r55)
    seen=set()
    all_groups=Counter()
    for r in lookups:
        k=identity(r)
        duplicate=k in seen
        assert duplicate==(r['repeated']=='1')
        seen.add(k)
        origin=('reduced' if k[-1]<D('.62') else 'new' if k in gaps else 'round39' if k in peers
                else 'round41' if k in recent else 'round47' if k in last else 'round49' if k in newest else 'round55' if k in r55 else 'supplement' if k in added else 'older')
        assert (r['calculated']=='1')==(origin in ('reduced','new') and not duplicate)
        if not duplicate:
            all_groups[origin]+=1
    assert all_groups.total()==info['appointments']==len(seen)
    assert all_groups['new']+all_groups['reduced']==info['newly_priced']
    all_groups['repeated']=len(lookups)-len(seen)
    all_groups['unused_gaps']=len(gaps-seen)
    return dict(all_groups)


def coin_totals(create):
    """Distinguish net growth from the sum of profitable coin totals."""
    out=[]
    for label,folder in [('daily',SOURCE),('PIP-388',RAW),('PIP-419',HERE)]:
        books=grouped(folder,'Sales')
        accounts=grouped(folder,'Accounts')
        for case in CASES:
            account=accounts[case]['']
            totals=Counter()
            for trade in books[case].values():
                totals[trade['symbol']]+=D(trade['credit'])-D(trade['debit'])
            positive=sum((v for v in totals.values() if v>0),D(0))
            negative=sum((v for v in totals.values() if v<0),D(0))
            net=D(account['cash'])-8
            best=max(D(0),*totals.values())
            top=min((s for s,x in totals.items() if x==best and best>0),default='')
            assert top==account['top'] and positive+negative==net
            assert D(account['no_asset'])==8+net-best
            out.append(dict(window=case[0],feed=case[1],micro=case[2],strategy=label,
                positive_coin_totals=positive,negative_coin_totals=negative,net=net,
                strongest_coin=top,contribution=best,cash_without_top=account['no_asset'],
                percent_of_net_gain=100*best/net if net>0 else '',
                percent_of_positive_coin_totals=100*best/positive if positive>0 else ''))
    output('Contributors.csv',out,create)


def guard_effects(create):
    # Matched sold lots only. No replay of any filtered-out or deferred trade.
    decisions={(r['feed'],r['decision']):r for r in read(HERE/'breadth/Ranks.csv')}
    endpoints={(r['feed'],r['decision']):r for r in read(HERE/'breadth/Guard.csv') if r['micro']=='0'}
    old,new=({n:grouped(folder,n) for n in check['FIELDS']} for folder in (RAW,HERE))
    labels=['invalid_order','flat_or_falling','positive_below_cost','extra_charge_veto',
            'other_veto','kept_shared','kept_displaced','kept_new','kept_unfunded']
    output_rows=[]
    for case in CASES:
        w,f,m=case
        before,after=old['Sales'][case],new['Sales'][case]
        prior,now=old['Reviews'][case],new['Reviews'][case]
        assert now.keys()==prior.keys()
        groups={lab:[] for lab in labels}
        for d,was in prior.items():
            choice=decisions[f,d]
            assert choice['candidate']==was['symbol'] and choice['winner']==now[d]['symbol']
            if not choice['candidate']:
                assert d not in before and d not in after
                continue
            if not choice['winner']:
                assert d not in after and now[d]['status']=='blank'
                pair=choice['base'],choice['extra']
                p=endpoints[f,d]
                if set(pair)&{'buy','sell'}:
                    group='invalid_order'
                elif D(p['latest'])<=D(p['prior']):
                    assert pair==('nonpositive','nonpositive')
                    group='flat_or_falling'
                elif pair==('nonpositive','nonpositive'):
                    group='positive_below_cost'
                elif pair==('pass','nonpositive'):
                    group='extra_charge_veto'
                else:
                    group='other_veto'
            elif d in before and d in after:
                group='kept_shared'
                for fld in ('symbol','entry','exit','reason','units','buy','sell','debit','credit','net','gross','cap'):
                    assert (before[d][fld]==after[d][fld] if fld in check['TEXT'] else D(before[d][fld])==D(after[d][fld]))
            elif d in before:
                group='kept_displaced'
                assert now[d]['status']=='busy'
            elif d in after:
                group='kept_new'
                assert was['status']=='busy'
            else:
                group='kept_unfunded'
            groups[group].append(d)
        rows=[]
        for label,dates in groups.items():
            row=dict(window=w,feed=f,micro=m,reason=label,nominations=len(dates))
            for side,sales in (('old',before),('new',after)):
                ticks=[sales[t] for t in dates if t in sales]
                row[side+'_sales']=len(ticks)
                row[side+'_winners']=sum(D(r['net'])>0 for r in ticks)
                for col in ('debit','gross','net'):
                    row[side+'_'+col]=amounts(ticks,col)
                row[side+'_cost']=row[side+'_gross']-row[side+'_net']
            row['cash_change']=row['new_net']-row['old_net']
            rows.append(row)
        for side,tables in (('old',old),('new',new)):
            acct=tables['Accounts'][case]['']
            assert sum(r[side+'_sales'] for r in rows)==int(acct['sales'])
            assert sum(r[side+'_net'] for r in rows)==D(acct['cash'])-8
            assert sum(r[side+'_gross'] for r in rows)==D(acct['gross'])
            assert sum(r[side+'_cost'] for r in rows)==D(acct['cost'])
        assert sum(r['cash_change'] for r in rows)==D(new['Accounts'][case]['']['cash'])-D(old['Accounts'][case]['']['cash'])
        assert not groups['other_veto']
        output_rows.extend(rows)
    output('GuardEffects.csv',output_rows,create)


def fee_audit():
    from fractions import Fraction as F
    changes=read(HERE/'residual/FeeBridge.csv')
    assert len(changes)==8
    def ratio(a,b):
        return str(F(a)/F(b)) if b>0 else ''
    fixed=D('0.0004')
    for strategy,folder in [('PIP-388',RAW),('PIP-419',HERE)]:
        sales=grouped(folder,'Sales')
        accounts=grouped(folder,'Accounts')
        for w,f,m in CASES[::2]:
            assert m=='0'
            x,=[r for r in changes if (r['strategy'],r['window'],r['feed'])==(strategy,w,f)]
            for label,micro in (('base_','0'),('extra_','200')):
                case=w,f,micro
                lots=sales[case]
                a=accounts[case]['']
                gain=D(a['cash'])-8
                assert a['top']==x[label+'top'] and int(x[label+'sales'])==len(lots)
                assert D(x[label+'margin'])==amounts(lots.values(),'net')==gain
                assert D(x[label+'gross'])==amounts(lots.values(),'gross')==D(a['gross'])
                assert D(x[label+'cost'])==D(a['cost'])==D(a['gross'])-gain
                assert x[label+'cost_to_gross']==ratio(D(a['cost']),D(a['gross']))
                assert x[label+'top_to_margin']==ratio(D(a['cash'])-D(a['no_asset']),gain)
            low,high=(sales[w,f,micro] for micro in ('0','200'))
            shared=low.keys()&high.keys()
            smaller={t for t in shared if D(low[t]['units'])!=D(high[t]['units'])}
            assert len(shared)-len(smaller)==int(x['same_size']) and len(smaller)==int(x['resized'])
            assert len(low)-len(shared)==int(x['lost']) and len(high)-len(shared)==int(x['added'])
            for t in shared:
                assert all(low[t][col]==high[t][col] for col in ('entry','exit','symbol','reason'))
                assert all(D(low[t][col])==D(high[t][col]) for col in ('buy','sell'))
            resized_delta=sum(((D(high[t]['units'])-D(low[t]['units']))*
                (D(low[t]['sell'])*D('.999')-D(low[t]['buy'])*D('1.001')) for t in smaller),D(0))
            lost_delta=-amounts((low[t] for t in low.keys()-shared),'net')
            added_delta=amounts((high[t] for t in high.keys()-shared),'net')+fixed*(len(high)-len(shared))
            effects={'direct_fixed_delta':-fixed*len(high),'resized_delta':resized_delta,
                     'lost_delta':lost_delta,'added_delta':added_delta}
            assert all(D(x[col])==val for col,val in effects.items())
            assert sum(effects.values())==D(x['margin_delta'])==D(x['gross_delta'])-D(x['cost_delta'])
            assert all(D(x['extra_'+field])-D(x['base_'+field])==D(x[field+'_delta'])
                       for field in ('gross','cost','margin'))


def verify(mode):
    assert sha(HERE/'Agreement.json')==SEAL
    info=check['reconcile'](False)
    for group in (check['load'](HERE/'steady/Check.json')['inputs'],check['load'](HERE/'recovery/Pins.json')):
        for name,digest in group.items():
            assert sha(HERE.parents[1]/name)==digest,name
    novelty=runpy.run_path(str(HERE/'steady/check.py'))['report']
    assert novelty['comparisons']==408 and not novelty['reject_95']
    additional=runpy.run_path(str(HERE/'previous.py'))['run']()
    assert additional==check['load'](HERE/'Additional.json') and not additional['reject']
    frozen=check['load'](HERE/'Freeze.json')
    trace=usage(info)
    guard_effects(mode!='check')
    fee_audit()
    coin_totals(mode!='check')
    rows=summarize(info,mode!='check')
    if mode=='summary':
        return
    report=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    for x in rows:
        labels=[x['window'].title(),{'kucoin':'KuCoin','binance':'Binance'}[x['feed']],
                'Base' if x['micro']=='0' else 'Extra',x['sales']]
        values=[format(D(x[k]),'.4f') for k in ('gross','cost','cash','daily','pip388','passive','no_best','no_asset','no_month')]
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
    result=dict(study='PIP-419',historical=True,post_hoc_exploratory=True,
                cases_beating_pip388=sum(D(x['delta_pip388'])>0 for x in rows),
                full_eligible_at_nomination=sum(int(x['nominations'])>=100 for x in full),
                qualifying_cases=sum(not x['failed'] for x in rows),passed=info['passed'],new_quote_pairs=0,accepted_for_live_use=False,
                key=['window','feed','micro'],agreement=SEAL,verified=info['verified'],
                cash_tests=info['cash_tests'],cleared_full_sales_minimum=sum(int(x['sales'])>=100 for x in full),
                cases=8,completed_month_pairs=80,original_days=487,restart_days=122,overlapping=True,
                distinct_priced_records=info['appointments'],archive_trace=trace,
                new_historical_calculations=info['newly_priced'],new_market_evidence=0,
                positive_net_cases=sum(x['net']>0 for x in rows),possible_at_cap=frozen['possible'],
                distinct_prior_matches=frozen['archived'],identified_gaps=frozen['gaps'],
                guard=frozen['guard'],prior_notional_round_trips=frozen['prior_notional_round_trips'],
                matching_diagnostics=3896,prior_comparisons=492,reconstructed_catalogue_histories=21,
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
    print('Read-only evidence verification passed. See cash_tests for the separate economic verdict.')
