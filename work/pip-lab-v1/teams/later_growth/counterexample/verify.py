"""PIP-201 independent cutoff challenge. Python 3.12 -B -I -S only."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from compare import *
from features import feature_proof
from fixtures import fixture_checks

FILES=('source.py','features.py','chronicle.py','accounts.py','fixtures.py','compare.py','verify.py','Plan.md')

def seal():
    return dict(files={name:hashed(HERE/name) for name in FILES},
                pin=dict(lead_plan=DESIGN,study_plan=OLD_PLAN,prior_calendars=OLD_CAL,
                         prior_computed=OLD_FILE,protocol=PROTOCOL,run01=RECEIPT,
                         july_manifest=OLD_ARCH),preflight=hashed(HERE/'Preflight.json'),
                release='Explicit operator permission and manifest SHA256 required before reading the next tape')

def verify_lock(pin):
    exact(json.loads(read(HERE/'Freeze.json',pin)),seal(),'frozen code')
    return json.loads(read(HERE/'Preflight.json'))

def old_evidence(phase,streamed,arms):
    count=original_check(streamed,arms,phase)
    events,counts,signals,starts=streamed
    return dict(native_sales=count,review_times=len(signals),decision_series=digest(pack(signals)),
            events=digest(pack(events)),starts=digest(pack(starts)),counters=digest(pack(counts)))

def challenge(past):
    c=past['contrasts']
    return dict(choices=past['choices'],contrast=c,
          stale_changes=sum(v['stale']!=v['chosen'] for v in c.values()),
          lookahead_changes=sum(v['invalid_current']!=v['chosen'] for v in c.values()),
          score_cutoff_earlier_opens=sum(x['earlier_opens'] for x in past['scores']),
          omitted_boundary=sum(x['boundary'] for x in past['scores']),
          pending=sum(x['pending'] for x in past['scores']),
          score_eligible=sum(x['closed'] for x in past['scores']),
          caps={k:{f:v for f,v in row.items() if f!='kept'} for k,row in past['caps'].items()},
          mutations=past['perturbations'])

def calibration():
    # Reject any accidental access to a later raw archive or another extension result.
    def guard(action,args):
        if action in ('open','os.listdir','os.scandir'):
            key=str(args[0]).lower().replace('\\','/')
            need('/later_archive' not in key and '/later_prices' not in key,'outside prior scope')
            need('/later_growth/' not in key or '/counterexample' in key or key.endswith('/later_growth/plan.md'),
                 'outside checker scope')
    sys.addaudithook(guard)
    tape,mood,arms,july=prior()
    data=dict(july=july,features=feature_proof(tape,mood),source={},windows={},
              synthetic=fixture_checks())
    previous=None
    for phase in ('explore','validation','later'):
        left,right=ts(arms[1][phase]['start']),ts(arms[1][phase]['end'])
        replay=stream(tape,mood,left,right)
        data['source'][phase]=old_evidence(phase,replay,arms)
        if previous is not None:
            past=process(previous,replay,tape,mood,left,right,phase)
            comparison=prior_only(past)
            data['windows'][phase]=dict(timing=challenge(past),proof=comparison)
        previous=replay[0]
    winner,first_scores=rank(previous,L)
    stale=rank(previous,ts('2026-07'))[0]
    first=signal(tape,mood,L)
    need(winner==10 and first_scores[winner]['score']==100820 and stale==0,'old July cutoff')
    need(first[10]=='BNBUSDT' and first[8]=='ETHUSDT' and len([x for x in first.values() if x])==2)
    need(sum(d['native_sales'] for d in data['source'].values())==3434)
    data.update(first=dict(winner=winner,stale=stale,scores=first_scores,signals=first,
         feature_first=L-168*H,feature_last=L-H,mood_day=L-DAY,
         mood_days_required=(R-L)//DAY,mood_days_present=sum(t in mood for t in range(L-DAY,R-DAY,DAY))),
         periods=dict(july_bars=sum(v['hours'] for v in july.values()),
                      next_reviews=(R-L)//(6*H),decision_grid_hours=6))
    first_hash=once('Preflight.json',data)
    lock=once('Freeze.json',seal())
    need(verify_lock(lock)['first']['winner']==winner)
    print('old only',first_hash,'freeze',lock,'fixtures',len(data['synthetic']))

def timed_extension(pin,manifest):
    old=verify_lock(pin)
    tape,mood,arms,_=prior()
    earlier=stream(tape,mood,ts('2026-02'),L)
    exact(old_evidence('later',earlier,arms),old['source']['later'],'original later history')
    winner,scores=rank(earlier[0],L)
    need(winner==old['first']['winner'] and {str(i):s for i,s in scores.items()}==old['first']['scores'])
    predicted=signal(tape,mood,L)
    need({str(i):s for i,s in predicted.items()}==old['first']['signals'])
    # The archive is accessible only in the explicit release branch, after all old checks.
    extension=released(manifest)
    hours={s:len(extension[s]) for s in SYMS}
    need(sum(hours.values())==20496)
    panel={s:{**{k:tape[s][k] for k in range(L-168*H,L,H)},**extension[s]} for s in SYMS}
    flow=stream(panel,mood,L,R)
    need(flow[2][L]==predicted and len(flow[2])==488)
    evidence=process(earlier[0],flow,panel,mood,L,R,'extension')
    need(evidence['choices']['2026-08']==winner)
    for x in evidence['scores']:
        stamp=ts(x['month'])
        need(x['latest_known'] is None or ts(x['prior_month'])<x['latest_known']<stamp)
    need(len(evidence['reviews'])==18*488 and len(evidence['scores'])==48)
    initial=[x for x in evidence['positions'] if x['policy']=='Monthly' and x['decision']==L]
    need(len(initial)==6 and all(x['symbol']==predicted[winner] and x['role']==winner and
                                x['entry']==L+H and x['settled_before']==START and x['stake']==620000 for x in initial))
    need(all(x['entry']>=L+H and x['observed']<R for x in evidence['positions']))
    before=once('Detailed.json',evidence)
    summary=dict(freeze=pin,manifest=manifest,detailed=before,
          history_hours_per_asset=168,archive_hours=hours,decision_times=len(flow[2]),
          signal_checks=len(flow[2])*len(ROLES),first_decision=predicted,
          first_decisions_using_july=sum(t-168*H<L for t in flow[2]),
          native_sales=sum(len(e) for e in flow[0].values()),
          native_audits=flow[1],timing=challenge(evidence),
          accounts=evidence['accounts'],reviews=len(evidence['reviews']),positions=len(evidence['positions']),
          tests=evidence['tests'],control=evidence['controls'],bridge=evidence['bridges'],
          same_choice_all_costs=True,passed=all(evidence['tests'][case]['passed'] for case in ('standard','stress')))
    final=once('Independent.json',summary)
    print('independent',final,'detailed',before,'choices',evidence['choices'])
    print('caps',summary['timing']['caps'])
    for row in evidence['accounts']:
        if row['policy']=='Monthly':
            print(row['sizing'],row['cost'],row['sales'],row['net'],row['without_best'],row['without_asset'])

def match(pin,answer,computed,calendar):
    verify_lock(pin)
    doc=json.loads(read(HERE/'Independent.json',answer))
    need(doc['freeze']==pin)
    evidence=json.loads(read(HERE/'Detailed.json',doc['detailed']))
    evidence['calendars']={int(i):v for i,v in evidence['calendars'].items()}
    proof=compare(evidence,LEAD,computed,calendar)
    proof.update(freeze=pin,independent=answer,manifest=doc['manifest'])
    print('equal',proof['equal'],'match',once('Match.json',proof))

if __name__=='__main__':
    runtime()
    op,*args=sys.argv[1:]
    need(all(len(s)==64 and set(s)<=set('0123456789abcdef') for s in args),'expected SHA256 values')
    if op=='freeze' and not args:
        calibration()
    elif op=='released' and len(args)==2:
        try:
            timed_extension(*args)
        except Exception as err:
            once('SourceFailure.json',dict(outcome='inconclusive',pins=args,reason=str(err)))
            raise
    elif op=='match' and len(args)==4:
        try:
            match(*args)
        except Exception as err:
            once('ComparisonFailure.json',dict(outcome='unverified',pins=args,reason=str(err)))
            raise
    else:
        raise SystemExit('freeze | released FREEZE MANIFEST | match FREEZE INDEPENDENT COMPUTED CALENDARS')
