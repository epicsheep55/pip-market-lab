"""Independent PIP-256 research reconstruction using PIP-241's independent units ledger."""
import csv
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_HALF_EVEN, getcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
OLD = HERE.parent / 'allocation_verifier'
TEAM = ('index_trend', 'ai_growth', 'sectors_us', 'world_rotation', 'multi_stability', 'defensive_companies')
PICK = ('leader', 'two', 'exclude')
BASE = (*TEAM, 'blend', 'spy', 'qqq', 'fixed_ai', 'cash')
PANEL = PICK + BASE
FEES = ('lower', 'standard', 'stress')
MODES = ('retain', 'pay')
CAPITAL, GOAL, CENT, ZERO = D(40000), D(4000), D('.01'), D(0)
getcontext().prec = 40
ACCOUNT = 'strategy cost mode start end months cash paid net turnover fees buys sales closures drawdown loss_months goal_months full_payouts'.split()
MONTH = 'strategy cost mode month opening closing paid net turnover fees buys sales closures drawdown daily_min daily_max'.split()
PIN = {'adaptive_panel/Plan.md': '0bc626cb66a658554a48a70c73bba854d73afe8d2fc7d64b0fb4d9087d43f9b3',
       'multi_asset/Adjusted.csv': '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58',
       'teams/allocation_verifier/Seal.json': '6c96eff9fdcb0d8622a379a767457972b38495ba374a191af23cd6860cc5abaa',
       'teams/allocation_verifier/scored/Starts.csv': 'd3824e532aba53e5d3ecb74c904f4137ad7065d54c2e118beb3db0cb6168c44a',
       'teams/allocation_verifier/scored/Targets.csv': '51c962a9524f5790bb8ca144627f52e934b6090e0da736cb27ed8baadfdbd55a'}

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def fingerprint(p):
    check(p.resolve() == p and p.is_file(), 'file scope')
    return sha256(p.read_bytes()).hexdigest()

def sources():
    check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'use Python 3.12 -B')
    for name, expected in PIN.items():
        check(fingerprint(LAB / name) == expected, name)
    oldpin = json.loads((OLD / 'Seal.json').read_text())['source_hashes']
    for name, expected in oldpin.items():
        check(fingerprint(LAB / name) == expected, name)
    return {**PIN, **oldpin, **{f'teams/{HERE.name}/{n}': fingerprint(HERE/n)
                              for n in ('Method.md','reconstruct.py','Synthetic.json')}}

def save(name, data):
    p = HERE / name
    check(p.resolve() == p and p.parent == HERE, 'invalid output')
    if not p.exists():
        with p.open('xb') as src:
            src.write(data)
    check(data == p.read_bytes(), 'changed output '+name)
    return fingerprint(p)

def record(name, value):
    return save(name, (json.dumps(value, sort_keys=True, indent=2, allow_nan=False)+'\n').encode('ascii'))

def utc():
    return datetime.now(timezone.utc).isoformat()

def ym(key, move):
    y, m = map(int, key.split('-'))
    year, n = divmod(y*12+m-1+move,12)
    return f'{year:04}-{n+1:02}'

def score(r, team, month):
    check((r['strategy'],r['cost'],r['mode']) == (team, 'standard', 'retain'), 'wrong score')
    check((r['start'], r['end'], r['months']) == (ym(month,-12), ym(month,-1), '12'), 'stale or forward score')
    n, c, p = (D(r[k]) for k in ('net', 'cash', 'paid'))
    check(all(x.is_finite() for x in (n,c,p)), 'nonfinite score')
    check(c>=0 and p==0 and abs(c-CAPITAL-n)<=D('0.000000000001'), 'score cash mismatch')
    check(n.as_tuple().exponent >= -12, 'score precision exceeds archive')
    return n.quantize(CENT, rounding=ROUND_HALF_EVEN)

def index(starts):
    out = {}
    for r in starts:
        key = tuple(r[k] for k in ('strategy','cost','mode','start'))
        check(key not in out, 'duplicate score')
        out[key] = r
    return out

def choose(month, starts, raw, symbols):
    check(set(raw)==set(TEAM), 'missing team')
    for alloc in raw.values():
        check(set(alloc)<=set(symbols), 'symbol')
        check(all(type(v) is int and 0<=v<=10000 for v in alloc.values()) and sum(alloc.values())<=10000,
              'invalid weight')
    dollar = {}
    for team in TEAM:
        key = (team,'standard','retain',ym(month,-12))
        check(key in starts, 'year missing')
        dollar[team] = score(starts[key],team,month)
    eligible = sorted([t for t in TEAM if dollar[t]>0], key=lambda t:(-dollar[t],TEAM.index(t)))
    picks = {'leader':eligible[:1], 'two':eligible[:2],
             'exclude':[t for t in eligible if t!='ai_growth'][:1]}
    weights = {}
    for method, parties in picks.items():
        denominator = 20000 if method=='two' else 10000
        sums = {s:sum(raw[t].get(s,0) for t in parties) for s in sorted(symbols)}
        check(sum(sums.values())<=denominator, 'overfunding')
        weights[method] = {s:D(v)/denominator for s,v in sums.items() if v}
    return dollar, picks, weights

def synthetic():
    tests = {}
    def ok(name, success):
        check(success,name)
        tests[name]=True
    def reject(name, fn, why):
        try:
            fn()
        except ValueError as exc:
            ok(name, str(exc)==why)
        else:
            raise ValueError(name)
    def row(team,amount,asof='2017-01'):
        return dict(strategy=team, start=ym(asof,-12), end=ym(asof,-1), months='12',cost='standard',
                    mode='retain',paid='0',cash=str(CAPITAL+D(amount)), net=str(amount))
    raw = {t:{'SPY':10000} for t in TEAM}
    raw['ai_growth']={'SPY':8000,'NVDA':1000,'GOOGL':1000}
    symbols=('SPY','GOOGL','NVDA')
    def test(rows, targets=raw):
        return choose('2017-01',index(rows),targets,symbols)
    rows=[row(t, v) for t,v in zip(TEAM,('1.005','1.004','-1.015','0','0','-1000'))]
    d, c, w = test(rows)
    ok('round_even_and_declared_tie_order', d[TEAM[0]]==d[TEAM[1]]==D('1.00') and d[TEAM[2]]==D('-1.02')
       and c['leader']==[TEAM[0]] and c['two']==list(TEAM[:2]))
    ok('merged_same_symbol', w['two']=={'SPY':D('.9'),'NVDA':D('.05'),'GOOGL':D('.05')})
    ok('positive_winner_holds_cash',test(rows,{**raw,TEAM[0]:{}})[2]['leader']=={})
    weak=[row(t,'-2') for t in TEAM]
    weak[0] = row(TEAM[0],'0.005')
    ok('no_positive_after_rounding',all(not a for a in test(weak)[2].values()))
    weak[1] = row(TEAM[1],'1.015')
    d, c, w = test(weak)
    ok('half_unavailable_and_one_excluded',sum(w['two'].values())==D('.5') and not c['exclude']
       and d[TEAM[1]]==D('1.02'))
    future=rows+[row(TEAM[-1],'1000000','2017-02')]
    ok('future_only_change',test(rows)==test(future))
    reject('absent_score',lambda:test(rows[:-1]),'year missing')
    reject('duplicate_score',lambda:test(rows+rows[:1]),'duplicate score')
    reject('stale_score',lambda:test([{**rows[0],'end':'2016-11'},*rows[1:]]),'stale or forward score')
    reject('current_month_score',lambda:test([{**rows[0],'end':'2017-01'},*rows[1:]]),'stale or forward score')
    reject('negative_weight',lambda:test(rows,{**raw,TEAM[0]:{'SPY':-1}}),'invalid weight')
    reject('nonfinite',lambda:test([{**rows[0],'net':'NaN'},*rows[1:]]),'nonfinite score')
    reject('negative_exit_cash',lambda:test([{**rows[0],'cash':'-1','net':'-40001'},*rows[1:]]),'score cash mismatch')
    check(fingerprint(OLD/'model.py')=='2952ea097cf9087cab9663b6e2ecfa796b7c9b2ce2ed6a5906ebf38512206b78','ledger changed')
    model=runpy.run_path(str(OLD/'model.py'))
    flat=[{'SPY':D(100)} for _ in range(5)]
    parts=[('2017-01',flat,{'two':{'SPY':D('.5')}})]
    ledger, months, _ = model['replay'](parts,'two','standard','retain')
    ok('single_round_trip_with_cash', ledger['turnover']==40000 and ledger['fees']==22 and
       ledger['cash']==39978 and ledger['closures']==1 and months[0]['daily_min']==39978)
    stress=model['replay'](parts,'two','stress','retain')[0]
    ok('stress_costs_change_net',stress['fees']==82 and stress['net']==-82)
    same=[('2017-01',flat,{'leader':{'SPY':D(1)}}),('2017-02',flat,{'leader':{'SPY':D(1)}})]
    ledger, months, _ = model['replay'](same,'leader','standard','retain')
    ok('overlap_kept',ledger['buys']==ledger['sales']==ledger['closures']==1 and months[0]['sales']==0)
    moved=[{'SPY':D(90 if j<3 else 100)} for j in range(5)]
    liquid=[same[0],('2017-02',moved,{'leader':{'SPY':D(1)}})]
    ledger, months, _=model['replay'](liquid,'leader','standard','pay')
    ok('payout_waits_until_fourth_session',months[1]['net']<0 and ledger['paid']==0)
    return tests

def read_table(name):
    with (OLD/'scored'/name).open(newline='',encoding='ascii') as f:
        reader=csv.DictReader(f)
        if name=='Starts.csv':
            check(reader.fieldnames==ACCOUNT,'prior account headings')
        return list(reader)

def display(k,v):
    if isinstance(v,D):
        return format(v,'.18f' if k in ('weight','drawdown') else '.12f')
    return str(v)

def export(name,rows,columns=None):
    buf=StringIO()
    cols=columns or list(rows[0])
    writer=csv.DictWriter(buf,fieldnames=cols,lineterminator='\n')
    writer.writeheader()
    for r in rows:
        check(set(r)==set(cols),'header mismatch '+name)
        writer.writerow({k:display(k,v) for k,v in r.items()})
    return {'sha256':save(name+'.csv',buf.getvalue().encode('ascii')), 'rows':len(rows)}

def control(base,record,prior):
    saved=prior[base['strategy'],base['cost'],base['mode'],record['start']]
    for k,v in record.items():
        check(display(k,v)==saved[k],f'{base} {record["start"]} mismatch {k} {v} vs {saved[k]}')

def prepare(m,prior):
    market=m['archive']()
    data=m['decisions'](market)
    old_targets=read_table('Targets.csv')
    check(len(old_targets)==10677,'target file shape')
    positive={}
    for r in old_targets:
        if r['strategy'] in TEAM:
            cell=(r['month'],r['strategy'],r['symbol'])
            weight=D(r['weight'])*10000
            check(cell not in positive and weight==int(weight) and 0<weight<=10000,'source target')
            positive[cell]=int(weight)
    recovered={(month,t,s):int(w*10000) for month,_,alloc in data for t in TEAM for s,w in alloc[t].items()}
    check(recovered==positive,'sparse target reconstruction')
    check(len(data)==126 and len(prior)==9660,'source shape')
    choices, weights, panel, inferences = [], [], [], []
    for offset,(month,px,fixed) in enumerate(data[12:]):
        check(month==ym('2017-01',offset),'sequence')
        raw={t:{s:positive[(month,t,s)] for s in fixed[t]} for t in TEAM}
        values, picked, adaptive = choose(month,prior,raw,m['ASSETS'])
        earlier={key:r for key,r in prior.items() if r['end']<month}
        check((values,picked,adaptive)==choose(month,earlier,raw,m['ASSETS']),'future record used')
        altered={**prior}
        future=(TEAM[4],'standard','retain',ym(month,-11))
        altered[future]={**prior[future],'net':'500000','cash':'540000'}
        check((values,picked,adaptive)==choose(month,altered,raw,m['ASSETS']),'future change used')
        choices.append(dict(month=month,start=ym(month,-12),end=ym(month,-1),
                            known_at=market[ym(month,-1)][-1][0],first_session=market[month][0][0],
                            **{t:format(v,'.2f') for t,v in values.items()},
                            **{s:'|'.join(picked[s]) for s in PICK}))
        for s in PICK:
            weights.extend(dict(strategy=s,month=month,symbol=k,weight=v)
                           for k,v in {**adaptive[s],'CASH':D(1)-sum(adaptive[s].values(),ZERO)}.items())
        panel.append((month,px,{**adaptive,**{s:fixed[s] for s in BASE}}))
        for team in TEAM:
            pre=data[offset:offset+12]
            check(pre[-1][0]==ym(month,-1),'annual window')
            stats=m['replay'](pre,team,'standard','retain')[0]
            control(dict(strategy=team,cost='standard',mode='retain'),stats,prior)
            check(stats['net'].quantize(CENT,rounding=ROUND_HALF_EVEN)==values[team],'cent boundary')
            inferences.append((month,team))
    check(len(inferences)==684,'ranking count')
    return panel, choices, weights, len(positive)

def aggregate(part):
    p=part[0]['opening']
    q=part[-1]['closing']
    paid=sum(m['paid'] for m in part)
    return dict(start=part[0]['month'],end=part[-1]['month'],months=len(part),opening=p,closing=q,
                paid=paid,net=q+paid-p,fees=sum(m['fees'] for m in part),
                closures=sum(m['closures'] for m in part),
                losses=sum(m['net']<0 for m in part),gains_at_goal=sum(m['net']>=GOAL for m in part),
                full_payouts=sum(m['paid']==GOAL for m in part))

def run(pin):
    check(fingerprint(HERE/'Lock.json')==pin,'lock hash')
    frozen=json.loads((HERE/'Lock.json').read_bytes())
    check(frozen['sources']==sources(),'pinned source')
    check(synthetic()==json.loads((HERE/'Synthetic.json').read_bytes()),'synthetic drift')
    m=runpy.run_path(str(OLD/'model.py'))
    prior=index(read_table('Starts.csv'))
    panel, choices, weights, positives=prepare(m,prior)
    accounts, months, late, years, moving, cuts, late_months, attribution=[],[],[],[],[],[],[],[]
    controls=0
    for s in PANEL:
        for cost in FEES:
            for mode in MODES:
                key=dict(strategy=s,cost=cost,mode=mode)
                result, rows, credits=m['replay'](panel,s,cost,mode)
                accounts.append({**key,**result})
                months.extend({**key,**r} for r in rows)
                attribution.extend({**key,'symbol':a,'net':v} for a,v in sorted(credits.items()))
                for a,b in ((0,12),(0,16),(12,114),(0,48),(48,114),(0,114)):
                    cuts.append({**key,**aggregate(rows[a:b])})
                late_result, recent, _=m['replay'](panel[48:],s,cost,mode)
                check(late_result['start']=='2021-01' and late_result['months']==66, 'late dates')
                late.append({**key,**late_result})
                late_months.extend({**key,**r} for r in recent)
                for j in range(103):
                    year=m['replay'](panel[j:j+12],s,cost,mode)[0]
                    if s in BASE:
                        control(key,year,prior)
                        controls+=1
                    if j==0:
                        check(abs(year['net']-aggregate(rows[:12])['net'])<D('1e-18'),'first exit fee counted twice')
                    years.append({**key,**year})
                    moving.append({**key,**aggregate(rows[j:j+12])})
    check(controls==6798,'control count')
    check(frozen['sources']==sources(),'inputs changed during run')
    tables={'Accounts':(accounts,ACCOUNT),'Months':(months,MONTH),'Late':(late,ACCOUNT),
            'Starts':(years,ACCOUNT),'Choices':(choices,None),'Weights':(weights,None),
            'LateMonths':(late_months,MONTH),'Rolling':(moving,None),'Cuts':(cuts,None),'Attribution':(attribution,None)}
    outputs={name+'.csv':export(name,rows,cols) for name,(rows,cols) in tables.items()}
    doc=dict(lock_sha256=pin,generated_utc=utc(),files=outputs,static_annual_controls=controls,
             independently_replayed_scores=684,prior_six_team_target_cells=positives,
             future_perturbation_tests=114,prior_only_reranks=114,synthetic_tests=len(synthetic()))
    if (HERE/'Evidence.json').exists():
        doc['generated_utc']=json.loads((HERE/'Evidence.json').read_bytes())['generated_utc']
    print('outputs frozen',record('Evidence.json',doc),flush=True)

if __name__=='__main__':
    check(len(sys.argv)>=2,'call with freeze or run LOCK_SHA256')
    if sys.argv[1]=='freeze':
        check(not (HERE/'Lock.json').exists(),'already locked')
        record('Synthetic.json',synthetic())
        files=sources()
        print('locked',record('Lock.json',dict(frozen_utc=utc(),sources=files,python=sys.version.split()[0])))
    else:
        check(sys.argv[1]=='run' and len(sys.argv)==3,'run LOCK_SHA256')
        run(sys.argv[2])
