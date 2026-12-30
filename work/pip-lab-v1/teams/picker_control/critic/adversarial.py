"""Run hand-specified cases on the PIP-202 engine. No archived observations are changed."""
import sys,math,inspect
from pathlib import Path
from collections import Counter
from fractions import Fraction
from hashlib import sha256
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent)]
from fixtures import check_runtime,read,save,digest,raw_net,MONTHS,H,T0,FEES,START,FLAT,stamp,month,event,block
import replay as lead


def expected_stake(balance,size):
    return 10000*int(Fraction(31*balance,4000000)) if size=='Growth' else FLAT


def prior_cases(rows):
    report=[]
    for s in rows:
        got=lead.score(s['book'],stamp(MONTHS[0]),T0)
        for k,v in dict(score=s['score'],status=s['status'],**s['counts']).items():
            assert got[k]==v,(s['name'],k,v,got)
        report.append(dict(test=s['name'],status=got['status'],score=got['score'],pending=got['pending']))
    tie={7:None,8:0,4:-123,11:2,2:2,9:1}
    checks=[(tie,2),({7:None,8:0,4:-123},0),({12:1},12),({},0),
            ({3:2,2:3,1:1},2),({k:125 for k in range(12,0,-1)},1)]
    for values,result in checks:
        assert lead.choose({k:{'score':v} for k,v in values.items()})==result
    return dict(score_tests=report,choice_tests=len(checks))


def funding_and_rates():
    monetary=boundary=rounding=0
    binary=[]
    for cost,(bp,fee) in FEES.items():
        cutoff=math.ceil(Fraction(420000*800,62))
        for size in ('Growth','Flat'):
            for base in [0,cutoff-1,cutoff,cutoff+1,START-1,START,START+1,80000000,
                         (FLAT+2*fee)*10-1,(FLAT+2*fee)*10,(FLAT+2*fee)*10+1]:
                goal=expected_stake(base,size)
                assert lead.ticket(base,size)==goal
                need=goal+2*fee
                for free in [0,need-1,need,need+1,base]:
                    expect='minimum' if goal<420000 else 'allow' if need<=free and 10*need<=base else 'limit'
                    assert lead.admit(base,free,size,cost)==(expect,goal)
                    boundary+=1
        for stake in (420000,430000,610000,620000,630000,660000,990000,1300000):
            for cents in [1,314131,stake-1,stake,stake+1,1350001]:
                factor=pow((10000-bp)/10000,2)
                candidate=cents/(stake*factor)
                for q in [math.nextafter(candidate,0),candidate,math.nextafter(candidate,math.inf),
                          0.85,1.0,1.000001,1.121314151617]:
                    gross,credit,net=raw_net(stake,q,cost)
                    assert lead.value(stake,q,cost)==(gross,credit,net)
                    assert credit-fee-(stake+fee)==net and gross-net>=2*fee
                    monetary+=1
                    alt=int((stake*q)*factor)
                    if alt!=credit:
                        rounding+=1
                        if len(binary)<4:
                            binary.append(dict(cost=cost,stake=stake,ratio=q,credit=credit,alternative=alt))
    return dict(funding=boundary,monetary=monetary,changed_by_operation_order=rounding,
                operation_order_examples=binary,whole_cent_floor_balance=cutoff)


def check_clocks(s,cost,size):
    books={int(k):v for k,v in s['books'].items()}
    roles=tuple(s['roles'])
    args=(books,MONTHS,roles,size,cost)
    summary,pos,reviews,spans=lead.simulate(*args,trace=True)
    brief,short,empty,brief_months=lead.simulate(*args,trace=False)
    assert (brief,short,empty,brief_months)==(summary,pos,[],spans)
    assert [o['decision'] for o in pos]==[T0+q*H for q in s['purchases']],s['name']
    audit={x['decision']:x for x in reviews}
    for k,v in s['states'].items():
        actual=audit[T0+int(k)*H]
        assert actual['action']==v,(s['name'],k,v,actual)
    assert len(audit)==(stamp('2025-03')-stamp('2025-01'))//(6*H)==len(reviews)
    fee=FEES[cost][1]
    balance=free=START
    exposure=Counter()
    settlements=Counter()
    closed=0
    for o in pos:
        role=roles[MONTHS.index(month(o['decision']))]
        assert role==o['role']
        e,=[r for r in books[role]['events'] if r['decision']==o['decision']]
        assert all(e[k]==o[k] for k in ('entry','observed','symbol','kind','ratio'))
        stake=expected_stake(balance,size)
        assert stake==o['stake'] and balance==o['settled_before']
        assert o['debit']==stake+fee
        free-=int(stake+fee)
        assert free==o['available_open']
        paid=e['kind']!='unpriced'
        for t in range(o['entry'],o['observed']+(H if paid else 0),H):
            exposure[month(t)]+=1
        if paid:
            gross,credit,net=raw_net(stake,e['ratio'],cost)
            balance+=net
            free+=credit-fee
            assert balance==free==o['settled_after']
            assert (o['gross'],o['credit'],o['net'],o['receipt'])==(gross,credit,net,credit-fee)
            settlements[month(o['observed'])]+=net
            closed+=1
        else:
            assert all(o[k] is None for k in ['net','credit','receipt','settled_after','gross','fees'])
    loss=s['loss']
    assert summary['complete']==(not loss)
    assert summary['booked']==balance-START and summary['available']==free
    assert summary['sales']==closed and summary['missing']==len(pos)-closed
    assert summary['source_censored']==int(bool(loss and loss[0]=='source_censored'))
    assert summary['outside_after_reserve']==free-fee*(len(pos)-closed)
    assert summary['exposed_hours']==sum(exposure.values())
    if loss:
        assert summary['unresolved']['kind']==loss[0]
        assert summary['unresolved']['time']==T0+H*loss[1]
        assert all(summary[k] is None for k in ['net','final','without_best','without_month','without_asset'])
    else:
        assert summary['final']==balance==free and summary['net']==balance-START
    for srow in spans:
        m=srow['month']
        unknown=loss and m>=month(T0+H*loss[1])
        assert srow['known_net']==settlements[m]
        assert srow['net']==(None if unknown else settlements[m])
        assert srow['exposed_hours']==exposure[m]
        if unknown:
            assert srow['status']=='unknown' and srow['ending_settled'] is None
    assert spans[0]['open_at_end']==sum(o['entry']<T0 and (o['kind']=='unpriced' or o['observed']>=T0) for o in pos)
    assert spans[1]['from_prior_month']==sum(o['entry']<T0<=o['observed'] and o['kind']!='unpriced' for o in pos)
    return dict(test=s['name'],size=size,cost=cost,sales=closed,booked=balance-START,
                net=summary['net'],exposed_hours=summary['exposed_hours'],failure=loss[0] if loss else None)


def loss_paths(books):
    cases=[]
    for cost,(_,fee) in FEES.items():
        for size in ('Growth','Flat'):
            summary,pos,reviews,spans=lead.simulate({1:books['1']},MONTHS,(1,1),size,cost)
            balance=START
            expected_count=0
            for e in books['1']['events']:
                request=expected_stake(balance,size)
                if request<420000 or (request+2*fee)*10>balance:
                    break
                balance+=raw_net(request,.85,cost)[2]
                expected_count+=1
            denied=sum(x['action'] in ('limit','minimum') for x in reviews)
            assert expected_count==len(pos)==summary['sales']
            assert summary['final']==balance==summary['available']
            assert denied==48-expected_count==summary['rejected'] and denied>0
            assert summary['drawdown']==START-balance
            assert summary['without_best']==summary['without_asset']==summary['without_month']==balance-START
            assert all(o['net']<0 for o in pos)
            assert sum(s['blocked'] for s in spans)==denied
            cases.append(dict(cost=cost,size=size,sales=len(pos),denials=denied,final=balance))
    return cases


def rejected_examples():
    failures=[]
    def reject(case,fn):
        try:
            fn()
        except (ValueError,AssertionError):
            failures.append(case)
        else:
            raise AssertionError('Expected failure '+case)
    for i,q in enumerate([0,-1,float('nan'),float('inf')]):
        reject('invalid_ratio_'+str(i),lambda:lead.value(620000,q,'standard'))
    for i,s in enumerate([0,-1,1.5]):
        reject('invalid_size_'+str(i),lambda:lead.value(s,1.1,'stress'))
    reject('negative_balance',lambda:lead.ticket(-1,'Flat'))
    reject('unknown_size',lambda:lead.ticket(START,'Any'))
    reject('reversed_month',lambda:lead.score(block(1,[]),T0,T0-H))
    def run(book,months=MONTHS):
        return lead.simulate({1:book},months,(1,1),'Flat','standard')
    one=event(-6,'time',7,1.10)
    reject('duplicate',lambda:run(block(1,[one,one])))
    reject('restart_after_gap',lambda:run(block(1,[event(-24,'unpriced',-23),one])))
    reject('unknown_month',lambda:run(block(1,[]),('2025-01','2025-03')))
    reject('short_left',lambda:run(block(1,[],left='2025-02')))
    reject('short_right',lambda:run(block(1,[],right='2025-02')))
    reject('entry_at_decision',lambda:run(block(1,[dict(one,entry=one['decision'])])))
    reject('non_grid',lambda:run(block(1,[dict(one,decision=one['decision']+100)])))
    reject('absent_source',lambda:lead.simulate({1:block(1,[])},MONTHS,(1,2),'Flat','standard'))
    return failures


if __name__=='__main__':
    check_runtime()
    for path,h in read(HERE/'FixtureReceipt.json')['sha256'].items():
        assert digest(HERE/path)==h
    f=read(HERE/'Fixtures.json')
    prior=prior_cases(f['score'])
    print('Prior history',len(prior['score_tests']),prior['choice_tests'])
    clocks=[check_clocks(row,cost,size) for row in f['clocks'] for cost in FEES for size in ('Flat','Growth')]
    loss=loss_paths(f['denials'])
    fees=funding_and_rates()
    invalid=rejected_examples()
    print('Clocks',len(clocks),'loss',loss,'fees',fees,'invalid',len(invalid))
    core=['score','choose','value','ticket','admit','simulate','_summarize_months']
    receipt=dict(units='integer microdollars',clocks=clocks,denials=loss,fees=fees,rejected=invalid,
                 prior=prior,sha256={p:digest(HERE/p) for p in ['adversarial.py','FixtureReceipt.json']},
                 core_functions={name:sha256(inspect.getsource(getattr(lead,name)).encode()).hexdigest() for name in core})
    save('Adverse.json',receipt)
