"""PIP-184 only. Seal before scoring. Use only published paths for comparison after independent replay."""
from independent import *
from synthetic import tests
import itertools

def prepare():
    pins=verify_inputs()
    original=json.loads(read(HERE/'Baseline.json'))
    equal(digest(read(HERE/'Baseline.json')),'d8dfb6d1a15cd628629445cf7d65b5ca7788942e5e933b33106318352155ec06','original check')
    equal(original['code'],digest(read(HERE/'independent.py')),'baseline source')
    return dict(pins=pins,checks=tests(),files={s:digest(read(HERE/s)) for s in ('independent.py','synthetic.py','compute.py','Baseline.json')},
                python=sys.version.split()[0],method='rule 1, original and eligible turnover objection only',
                research_only=True,eligible_for_execution=False)

def seal(plan_file,plan_hash):
    data=prepare()
    need(Path(plan_file).name==plan_file and plan_file.endswith('.json'),'plan location')
    equal(digest(read(HERE.parent/plan_file)),plan_hash,'upstream seal')
    data['external']={plan_file:plan_hash}
    data['utc']=datetime.now(UTC).isoformat()
    print(publish('Freeze.json',encode(data),True))

def require_seal():
    sealed=json.loads(read(HERE/'Freeze.json'))
    stamp=sealed.pop('utc')
    external=sealed.pop('external')
    for file,h in external.items():
        equal(digest(read(HERE.parent/file)),h,'unchanged design')
    equal(sealed,prepare(),'source and synthetic seal')
    return digest(read(HERE/'Freeze.json'))

def evaluate(tape,phase,cost,variant):
    group=tape.group
    begin=DATES[group][('validation','later').index(phase)]
    end=DATES[group][('validation','later').index(phase)+1]
    a,b=tape.h(begin),tape.h(end)
    result,state,details=replay(tape,a,b,COSTS[cost],variant=='challenge')
    counts=Counter(state.values())
    veto=counts['reject']
    if veto:result['audit']['veto']=veto
    gross=sum(z[0] for z in details)
    fees=sum(z[1] for z in details)
    closed=result['closed_net']
    equal(gross-fees,closed,'gross less fees')
    equal(sum(z[3]-z[2] for z in details),closed,'settlement')
    equal(result['audit']['signals'],sum(counts[t] for t in ('reject','held','late','small','buy','unpriced','no_entry')),'opportunity accounting')
    equal(result['audit']['reviews'],len(state),'review total')
    bp,flat=COSTS[cost]
    result.update(group=group,id=1,phase=phase,scenario=cost,start=begin,end=end,bps=bp,fee=flat,
                  gross=gross,fees=fees,fixed=result['n']*flat*2,vetoes=veto)
    return result,state

def paired(tape,phase,scenario,baseline,alternative):
    base,b=baseline
    trial,c=alternative
    common=sorted(b.keys()&c.keys())
    both=[i for i in common if b[i]=='buy' and c[i]=='buy']
    blocked=[i for i in common if b[i]=='buy' and c[i]=='reject']
    matched=Counter((b[i],c[i]) for i in common)
    a_prices={e[0]:e for e in base['trades']}
    c_prices={e[0]:e for e in trial['trades']}
    equal(len(both),len(a_prices.keys()&c_prices.keys()),'matched decisions')
    for i in both:
        equal(a_prices[tape.t(i)][:5],c_prices[tape.t(i)][:5],'matched stop and timing')
    shared=sorted(a_prices.keys()&c_prices.keys())
    base_only=sorted(a_prices.keys()-c_prices.keys())
    trial_only=sorted(c_prices.keys()-a_prices.keys())
    shared_delta=sum(c_prices[t][7]-a_prices[t][7] for t in shared)
    extra=sum(c_prices[t][7] for t in trial_only)
    removed=sum(a_prices[t][7] for t in base_only)
    closed_delta=trial['closed_net']-base['closed_net']
    equal(extra-removed+shared_delta,closed_delta,'matched attribution')
    complete=base['net'] is not None and trial['net'] is not None
    gross_delta=trial['gross']-base['gross']
    reduced_fee=base['fees']-trial['fees']
    equal(gross_delta+reduced_fee,closed_delta,'gross and cost attribution')
    return dict(group=tape.group,phase=phase,scenario=scenario,grid_common=len(common),
        original_only_reviews=len(b)-len(common),challenge_only_reviews=len(c)-len(common),
        directly_blocked_closed_original=len(blocked),directly_blocked_original_net=sum(a_prices[tape.t(i)][7] for i in blocked),
        action_pairs={p+'|'+q:n for (p,q),n in matched.items()},
        unchanged_trades=len(shared),original_only_trades=len(base_only),challenge_only_trades=len(trial_only),
        unchanged_trade_sizing_delta=shared_delta,original_only_realized=removed,challenge_only_realized=extra,
        closed_net_difference=closed_delta,closed_gross_difference=gross_delta,closed_fees_saved=reduced_fee,
        net_difference=closed_delta if complete else None,original_sales=base['n'],challenger_sales=trial['n'],
        original_net=base['net'],challenger_net=trial['net'],sol=trial['hold_sol'],
        challenger_without_best=trial['without_best'] if trial['net'] is not None else None,
        both_at_least_100=min(base['n'],trial['n'])>=100,challenger_vetoes=trial['vetoes'])

def calculate(create):
    stamp=require_seal()
    tapes={k:Tape(k) for k in DATES}
    baseline=prior(tapes)
    equal(baseline,json.loads(read(HERE/'Baseline.json'))['baselines'],'baseline repeat')
    results={}
    pairs=[]
    decisions=[]
    for group,phase,scenario in itertools.product(DATES,('validation','later'),COSTS):
        tape=tapes[group]
        variants={}
        for k in ('base','challenge'):
            variants[k]=evaluate(tape,phase,scenario,k)
            results['/'.join((group,phase,scenario,k))]=variants[k][0]
        pairs.append(paired(tape,phase,scenario,variants['base'],variants['challenge']))
        start=DATES[group][int(phase=='later')]
        end=DATES[group][int(phase=='later')+1]
        for i in range(tape.h(start),tape.h(end),6):
            r=tape.signals[i]
            decisions.append([group,phase,scenario,tape.t(i),len(r.ready),len(tape.bars)-len(r.ready),'|'.join(r.passing),
                r.winner,r.quotes6 if r.winner else '',r.quotes24 if r.winner else '',int(r.weak) if r.winner else '',
                *[variants[k][1].get(i,'halted') for k in ('base','challenge')]])
    side=io.StringIO()
    writer=csv.writer(side,lineterminator='\n')
    writer.writerow('group phase scenario time active missing rank winner recent preceding weak base challenge'.split())
    writer.writerows(decisions)
    equal(require_seal(),stamp,'stable inputs')
    objects={'Paths.json':encode(dict(paths=results)),'Decisions.csv':side.getvalue().encode('ascii'),'Pairs.json':encode(pairs)}
    saved={name:publish(name,body,create) for name,body in objects.items()}
    receipt=dict(freeze=stamp,files=saved,accounts=len(results),sales=sum(r['n'] for r in results.values()),
                 unpriced=sum(r['net'] is None for r in results.values()),original_checked=len(baseline),
                 grid_rows=len(decisions),distinct_decision_grids=len({(r[0],r[3]) for r in decisions}),
                 missing_histories_unique_by_basket_time=sum(r[5] for r in decisions if r[2]=='standard'),
                 real_orders=0,eligible_for_execution=False)
    print(publish('Independent.json',encode(receipt),create),receipt)
    for r in pairs:
        print(*(r[k] for k in ('group','phase','scenario','original_sales','challenger_sales','challenger_vetoes','original_net',
                   'challenger_net','closed_gross_difference','closed_fees_saved','net_difference')))

if __name__=='__main__':
    args=sys.argv[1:]
    if len(args)==3 and args[0]=='seal':seal(args[1],args[2])
    elif args in (['record'],['verify']):calculate(args==['record'])
    else:raise ValueError('seal file sha256, record or verify')

