"""Replay the routing team's inert live_cycle simulator with frozen and amended source."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
BASE = FIXED/'operator/trial01'
SIM = FIXED/'routing/integration.py'
BOUNDS = runpy.run_path(str(HERE/'data/reference_deadline.py'))
MARKER, CAP = 'fixed_reference', 'reference_fresh_until'


def require(ok, note):
    if not ok:
        raise AssertionError(note)


def simulator(changed):
    """Each call gets a private fixture namespace. All clocks and suppliers are synthetic."""
    kit = runpy.run_path(str(SIM))
    trial = kit['trial']
    g = trial.__globals__
    folder = HERE if changed else BASE
    g.update(TRIAL=BASE,SCREEN=(BASE/'data/market_checks.py').read_text(encoding='utf-8-sig'),
             TIMING=BASE/'data/entry_quotes.py',BASE={'staged':lambda:(folder/'core/pipeline.py').read_bytes()},
             RATE=runpy.run_path(str(BASE/'data/reference_rate.py')),
             SELECT=runpy.run_path(str(BASE/'data/select_preview.py')),
             RECHECK=runpy.run_path(str(BASE/'data/recheck.py')))
    collector = {}
    actual_env = kit['env_for']

    def injection(f, proposed):
        env = actual_env(f, proposed)
        exec(kit['extract'](folder/'core/quote_monitor.py','_time summarize_quotes validated_monitor'),env)
        exec(kit['extract'](BASE/'core/health.py','_integer _fresh _quote_state'),env)
        validate = env['validated_monitor']

        def record(status):
            collector['status'] = deepcopy(status)
            return validate(status)

        def capture(*args, **kw):
            if collector['fault'] == 'capture':
                raise ValueError('synthetic diagnostic failure')
            return BOUNDS['capture_deadline'](*args,**kw)

        def deadline(*args, **kw):
            tag = 'publication' if 'previous' in kw else 'review'
            collector['calls'].append((tag,kw['now'],kw['tick_ns'],kw.get('previous')))
            if collector['fault'] == tag:
                raise ValueError('synthetic diagnostic failure')
            return BOUNDS['deadline_at'](*args,**kw)

        env.update(capture_deadline=capture,deadline_at=deadline,validated_monitor=record)
        collector['env'] = env
        return env

    g['env_for'] = injection

    def run(name, fault=None):
        collector.clear()
        collector.update(fault=fault,calls=[])
        try:
            result = trial(name)
        except AssertionError as exc:
            # The shared fixture requires a valid monitor. A diagnostic fault must still
            # publish the underlying status, whose monitor is deliberately unverified.
            require(fault and str(exc)=='monitor missing', 'unexpected fixture failure ' + str(exc))
            result = None
        env = collector['env']
        s = collector['status']
        health = env['_quote_state'](s,s['at'],True,True,True,False)
        return result,s,health,collector['calls']
    return run


def serial(obj):
    return json.dumps(obj,ensure_ascii=True,allow_nan=False,separators=(',',':'))


def verify():
    old, new = simulator(False), simulator(True)
    unchanged = ('active','active_approved','pending','unknown','no_disarm','stop',
                 'unsafe','recency','defer','screen_fault','no_rate','wrong_cycle','short',
                 'entry_400','entry_fault','unsupported','wrong_pool','lost_disarm','reconnected',
                 'replaced_cycle','expires_on_sell','exit_400','revoked','late_review','changed_return')
    for name in unchanged:
        before,after = old(name),new(name)
        require(serial(before[:3])==serial(after[:3]),'nonselected or rejected change ' + name)
        require(not after[3], 'unexpected deadline calls ' + name)
    selected = {}
    for name in ('normal','force_yes','publish_lag','pair_lag','reordered','swapped'):
        initial,raw,prior_state,_ = old(name)
        result,actual,state,calls = new(name)
        count = result['monitor']['complete']
        require(count>0 and len(calls)==2*count, 'two readings per selected completion')
        for first,second in zip(calls[:count],calls[count:],strict=True):
            require(first[0]=='review' and second[0]=='publication' and
                    second[3]==(first[1],first[2],10030.), 'previous bound not preserved')
        require(result['monitor']['fresh_until']==10030.,'mint ceiling ' + name)
        require(result['monitor']['complete']==initial['monitor']['complete'], 'review retained')
        require(state==('expired' if name in ('publish_lag','pair_lag') else 'recent'),'health '+name)
        if name=='publish_lag':
            require(prior_state=='recent' and initial['monitor']['fresh_until']==10060.
                    and actual['at']==10033.2, 'frozen 31-second counterexample')
        normalized = deepcopy(actual)
        for row in normalized['scans']:
            if row['quote_coverage']:
                require(row.pop(MARKER) is True and row.pop(CAP)==10030.,'missing fixed marker')
            else:
                require(MARKER not in row and CAP not in row,'failed row metadata')
        normalized['quote_monitor']['fresh_until'] = raw['quote_monitor']['fresh_until']
        require(serial(normalized)==serial(raw),'changes outside private cap and deadline '+name)
        require({k:v for k,v in initial.items() if k!='monitor'} ==
                {k:v for k,v in result.items() if k!='monitor'},'history or action changed')
        selected[name] = dict(published=actual['at'], leg_times=result['clocks'],
                              before=prior_state,after=state,original=initial['monitor']['fresh_until'],
                              proposed=result['monitor']['fresh_until'],completed=count)

    for phase in ('capture','review','publication'):
        _,status,state,_ = new('normal',phase)
        row, = status['scans']
        require(status['phase']=='watching' and status['quote_monitor']=={} and state=='invalid'
                and row['quote_coverage'] and row[MARKER] is True and row[CAP] is None,
                'failed diagnostic interrupted or silently extended '+phase)
    return dict(unchanged=len(unchanged),selected=selected, diagnostic_exceptions=3,
                fixture_sha256=sha256(SIM.read_bytes()).hexdigest())
