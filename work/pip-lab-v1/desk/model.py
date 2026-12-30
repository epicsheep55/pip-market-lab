"""Build a small standalone dashboard only from checked local paper ledgers."""
from pathlib import Path
import hashlib,json,io,csv,sys,time,base64,gzip,os,tempfile,zipfile,math
HERE=Path(__file__).resolve().parent
HOME=HERE.parent
sys.path.insert(0,str(HOME/'engine'))
from tape import ok,get,sha,canon,ts,iso,Tape
from sim import CASES,PERIODS,START,LIMIT,cost,HOLD,LABELS
import race
LIVE=HOME.parents[1]/'outputs'/'Pip-Lab'
WEB=HOME.parent/'pip-marks/dashboard/web'
RUN=HOME/'run01'
PIN='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
BINDS={
'run01/receipt.json':'d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
'teams/raceaudit/receipt.json':'cd148fa3de6ef28ee952df4f81f9d82f2b60ea34434be6c7bda0ccefab6dd830',
'teams/raceaudit/sources.json':'c12b481175bc90d020247ca2f581fc243cdbbc18a49deb9a5aa94a1bac988375',
'teams/core/primary.json':'24d0e6514b4387ff0e462ffbaa6bb6e288fd31f06fd64f23216f54e35e9e74f1',
'teams/core/fragility.json':'fd031a13fd0b98667216ecd111214aa02cd154da1433e3a2bd83d4b032bf677a',
'teams/curve/proof.json':'7db0e147e60307020cf3b5b4d5d00e4de03704ab04847621f34dbda716fa0794',
'teams/onchain/report.json':'3b48638a1f9ae680d8c770be92d20f00efa9273fcd6bb2c943bdf47a9ffc5925',
'teams/research/Capital-checks.json':'2ceff1b017a0d25937d97de09cfebcbbcd6764c08b8523f150d7d7ac2ad4033e'}
def read(name):
    data=get(HOME/name)
    if name in BINDS:ok(sha(data)==BINDS[name],'changed '+name)
    return json.loads(data)
def hold(name,book):
    x=Tape(name,book['sources'][name]['json'])
    j=next(i for i,c in enumerate(x.syms)if c.startswith('SOLUS'))
    out={}
    try:
        for phase,l,r in zip(('explore','validation','later'),PERIODS[name],PERIODS[name][1:]):
            a=ts(l)+3600;b=ts(r)-3600
            value=lambda t:x.col(j,(t-x.start)//3600,0)
            initial=value(a)
            dates=list(range(a,b,86400))+[b]
            ok(initial>0 and all(value(d)>0 for d in dates))
            for scenario,bp,fee in CASES:
                out['/'.join((name,phase,scenario))]=[[t,cost(LIMIT,value(t)/initial,bp,fee)] for t in dates]
    finally:x.close()
    return out
def stats():
    spec=race.proof(PIN)
    checks={n:read(n)for n in BINDS}
    report=checks['teams/raceaudit/receipt.json']
    rr=checks['run01/receipt.json']
    ok(rr['plan']==PIN and rr['parallel']==12 and report['completed_cases']==190 and not report['passes'])
    ok(rr['digest']==report['identical_outcomes_sha256']==sha(get(RUN/'outcomes.json')))
    ok(canon(race.summary(RUN,PIN))==get(RUN/'outcomes.json'))
    baselines={k:q for g in PERIODS for k,q in hold(g,spec).items()}
    views={k:[]for k in baselines}
    for r in rr['records']:
        i=r['worker']
        buf=get(RUN/f'arm-{i:02}.json')
        ok(sha(buf)==r['sha'])
        arm=json.loads(buf)
        for group,test in arm['books'].items():
            ok(test['label']==LABELS[i-1] and test['duration']==HOLD[i-1])
            for p in test['outcomes']:
                k='/'.join((group,p['phase'],p['scenario']))
                ok(p['hold_sol']==baselines[k][-1][1]and p['n']==len(p['trades']))
                ok(sum(a[7]for a in p['trades'])==p['closed_net'])
                p['title']=test['label'];p['hours']=test['duration']
                p['from']=ts(p['start']);p['until']=ts(p['end'])
                p['trades']=[t[:6]+t[7:]for t in p['trades']]
                views[k].append(p)
    ok(len(views)==18 and all([p['id'] for p in v]==list(range(1,13))for v in views.values()))
    info=checks['teams/core/fragility.json']['policies']
    policies=checks['teams/core/primary.json']
    core=[]
    for row in policies:
        k=row['policy']
        if row['start']==START and k in ('legacy_cap','early_cash','delay_cash','unsplit'):
            core.append({p:row[p]for p in ('policy','max_drawdown_pct','swept','final_mark','growth_sales','restarts')}|
                  dict(drop=info[k]['omit_best_replayed']if k in info else None))
    ok(len(core)==4)
    data=dict(views=views,hold=baselines,core=core,receipt=rr['digest'],proof=PIN,
         first=iso(rr['start']/1e9),closed=sum(p['n'] for k,v in views.items()if k.endswith('/standard')for p in v),
         raw=report['closed_ledger_rows_including_repetitions'],unknown=report['unresolved_cases'])
    ok((data['raw'],data['closed'],data['unknown'])==(18269,6096,26))
    return data
def table(rows):
    out=io.StringIO(newline='')
    csv.writer(out,lineterminator='\n').writerows(rows)
    return out.getvalue().encode('utf8')
def dollars(x):
    return ''if x is None else f'{x/1000000:.6f}'
def export(data):
    cols=['group','phase','scenario','id','title','hours','start','end']
    outcomes=[cols+['closed','wins','cost_usd','realized_usd','net_usd','ending_usd','without_best_usd','sol_hold_usd','peak_decline_usd','missing_exit']]
    fills=[cols+['decision_utc','pair','entry_hour_utc','exit_hour_utc','exit_type','principal_usd','net_change_usd','balance_usd']]
    for k,group in data['views'].items():
        for p in group:
            net=p['net']
            prefix=[p[c]for c in cols]
            outcomes.append(prefix+[p['n'],p['wins'],dollars(p['cost_total']),dollars(p['closed_net']),dollars(net),
                dollars(START+net if net is not None else None),dollars(p['without_best']if net is not None else None),dollars(p['hold_sol']),dollars(p['draw']),
                p['unresolved']['asset']if p['unresolved']else ''])
            for t,s,e,x,w,z,v,b in p['trades']:
                fills.append(prefix+[iso(t),s,iso(e),iso(x),w,dollars(z),dollars(v),dollars(b)])
    ok(len(fills)==18270 and len(outcomes)==217)
    return {'Cases.csv':table(outcomes),'Ledger.csv':table(fills)}
def build_page(data):
    s=get(HERE/'index.html').replace(b'@LONG@',get(HERE/'long.html'))
    font=base64.b64encode(get(WEB/'manrope.woff2'))
    css=get(HERE/'lab.css').replace(b'@FONT@',font)+get(HERE/'lenses.css')
    raw=canon(data).replace(b'<',b'\\u003c').replace(b'>',b'\\u003e').replace(b'&',b'\\u0026')
    for tag,b in [(b'@STYLE@',css),(b'@ROWS@',raw),(b'@SCRIPT@',get(HERE/'lab.js').replace(b'/* extra views */',get(HERE/'lenses.js')))]:
        ok(s.count(tag)==1);s=s.replace(tag,b)
    return s
def build():
    import evidence
    data=stats()
    extra=evidence.extend(data)
    return extra|export(data)|{'Lab.html':build_page(data),'manrope-LICENSE.txt':get(WEB/'manrope-LICENSE.txt')}
