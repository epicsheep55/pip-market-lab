"""Read-only integrated PIP-430 evidence, comparing both complete ledgers before attribution."""
from collections import Counter
from importlib import import_module
from io import StringIO
from cross import (AGREEMENT, DELTA, FEEDS, FEES, HERE, P, RECEIPT, SALE, SCOPE, START,
                   D, all_cases, csv, digest, json, plain, product, read, sha256)
from critic.module import analyze as independent

OWNERS='median_day horizons drawdown breadth peer_drop concentration omit_jump'.split()
NUMBERS=set(SALE[5:])


def text(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def table(records):
    output=StringIO(newline='')
    writer=csv.DictWriter(output,fieldnames=list(records[0]),lineterminator='\n')
    writer.writeheader()
    for r in records:
        assert records[0].keys()==r.keys()
        writer.writerow(r)
    return output.getvalue().encode('ascii')


def verify(cases,check):
    expected=set(product(START,FEEDS,FEEDS,FEES))
    assert expected==check.keys()==cases.keys()
    paths={}
    fmt=0
    for k in sorted(cases):
        a,b=cases[k],check[k]
        assert D(a['cash'])==D(b['cash']) and a['reviews']==b['reviews'],k
        for x,y in zip(a['sales'],b['sales'],strict=True):
            assert x.keys()==y.keys()==set(SALE)
            for f in SALE:
                if f in NUMBERS:
                    assert D(x[f])==D(y[f]),(k,x['decision'],f)
                    fmt+=x[f]!=y[f]
                else:
                    assert x[f]==y[f],(k,x['decision'],f)
        paths['|'.join(k)]=dict(reviews=len(a['reviews']),sales=len(a['sales']),
            review_sha256=sha256(text(a['reviews'])).hexdigest(),
            sales_sha256=sha256(text(a['sales'])).hexdigest())
    totals={c:sum(p[c] for p in paths.values()) for c in ('sales','reviews')}
    assert totals=={'sales':840,'reviews':19488}
    return dict(paths=paths,totals=totals,original_first=dict(accounts=8,sales=420,reviews=9744),
                independent=dict(fields=len(SALE),cash=16,numeric_format_differences=fmt,
                                 economic_differences=0,review_differences=0))


def accounts(cases,parts):
    rows=[]
    sales=[]
    for key in product(START,FEEDS,FEEDS,FEES):
        w,s,e,m=key
        label='|'.join(key)
        ids=dict(window=w,signal=s,execution=e,micro=m)
        a=cases[key]
        status=Counter(r['status'] for r in a['reviews'])
        clock=parts['horizons'][label]
        data=parts['drawdown'][label]
        calendar=parts['median_day'][label]
        assert clock['busy']==status['busy'] and status['late']==clock['late']==calendar['truncated']
        assert status['bought']==len(a['sales'])==data['sales']==clock['time']+clock['stops']
        assert status['blank']==calendar['blank'] and not clock['overlap']
        assert sum(status.values())==calendar['reviews']
        assert status.keys()<=set('blank busy late close open bought'.split())
        nominal=sum(D(t['units'])*(D(t['buy'])+D(t['sell'])) for t in a['sales'])
        commissions=nominal*D('.001')
        extra=D(m)*2*len(a['sales'])/1000000
        tick_and_adverse=D(data['cost'])-extra-commissions
        assert tick_and_adverse>=0
        rows.append(dict(**ids,**data,commission=plain(commissions),extra=plain(extra),
            adverse_and_ticks=plain(tick_and_adverse),positive=sum(D(t['net'])>0 for t in a['sales']),
            stops=clock['stops'],held_hours=clock['holding_hours'],reviews=calendar['reviews'],
            nominations=calendar['nominations'],blank=status['blank'],busy=status['busy'],
            late=status['late'],refused_close=status['close'],refused_open=status['open'],
            missing=0,unresolved=0))
        sales.extend(dict(ids,**t) for t in a['sales'])
    return rows,sales


def execution_events(cases,execution):
    # Only documented differences in exit reason. No new pricing or altered sale paths.
    events=[]
    needed=set()
    for label,p in sorted(execution.items()):
        w,s,m=label.split('|')
        for change in p['changed']:
            if not change['reason_changed']:
                continue
            d,coin=change['decision'],change['symbol']
            t=min(change[f]['exit'] for f in FEEDS)
            ev=dict(window=w,signal=s,micro=m,decision=d,symbol=coin,first_exit=t,
                    delta=change['delta'])
            for f in FEEDS:
                x,=[x for x in cases[w,s,f,m]['sales'] if (x['decision'],x['symbol'])==(d,coin)]
                ev[f]=dict(stop_threshold=plain(D('.85')*D(x['buy'])),
                           reason=x['reason'],net=x['net'],exit=x['exit'])
                needed.add((f,coin,t))
            events.append(ev)
    lows={}
    for path in [P/'recovery/Hours.csv',HERE/'extension/Delta.csv']:
        for row in read(path):
            k=row['feed'],row['symbol'],row['hour']
            if k in needed:
                assert k not in lows
                lows[k]=row['low']
    assert lows.keys()==needed
    for ev in events:
        for f in FEEDS:
            x=ev[f]
            x['low']=lows[f,ev['symbol'],ev['first_exit']]
            assert (D(x['low'])<=D(x['stop_threshold']))==(x['reason']=='stop')
    return events


def evaluate():
    cases,info=all_cases()
    audit=verify(cases,independent())
    parts={n:import_module(n+'.module').analyze(cases) for n in OWNERS}
    accounts_rows,sales=accounts(cases,parts)
    execution=parts['peer_drop']
    nomination=parts['concentration']
    diagonals=parts['omit_jump']['diagonal']
    repeats=parts['omit_jump']['repeats']
    split=parts['breadth']
    assert len(repeats)==len(execution)==len(nomination)==8
    assert len(split)==len(diagonals)==4 and len(sales)==840
    events=execution_events(cases,execution)
    terms=[]
    decisions=[]
    exclusive=[]
    matrix=[]
    for w,m in product(START,FEES):
        cell=w+'|'+m
        effect=split[cell]
        assert D(effect['gap'])==D(diagonals[cell]['delta'])
        matrix.append(dict(window=w,micro=m,**effect))
        for f,short in zip(FEEDS,'KB',strict=True):
            label='|'.join([w,f,m])
            x,n=execution[label],nomination[label]
            assert D(x['delta'])==D(effect['execution_'+short])
            assert D(n['delta'])==D(effect['nominations_'+short])
            size=sum(t['size_changed'] for t in x['changed'])
            exit_time=sum(t['exit_changed'] for t in x['changed'])
            reason=sum(t['reason_changed'] for t in x['changed'])
            review_diffs=sum(a!=b for a,b in zip(cases[w,f,FEEDS[0],m]['reviews'],
                                cases[w,f,FEEDS[1],m]['reviews'],strict=True))
            terms.append(dict(window=w,signal=f,micro=m,**{k:v for k,v in x.items() if not isinstance(v,list)},
                size_changes=size,exit_changes=exit_time,reason_changes=reason,status_changes=review_diffs))
            shared=[]
            for s,side in zip(FEEDS,['k','b'],strict=True):
                net=D(cases[w,s,f,m]['cash'])-8-D(n[side+'_only_net'])
                shared.append(net)
            assert shared[0]-shared[1]==D(n['shared_delta'])
            decisions.append(dict(window=w,execution=f,micro=m,**{k:v for k,v in n.items()
                if not isinstance(v,(dict,list))},k_shared_net=plain(shared[0]),b_shared_net=plain(shared[1])))
            if w=='restart':
                assert len(n['details'])==n['k_only']+n['b_only']
                for rec in n['details']:
                    exclusive.append(dict(execution=f,micro=m,**rec))
    summary=dict(study='PIP-430',parent='PIP-426',research_only=True,new_forward_sales=0,
        split=split,diagonal=diagonals,same_signal=execution,same_execution=nomination,
        restart_overlap=repeats,stop_divergences=events,calendar=parts['median_day'],clock=parts['horizons'])
    outputs={'Accounts.csv':table(accounts_rows),'Sales.csv':table(sales),'Attribution.csv':table(matrix),
        'Execution.csv':table(terms),'Selection.csv':table(decisions),'Restart.csv':table(exclusive),
        'Result.json':text(summary)}
    code=sorted([p for p in HERE.rglob('*') if p.suffix=='.py' or p.name in ('Note.md','Scope.md')])
    receipt=dict(study='PIP-430',agreement=AGREEMENT,scope=SCOPE,delta=DELTA,extension_receipt=RECEIPT,
                inputs=info,audit=audit,credit=0,
                methods={p.relative_to(HERE).as_posix():digest(p) for p in code},
                files={n:sha256(b).hexdigest() for n,b in outputs.items()})
    outputs['Receipt.json']=text(receipt)
    return outputs
