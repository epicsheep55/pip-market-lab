"""PIP-202 compare independent schedules to saved evidence without executing the lead code."""
import csv,gzip,sys
from pathlib import Path
from itertools import product
from collections import Counter,defaultdict
from functools import lru_cache
from statistics import median
from fractions import Fraction
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from fixtures import START,SRC,ROOT,FEES,check_runtime,digest,read,save,H
import oracle as o

o.month=lru_cache(None)(o.month)
o.labels=lru_cache(None)(o.labels)
DATA=['Paths.csv','Policies.csv','Scores.csv','Choices.csv','Months.csv','Positions.csv',
      'Reviews.csv','AllSales.csv.gz','InputChecks.json','Controls.json','Timing.csv',
      'TradePairs.csv','Overview.csv','Attribution.csv','Calendar.csv','Constant.csv',
      'Distribution.csv','Tests.json','Methods.json']
seen=Counter()
fields=Counter()


def rows(name):
    with (ROOT/name).open(encoding='utf-8',newline='') as f:
        yield from csv.DictReader(f)


def local(name):
    with (HERE/name).open(encoding='utf-8',newline='') as f:
        return list(csv.DictReader(f))


def case(r):
    return (r['phase'],r.get('sizing',r.get('size')),r['cost'])


def code(t):
    return '-'.join(map(str,t))


def policy(n):
    return 'Seed202' if n=='Seeded' else n


def index(data,names,by_case=True):
    result={}
    for row in data:
        key=(case(row) if by_case else ())+tuple(row[m] for m in names)
        assert key not in result,(key,row)
        result[key]=row
    return result


def match(name,row,expected):
    o.compare(row,**expected)
    seen[name]+=1
    fields[name]+=len(expected)


def source_checks(plans):
    scores=sorted(o.archived('Scores.csv'),key=lambda r:(r['phase'],r['month'],r['role']))
    observed=sorted(rows('Scores.csv'),key=lambda r:(r['phase'],r['month'],r['role']))
    assert len(observed)==144
    for expected,actual in zip(scores,observed,strict=True):
        match('Scores',actual,expected)
    choices=index(rows('Choices.csv'),['phase','month'],by_case=False)
    for phase,(_,_,_,report) in plans.items():
        for r in report:
            pool=r['positive']
            m=r['month']
            match('Choices',choices.pop((phase,m)),dict(phase=phase,month=m,source_phase=r['source'],
                    prior=r['prior'],eligible=12,positive_count=len(pool),positive_ids=code(pool),
                    selected=r['winner'],previous_net=r['score'],prior_pending=r['pending'],
                    prior_boundary=r['boundary'],prior_canceled=0,forced_positive=int(len(pool)==1),
                    active=int(bool(pool)),seeded=r['seeded']))
    assert not choices
    controls={k:v for k,v in read(SRC/'Controls.json').items() if k.startswith('majors/')}
    assert controls==read(ROOT/'Controls.json')
    assert len(controls)==6


def check_histories(plans):
    # Validate a complete universe before using any mean. The scope has no necessary gaps.
    expected_paths=set()
    for phase,(named,positive,timing,_) in plans.items():
        for size,cost in product(o.SIZES,FEES):
            expected_paths.update((phase,size,cost,code(x)) for x in set(named.values())|set(positive)|set(timing))
    local_paths={(r['phase'],r['size'],r['cost'],code(map(int,r['schedule'].split('-')))):r for r in local('Paths.csv')}
    assert expected_paths==local_paths.keys()
    reported=index(rows('Policies.csv'),['policy'])
    snapshots=index(rows('Calendar.csv'),['policy','month'])
    reports=list(rows('Paths.csv'))
    outcomes={}
    histories={}
    iterator=rows('Months.csv')
    with gzip.open(ROOT/'AllSales.csv.gz','rt',encoding='utf-8',newline='') as stream:
        sales=csv.DictReader(stream)
        for published in reports:
            phase,size,cost=key=case(published)
            plan=tuple(map(int,published['schedule'].split('-')))
            identity=key+(code(plan),)
            expected_paths.remove(identity)
            meta=dict(phase=phase,sizing=size,cost=cost,schedule=code(plan))
            route=o.simulate(phase,plan,size,cost)
            summary,positions,choices=route
            monthly=o.monthly(phase,plan,route)
            offer_counts=Counter(x[0] for x in choices.values())
            status=Counter(r['status'] for r in monthly)
            details=dict(**summary,**meta,available=summary['final'],outside_after_reserve=summary['final'],
                    overlap=offer_counts['overlap'],minimum=offer_counts['minimum'],limit=offer_counts['limit'],
                    bought=len(positions),stop_sales=sum(p['kind']=='stop' for p in positions),
                    stake_min=min((p['stake'] for p in positions),default=None),
                    stake_max=max((p['stake'] for p in positions),default=None),
                    stakes_above_62=sum(p['stake']>620000 for p in positions),
                    stakes_below_62=sum(p['stake']<620000 for p in positions),
                    distinct=len({p['symbol'] for p in positions}),winning_months=status['gain'],
                    losing_months=status['loss'],flat_months=status['flat'],unknown_months=0,
                    no_entry=0,censored=0,halted=0,span_hours=(o.stamp(o.DATES[phase][1])-o.stamp(o.DATES[phase][0]))//H,
                    to_cash=sum(x!=0 and y==0 for x,y in zip(plan,plan[1:])),
                    from_cash=sum(x==0 and y!=0 for x,y in zip(plan,plan[1:])))
            own=local_paths[identity]
            assert own['order_identity']==o.fingerprint(positions)
            for k,v in summary.items():
                assert own[k]==str(v)
            calls=Counter(r['action'] for r in o.reviews(phase,plan,route))
            details.update(reviews=sum(calls.values()),cash=calls['cash'],occupied=calls['occupied'],
                           no_start=calls['no_start'])
            assert calls['overlap']==offer_counts['overlap']
            match('Paths',published,dict(**details,positive=own['positive'],timing=own['timing']))
            outcomes[identity]=details
            for row in positions:
                match('AllSales',next(sales),dict(**meta,**row))
            for row in monthly:
                match('Months',next(iterator),dict(**meta,**row))
            names={policy(n) for n,x in plans[phase][0].items() if x==plan}
            assert names==set(published['policies'].split())
            for label in names:
                lookup=key+(label,)
                histories[lookup]=(plan,route,monthly)
                match('Policies',reported.pop(lookup),dict(**details,policy=label))
                if label in ('Monthly','Matched10','Always10','Seed202'):
                    for m in monthly:
                        match('Calendar',snapshots.pop(lookup+(m['month'],)),
                              dict(month=m['month'],role=m['role'],purchases=m['purchases'],sales=m['sales'],
                                   carried=m['from_prior_month'],net=m['net'],settled=m['ending_settled'],
                                   available=m['available'],exposed_hours=m['exposed_hours'],end_open=m['open_at_end']))
        assert next(sales,None) is None
    assert next(iterator,None) is None and not expected_paths and not reported and not snapshots
    assert len(histories)==312 and len(outcomes)==2214
    for filename in ['Positions','Reviews']:
        groups=defaultdict(list)
        for row in rows(filename+'.csv'):
            groups[case(row)+(row['policy'],)].append(row)
        assert len(groups)==(312 if filename=='Positions' else 72)
        for key,readings in groups.items():
            plan,route,_=histories[key]
            expected=route[1] if filename=='Positions' else o.reviews(key[0],plan,route)
            for r,x in zip(readings,expected,strict=True):
                match(filename,r,dict(schedule=code(plan),**x))
    return outcomes,histories


def pair_checks():
    # Match by exact timestamps and exit cause within each fee and size.
    cols=['comparison','symbol','decision','entry','sale','reason']
    actual=index(rows('TradePairs.csv'),cols)
    aid=index(rows('Attribution.csv'),['comparison'])
    grouped=defaultdict(list)
    for r in local('TradeDifferences.csv'):
        key=case(r)+tuple(r[k] for k in cols)
        match('TradePairs',actual.pop(key),{k:v for k,v in r.items() if k not in ('size','fees_change','gross_change')})
        grouped[case(r)+(r['comparison'],)].append(r)
    assert not actual
    for k,items in grouped.items():
        changes=sum(r['match']=='shared' and r['target_stake']!=r['baseline_stake'] for r in items)
        identical=all(r['match']=='shared' and r['target_stake']==r['baseline_stake'] and
                      r['target_role']==r['baseline_role'] and r['target_net']==r['baseline_net'] for r in items)
        counts=Counter(r['match'] for r in items)
        expected=dict(delta=sum(int(x['delta']) for x in items),target_sales=len(items)-counts['baseline_only'],
                      baseline_sales=len(items)-counts['target_only'],same_ledger=int(identical),shared_size_changes=changes)
        for name in ('target_only','shared','baseline_only'):
            expected[name+'_count']=counts[name]
            expected[name+'_delta']=sum(int(x['delta']) for x in items if x['match']==name)
        match('Attribution',aid.pop(k),expected)
    assert not aid


def aggregate(plans,outcomes,histories):
    over=index(rows('Overview.csv'),[])
    ref=index(rows('Distribution.csv'),['comparison'])
    all_timing=index(rows('Timing.csv'),['schedule'])
    constants=index(rows('Constant.csv'),['role'])
    gates=index(read(ROOT/'Tests.json'),[])
    for key in product(plans,o.SIZES,FEES):
        phase,size,cost=key
        labels,positive,timing,decisions=plans[phase]
        fetch=lambda p:outcomes[key+(code(p),)]
        actual=fetch(labels['Monthly'])
        main=actual['final']
        match10=fetch(labels['Matched10'])['final']
        always10=fetch(labels['Always10'])['final']
        fixed=[labels[f'Matched{i:02}'] for i in o.ALL]
        means={}
        for label,grp in [('positive',positive),('constant',fixed),('timing',timing)]:
            cases=[fetch(r) for r in grp]
            v=[r['final'] for r in cases]
            assert all(r['complete'] and not r['missing'] and not r['source_censored'] for r in cases)
            mean=Fraction(sum(v),len(grp))
            means[label]=mean
            row=ref.pop(key+(label,))
            match('Distribution',row,dict(paths=len(v),denominator=len(v),mean_final_numerator=sum(v),
                    above_cash=sum(x>START for x in v),below_cash=sum(x<START for x in v),at_cash=v.count(START),
                    above_monthly=sum(x>main for x in v),below_monthly=sum(x<main for x in v),tied_monthly=v.count(main),
                    above_actual_matched10=sum(x>match10 for x in v),tied_actual_matched10=v.count(match10),
                    without_best_positive=sum(r['without_best']>0 for r in cases),
                    sales_min=min(r['sales'] for r in cases),sales_max=max(r['sales'] for r in cases),
                    hours_min=min(r['exposed_hours'] for r in cases),hours_max=max(r['exposed_hours'] for r in cases),
                    overlap_rejections=sum(r['overlap'] for r in cases),
                    affordability_rejections=sum(r['rejected'] for r in cases),
                    paths_with_rejections=sum(r['rejected']>0 for r in cases)))
            assert float(row['median_final'])==median(v)
            assert abs(float(row['mean_final'])-float(mean))<1e-6
            assert abs(float(row['mean_net'])-float(mean-START))<1e-6
        for i,p in enumerate(fixed,1):
            same=fetch(p)
            always=fetch(labels[f'Always{i:02}'])
            match('Constant',constants.pop(key+(str(i),)),dict(active=code(p),matched=same['final'],
                  always=always['final'],skipping_effect=same['net']-always['net'],picker_minus_matched=main-same['final'],
                  sales=same['sales'],wins=same['wins'],hours=same['exposed_hours'],costs=same['fees'],
                  without_best=same['without_best'],blocked=same['rejected'],carry=same['cross_month_sales']))
        for p in timing:
            stats=fetch(p)
            states=o.monthly(phase,p,o.simulate(phase,p,size,cost))
            inactive=[r for r in states if r['role']==0]
            assert all(x['purchases']==0 for x in inactive)
            match('Timing',all_timing.pop(key+(code(p),)),dict(cash_instructions=' '.join(x['month'] for x in inactive),
                  actual=int(p==labels['Matched10']),final=stats['final'],net=stats['net'],sales=stats['sales'],fees=stats['fees'],
                  hours=stats['exposed_hours'],carried_sales_in_cash=sum(x['from_prior_month'] for x in inactive),
                  cash_instruction_hours_exposed=sum(x['exposed_hours'] for x in inactive),
                  cash_instruction_net=sum(x['net'] for x in inactive),delta_vs_actual=stats['final']-match10,
                  without_best=stats['without_best']))
        sol=START+o.HOLD[phase,cost]
        row=over.pop(key)
        match('Overview',row,dict(picker_final=main,picker_net=main-START,always_long=always10,matched_long=match10,
              long_all_months_net=always10-START,skipping_effect=match10-always10,picking_effect=main-match10,
              vs_always_long=main-always10,vs_sol=main-sol,sol_final=sol,seeded_example=fetch(labels['Seeded'])['final'],
              sales=actual['sales'],without_best=actual['without_best'],without_asset=actual['without_asset'],
              without_month=actual['without_month'],fees=actual['fees'],gross=actual['gross'],active_months=6-actual['cash_months'],
              hours=actual['exposed_hours'],forced_active=sum(len(d['positive'])==1 for d in decisions),
              direct_switches=actual['direct_switches'],blocked=actual['rejected']))
        assert abs(float(row['uniform_positive_mean'])-float(means['positive']))<1e-6
        assert abs(float(row['uniform_constant_mean'])-float(means['constant']))<1e-6
        gate=gates.pop(key)
        expected=dict(above_cash=main>START,above_matched_long=main>match10,above_mean_constant=main>means['constant'],
                      above_mean_positive=main>means['positive'],above_sol=main>sol,complete=True,
                      fresh=False,hundred_sales=actual['sales']>=100,positive_without_asset=actual['without_asset']>0,
                      positive_without_best=actual['without_best']>0,positive_without_month=actual['without_month']>0,
                      size_verified=False)
        assert gate['tests']==expected and gate['advance']==all(expected.values()) and gate['sensitivity_only']==(cost=='lower')
        seen['Tests']+=1
        fields['Tests']+=len(expected)+2
    assert not over and not ref and not all_timing and not constants and not gates


if __name__=='__main__':
    check_runtime()
    receipt=read(ROOT/'Methods.json')
    for name,h in receipt['sha256'].items():
        assert digest(ROOT/name)==h
    for check in ['Adverse.json','Independent.json','Counterexamples.json']:
        for name,h in read(HERE/check)['sha256'].items():
            assert digest(HERE/name)==h
    o.source()
    plans={phase:o.schedules(phase) for phase in ('validation','later')}
    source_checks(plans)
    outcomes,histories=check_histories(plans)
    pair_checks()
    aggregate(plans,outcomes,histories)
    audit=dict(checked_rows=dict(seen),checked_fields=dict(fields),units='integer microdollars',task='PIP-202',
               source_files={f:digest(ROOT/f) for f in DATA},
               critic_files={f:digest(HERE/f) for f in ['Adverse.json','Independent.json','Counterexamples.json','verify.py']})
    save('Reconciliation.json',audit)
    print('counts',dict(seen),'fields',dict(fields))
