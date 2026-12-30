"""PIP-206 independent paper-account proof. No network, trading or live integration."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from synthetic import cases
from analyze import *

LEAD_PLAN='8219b0aad9e87e770e1593aa481a412931bfed625d971b9779be3527f7381291'
METHOD=('sources.py','ledger.py','monitor.py','synthetic.py','analyze.py','verify.py','Plan.md')

def official():
    reader(LEAD/'Plan.md',LEAD_PLAN)
    reader(CONTRACT,FIELDS)
    return dict(lead=LEAD_PLAN,contract=FIELDS,checker={n:hash_of(ROOT/n) for n in METHOD},
          study_receipts={p.name:list(v) for p,v in RECEIPTS.items()},prior=hash_of(ROOT/'Prior.json'),
          rule='Wait for separate approval after delivering the code and prior check digests.')

def guard(pin):
    must(json.loads(reader(ROOT/'Freeze.json',pin))==official(),'seal mismatch')
    return json.loads(reader(ROOT/'Prior.json'))

def old_inputs(src):
    clock=src['accepted']
    event_digest=fingerprint([[v['decision'],v['symbol'],v['role'],v['entry'],v['observed'],v['kind'],v['ratio'].hex()]
                      for v in clock])
    role_proof=dict(source_sales=src['source_sales'],choices=src['choices'],scores=fingerprint(src['scores']),
          confirmed_scores=len(src['scores']),control_endpoints=src['controls'],
          accepted_starts=len(clock),all_starts=len(src['index']),opportunities=event_digest,
          unlimited_cash_maximum_sales_by_phase={phase:funded_max([v for v in clock if v['phase']==phase]) for phase in ORDER},
          held_through_month=sum(month(p['entry'])!=month(p['observed']) for p in clock),
          last_hour_exits=sum(month(p['observed'])!=month(p['observed']+H) for p in clock))
    must(role_proof['all_starts']==role_proof['accepted_starts']==112)
    return role_proof

def whole_clock_fixture():
    # Invent all ratios and prices, with $8 denomination only. No new-capital score here.
    labels=MONTHS
    setup=dict(choices={m:(1 if i!=13 else 0) for i,m in enumerate(labels)},accepted=[],controls={})
    for index,m in enumerate(labels):
        if index==13:
            continue
        t=stamp(m)
        if index==12:
            t=stamp(labels[index+1])-6*H
        setup['accepted'].append(dict(decision=t,entry=t+H,observed=t+25*H,role=1,
                      symbol='ETHUSDT',kind='time',ratio=1.13 if index%2==0 else .99))
    for phase,first,last in [('validation',100.,50.),('later',75.,125.),('extension',80.,150.)]:
        setup['controls'][phase]=dict(first=first,last=last,symbol='SOLUSDT')
    run_paths={}
    for mode in SIZING:
        for rate in FEES:
            key=mode+'|'+rate
            report,extras=checkpoints(NATIVE,mode,rate,setup)
            must(extras['prefix_identical'] and report['year']['n']==12 and report['full']['n']==15)
            must(extras['year']['benchmark']['entry_price']==extras['full']['benchmark']['entry_price']==100.)
            must(extras['year']['benchmark']['exit_price']==125. and extras['full']['benchmark']['exit_price']==150.)
            must(report['monthly'][13]['n']==1 and report['monthly'][13]['buys']==0)
            must(report['monthly'][12]['open_cost']>0)
            must(len(extras['full']['balances']['rollovers'])==2)
            run_paths[key]=report
    for rate in FEES:
        must(differences(run_paths,rate,'full')['shared']==15 and differences(run_paths,rate,'year')['shared']==12)
    month_rows,account_rows=rows(run_paths)
    must(same_csv(account_rows,csv_bytes(account_rows),('case','rate','horizon'))==12)
    must(same_csv(month_rows,csv_bytes(month_rows),('case','rate','month'))==96)
    return dict(nominal_start=NATIVE.initial,synthetic_prices=True,matched_paths=6,annual_and_full=True,
                cash_switch_carry=True,single_passive_lot=True,prefix_identical=True,checked_rollovers=2,
                trade_levels_and_rates=True,all_ledgers=fingerprint(run_paths))

def preflight(save_it):
    def restrict(action,args):
        if action in ('open','os.listdir','os.scandir'):
            path=str(args[0]).replace('\\','/').lower()
            must('/later_archive' not in path,'raw price archive outside scope')
            if '/teams/moving_policy/' in path:
                must('/counterexample/' in path or path.endswith('/moving_policy/plan.md'),'lead outcome prohibited')
            if '/teams/moving_size/' in path:
                must(path.endswith('/moving_size/schema.md'),'other result prohibited')
    sys.addaudithook(restrict)
    reader(LEAD/'Plan.md',LEAD_PLAN)
    src=get_sources()
    summary=old_inputs(src)
    old=verify_nominal(src)
    small=cases()
    fake=whole_clock_fixture()
    counts={k:sum(r[k] for r in old) for k in ('reviews','months','sales','controls')}
    must(counts==dict(reviews=11688,months=96,sales=672,controls=18))
    result=dict(previous=summary,prior_reproduction=old,totals=counts,fixtures=small,simulated_calendar=fake)
    print('prior',fingerprint(result),'nominal only',counts,'invented cases',len(small))
    if save_it:
        save('Prior.json',result)
        lock=save('Freeze.json',official())
        must(guard(lock)['totals']==counts)
        print('freeze',lock)

def emit_csv(name,data):
    dest=ROOT/name
    must(dest.resolve()==dest and dest.parent==ROOT)
    raw=csv_bytes(data)
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(raw)
    must(reader(dest)==raw,'preserve original '+name)
    return hash_of(dest)

def authorized(pin):
    # The operator releases this branch only after the checker seal is delivered.
    known=guard(pin)
    src=get_sources()
    must(old_inputs(src)==known['previous'],'changed source clock')
    policy=Policy(40_000*MICRO,3_100*MICRO,4_100*MICRO)
    paths={}
    proofs={}
    for case in SIZING:
        for rate in FEES:
            tag=case+'|'+rate
            paths[tag],proofs[tag]=checkpoints(policy,case,rate,src)
    monthly,summaries=rows(paths)
    dollars={rate:{period:differences(paths,rate,period) for period in ('year','full')} for rate in FEES}
    facts=dict(opening=policy.initial,fixed=policy.fixed,flat_limit=policy.flat_limit,
          prior_hash=known['previous']['opportunities'],choices=src['choices'],scores=src['scores'],
          events=src['accepted'],analyses=proofs,head_to_head=dollars)
    files={'Paths.json':save('Paths.json',paths),'Monthly.csv':emit_csv('Monthly.csv',monthly),
           'Accounts.csv':emit_csv('Accounts.csv',summaries),'Evidence.json':save('Evidence.json',facts)}
    receipt=save('Independent.json',dict(freeze=pin,files=files))
    print('independent',receipt,'paths',files['Paths.json'])
    for k,b in paths.items():
        print(k,*[(b[h]['n'],b[h]['net'],b[h]['no_best_net'],b[h]['four'],b[h]['ten']) for h in ('year','full')])

def against(pin,answer,reference):
    guard(pin)
    result=json.loads(reader(ROOT/'Independent.json',answer))
    must(result['freeze']==pin)
    for name,h in result['files'].items():
        reader(ROOT/name,h)
    paths=json.loads(reader(ROOT/'Paths.json'))
    status=compare(paths,reference)
    status.update(freeze=pin,independent=answer)
    print('match',save('Match.json',status),status)

if __name__=='__main__':
    runtime()
    op,*args=sys.argv[1:]
    must(all(len(h)==64 and set(h)<=set('0123456789abcdef') for h in args),'SHA256 pins')
    if op in ('test','freeze') and not args:
        preflight(op=='freeze')
    elif op=='released' and len(args)==1:
        try:
            authorized(*args)
        except Exception as exc:
            save('CalculationFailure.json',dict(freeze=args[0],issue=str(exc)))
            raise
    elif op=='match' and len(args)==3:
        try:
            against(*args)
        except Exception as exc:
            save('ComparisonFailure.json',dict(inputs=args,issue=str(exc)))
            raise
    else:
        raise SystemExit('test | freeze | released CHECKER | match CHECKER INDEPENDENT COMPUTED')
