"""An offline read model. Record observations, never grant execution authority."""
from pathlib import Path
import json,hashlib,csv,io,collections,sys,math,re,datetime
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
U=1_000_000
def ok(q,text='invalid evidence'):
    if not q:raise ValueError(text)
def sha(b):return hashlib.sha256(b).hexdigest()
def encode(obj):return (json.dumps(obj,sort_keys=True,allow_nan=False,ensure_ascii=True,separators=(',',':'))+'\n').encode()
def read(p,h=None):
    ok(p==p.resolve()and p.is_relative_to(LAB)and not p.is_symlink()and p.is_file()and 0<p.stat().st_size<24_000_000)
    b=p.read_bytes()
    if h is not None:ok(sha(b)==h,'source changed '+p.name)
    return b
def pin():
    return json.loads(read(HERE/'Initial.json'))
def once(f,b):
    ok(f.resolve()==f and f.parent==HERE)
    if not f.exists():
        with f.open('xb')as h:h.write(b)
    ok(read(f)==b,'Different frozen content '+f.name)
    return sha(b)
def original():
    sources=pin()
    return {f:json.loads(data)if f.endswith('.json')else data for f,v in sources.items()for data in [read(LAB/f,v)]}
def keymap(rows,columns):
    out={}
    for x in rows:
        tag=tuple(x[n]for n in columns)
        ok(tag not in out,'repeated account')
        out[tag]=x
    return out
def mark(net,count):
    if net is None:return 'unpriced'
    if not count:
        ok(net==0,'cash earned income')
        return 'idle'
    return ('gain' if net>0 else 'loss' if net<0 else 'flat')
def eligibility(sales,net,stress,benchmark,trials,without_best):
    # Shared necessary conditions only. Each protocol has separate stricter tests.
    questions={
        'complete':net is not None,
        'sales100':True if sales>=100 else False if net is not None else None,
        'net_positive':net>0 if net is not None else None,
        'stress_positive':stress>0 if stress is not None else None,
        'benchmark':net>benchmark if net is not None and benchmark is not None else None,
        'best_removed':without_best>0 if without_best is not None else None,
        'published':trials}
    return questions
def packet(site,policy,caption,arm,period,std,stress,n,salvage,ref,draw,fees,tests,limited,kind,without,**extra):
    ok(isinstance(tests,dict)and tests and all(type(b)is bool for b in tests.values()))
    ok(all(x is None or type(x)is int for x in [std,stress,n,salvage,ref,draw,fees,without]))
    ok(n>=0 and draw>=0 and fees>=0 and (std is None or std==salvage))
    ok(bool(period))
    checked=all(tests.values())
    state=mark(std,n)
    if std is None:ok(without is None)
    return dict(site=site,decision=policy,caption=caption,id=arm,period=period,primary=std,stress=stress,sales=n,closed=salvage,
          reference=ref,draw=draw,cost=fees,omit=without,mark=state,protocol=tests,passed_protocol=checked,
          quick=eligibility(n,std,stress,ref,checked,without),limitation=limited,observation=kind,**extra)
def v1(data):
    cases=data['run01/outcomes.json']
    first=data['teams/raceaudit/receipt.json']
    rows=keymap(cases,('group','id','phase','scenario'))
    ok(len(rows)==216 and len(first['filters_by_arm_and_group'])==24)
    audits=keymap(first['filters_by_arm_and_group'],('group','id'))
    output=[]
    for g in ('majors','solana'):
        for i in range(1,13):
            prior=rows[g,i,'validation','standard'];std=rows[g,i,'later','standard']
            stress=rows[g,i,'later','stress']
            reduced=std['without_best']if std['net']is not None else None
            proof=audits[g,i]
            ok([proof['later_n'],proof['later_net'],proof['later_stress']]==[std['n'],std['net'],stress['net']])
            ok([proof['validation_n'],proof['validation_net']]==[prior['n'],prior['net']])
            ok(all(proof['criteria'].values())==proof['passes'])
            ok(all(v['net']is not None for v in [prior,std,stress])or not proof['passes'])
            output.append(packet(g,'rule',proof['label'],i,[std['start'],std['end']],std['net'],stress['net'],std['n'],
                std['closed_net'],std['hold_sol'],std['draw'],std['cost_total'],proof['criteria'],'same_name',1,reduced,
                lower=rows[g,i,'later','lower']['net'],previous_net=prior['net'],previous_n=prior['n'],
                gap=std['unresolved']))
    ok(len(output)==24 and not any(r['passed_protocol']for r in output))
    return output
POLICIES={'cash':'Stay in cash','fixed':'Four-day hold','leader':'Recent leader','positive':'Positive leader','resilient':'Resilient leader',
          'proof':'Require 100 sales','retire':'Pause after a loss','exclude':'Hold without ZEC'}
def v2(data):
    experiment=data['round2b/r01/results.json']
    report=data['teams/selection_review/reconciliation.json']
    ok(report['calendar_dates']==35)
    result=[]
    for g,s in experiment['outcome'].items():
        ok(g in ('majors','solana'))
        rows=keymap(s['portfolios'],('policy','scenario','division'))
        ok(len(rows)==(120 if g=='majors'else 105))
        for variant,name in POLICIES.items():
            if variant=='exclude'and g=='solana':continue
            v=rows[variant,'standard','no_split']
            d=rows[variant,'stress','no_split']
            ok(v['closes']==len(v['trades'])and sum(z[7]for z in v['trades'])==v['closed_net'])
            record=s['tests'][variant]
            ok(record['research_only']==all(record['tests'].values()))
            result.append(packet(g,variant,name,variant,[s['months'][0]['asof'],s['months'][-1]['end']],v['net'],d['net'],v['closes'],
                 v['closed_net'],s['sol']['standard'],v['draw'],v['cost'],record['tests'],'reused',2,v['without_trade'],
                 lower=rows[variant,'lower','no_split']['net'],gap=v['first_gap'],idle=v['skip'],previous_net=None,previous_n=None))
    ok(len(result)==15 and not experiment['research_shortlist'])
    return result
def v3(freeze):
    # Never pick the newest directory by name. An operator supplies the exact read receipt.
    target=LAB/'fresh2'
    receipt=json.loads(read(target/'trial01/Receipt.json',freeze['receipt']))
    prep=json.loads(read(target/'Prepared.json',freeze['source']))
    lock=json.loads(read(target/'Protocol.json',freeze['pin']))
    ok(receipt['source']==freeze['source'] and prep['pin']==receipt['pin']==freeze['pin'])
    audit=json.loads(read(target/'trial01/Judgment.json',receipt['results']))
    ok(audit['tested']==840 and audit['coverage']==prep['coverage_pass'])
    workers=keymap(receipt['workers'],['arm'])
    items=keymap(audit['gate'],['arm'])
    out=[]
    for i in range(1,16):
        z=items[(i,)]
        file=target/'trial01'/f'rule-{i:02d}.json'
        book=json.loads(read(file,workers[(i,)]['hash']))
        trials=keymap(book['all'],('cost','delay'))
        ok(len(trials)==8 and len(book['monthly'])==46)
        v=trials['standard',1]
        ok(book['name']==lock['design']['arms'][i-1])
        ok(v['n']==len(v['sales'])==z['n']and v['net']==z['net']and v['closed']==sum(t[6]for t in v['sales']))
        ok(z['higher']==trials['stress',1]['net']and z['research_only']==all(z['tests'].values()))
        out.append(packet('earlier','rule',book['name'],i,[v['start'],v['end']],v['net'],z['higher'],v['n'],v['closed'],v['btc'],
            v['draw'],v['fees'],z['tests'],'new_history',3,v['without_sale'],lower=z['lower'],gap=z['gap'],without_asset=z['without_symbol'],
            previous_net=None,previous_n=None,endpoint_ref=v['btc_endpoints'],year=z['years'],later_entry=z['later_entry'],
            monthly_completed=z['complete_months'],zero=z['no_cost']))
    return out,dict(usable=prep['full'],total=prep['dates'],months=prep['eligible'],ok=prep['coverage_pass'],active=prep['rows'],
            peak=audit['overlap'],windows=audit['tested'])
def report(data,latest=None):
    a=v1(data);b=v2(data);d=data['teams/duration/results.json']['rules']
    c,chart=v3(latest)if latest else ([],None)
    allrows=a+b+c
    keymap(allrows,('observation','site','id'))
    ok(len(allrows)==(54 if latest else 39))
    checks=data['economics/Cases.json']
    ok(len(checks['floors'])==14 and all(f['within_total_cap']is False for f in checks['floors']))
    curve=next(t for t in checks['histories']if t['group']=='majors'and t['mode']=='fixed'and t['delay']==1)['cases']
    ok(curve[0]['net']==next(t['primary']for t in b if t['site']=='majors'and t['id']=='fixed'))
    ok(len(curve)==24 and [q['adverse']for q in curve[:21]]==list(range(21)))
    longhold={k:{tag:[x['net'],x['closed_positions']]for tag,x in group.items()if tag in ('standard','stress','lower')}for k,group in d.items()}
    return dict(series=allrows,earlier=chart,stress=[q['net']for q in curve[:21]],extended=longhold,
                counts={str(k):dict(collections.Counter(r['mark']for r in rows))for k,rows in enumerate([a,b,c],1)},
                original=pin(),supplement=latest,scope='simulation only',eligible_for_execution=False)
