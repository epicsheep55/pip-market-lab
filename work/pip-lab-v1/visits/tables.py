"""Concise by-period tables from the two signed-off aggregate calculations."""
from pathlib import Path
import json,hashlib
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
def check(f):
    if not f:raise ValueError('evidence mismatch')
def doc(path,h):
    p=LAB/path
    check(p.resolve()==p and p.is_file())
    data=p.read_bytes()
    check(hashlib.sha256(data).hexdigest()==h)
    return json.loads(data)
cross=doc('visits/Crosscheck.json','a519c88e59fd2d3db5f9dfc678b29ef0bd590ea40777f65616a4df412b51bb44')
totals=doc('visits/Totals.json',cross['totals'])
audit=cross['verified']
check(audit['N']==5 and audit['aggregate_files']==34)
def period(i):
    x=totals['sources'][i]
    def field(name):
        k=f'{name}-{i}.json';return doc(k,x[k])
    v=field('visits/window')['summary'];c=field('visits/causes')['subsets']
    g=field('gate/window')['counts'];z=field('direct_gate/Split')['groups']
    q=field('direct_gate/Reason')['counts']
    baseline=field('teams/direct_split/Check')
    check(z==baseline['groups'])
    check(v['all']['rows']==audit['by_window'][i]['reviews'])
    check(v['all']['rows']==sum(h['rows']for h in g['all']['by_cause'].values()))
    check(sum(s['approvals']for s in z.values())==v['all']['stored_approvals'])
    check(q['rows']==z['direct']['reviews'])
    return v,c,g,z,q,(field('return_path/block')['out'] if i else None)
periods=[period(i)for i in range(5)]
rows=['# What happened in each period','',
      '[Interpretation](README.md) · [Independent comparison](Crosscheck.json) · [Rebuild these tables](tables.py)','',
      'UTC between December 27 and 28, 2026. The first 20 minutes were exploratory. The next four blocks were each 90 minutes. A review is one recorded assessment of a token. It may revisit a previous pool. Counts of different pools apply only within their row.','']
windows=['23:10–23:30*','23:30–01:00','01:00–02:30','02:30–04:00','04:00–05:30']
def table(title,description,column,extract,first=0):
    rows.extend(['## '+title,'',description,'','| UTC | '+' | '.join(column)+' |','| --- |'+' ---: |'*len(column)])
    for i in range(first,5):
        line=extract(*periods[i])
        check(len(line)==len(column))
        rows.append('| '+windows[i]+' | '+' | '.join(str(v)if v is not None else '—'for v in line)+' |')
    rows.append('')
table('Scanner outcomes','The highest score with all eight required YES votes can be below ten. A dash means no review had the required combination. The largest gap includes the two window boundaries.',
      ['Reviews','Scans','Pools','Repeats','7+','10+','Best','Best with all 8','Both vetoes clear','Approved','Gap in seconds'],
      lambda v,c,g,z,q,f:[v['all']['rows'],v['all']['cycles'],v['all']['pools'],g['all']['totals']['repeat_reviews'],v['seven']['rows'],sum(v['all']['histogram'][10:]),v['all']['best'],v['all']['best_full'],v['all']['both_veto_yes'],v['all']['stored_approvals'],v['largest_absence_seconds']])
table('How often three readings were available','Intervals require two timed price gaps. The last column is an upper bound on extra complete votes if every eligible waiting message turned positive and everything else stayed identical.',
      ['Matched history','3 prices','2 intervals','3 holder checks','3 waits','3 timing waits','Flow and smart money','Extra at most'],
      lambda v,c,g,z,q,f:[v['all']['history_consistent'],v['all']['three_prices'],v['all']['paired_intervals'],v['all']['three_audits'],v['all']['waiting_all'],c['all']['counts']['all_three_timed_waits'],v['all']['smart_and_volume'],c['all']['counts']['additional_narrow']])
for key,desc in [('all','all reviews'),('seven','7+ scores'),('mandatory_except_holder','seven required roles other than holder')]:
    table('Recorded waits among '+desc,'A wait is a specific negative message. Other NO votes include negative readings and other missing evidence. The three role columns overlap.',
        ['Group size','Price','Pool','Holder','All three','Best with all 8','Both flows','Approvals'],
        lambda v,c,g,z,q,f:[v[key]['rows'],*[v[key]['waiting'][s] for s in ('X_SENTIMENT','TG_SCANNER','DEV_WATCHER')],v[key]['waiting_all'],v[key]['best_full'],v[key]['smart_and_volume'],v[key]['stored_approvals']])
categories=['skipped_safety','skipped_sale','skipped_chart','migration','impact','price_band','unsupported_route','immediate_loss','positive']
def gate(v,c,g,z,q,f):
    d=g['all']['by_cause'];check(set(d)<=set(categories))
    return [d.get(k,{}).get('rows',0)for k in categories]
table('Why the risk check stopped or passed','Each reason counts once. Sale means a recent independent sale could not be verified. Early checks can defer a quote. Positive means a YES from Risk Gate only.',
      ['Safety','Sale','Chart','Migration','Impact','Price','Route','Immediate cost','Positive'],gate)
table('When other required checks also failed','The three route voters are Liquidity, Sniper and Exit Manager. The exact wording can differ. The final column requires a Risk Gate NO and all seven other required YES votes.',
      ['Gate NO','Three route NOs','Matching reason on all 3','Rug NO with gate NO','Gate NO at 10+','Only gate missing'],
      lambda v,c,g,z,q,f:[*[g['all']['gate_no'].get(k,0)for k in ('rows','route_no_3','route_same_all_three','rug_no','ten_plus')],g['mandatory_except_gate']['gate_no']['rows']])
table('Where the candidates traded','Direct and wrapped refer to the recorded PumpSwap quote asset. A direct review with the wrong pool did not match the expected migration. Neither quote asset alone establishes the actual path of a trade.',
      ['Direct USDC','Wrong migration pool','Only size YES','Direct pools','Wrapped SOL','Wrapped approved','Other venues'],
      lambda v,c,g,z,q,f:[q['rows'],q['different'],q['only_size'],z['direct']['pools'],z['wrapped']['reviews'],z['wrapped']['approvals'],z['other_venue']['reviews']])
for cohort,label in [('focus','strong starts'),('others','other starts')]:
    table('Follow-ups after '+label,'Only the first review per pool in a new 20-minute interval could start. Overlap counts discarded starts. The first valid pair of gaps fixes the endpoint. An alternative pair does not replace it.',
        ['Starts','Overlap','Reappeared','First gap','Two gaps','Any pair','All history YES','Veto at end','Approved at end'],
        lambda v,c,g,z,q,f:[f[cohort][k]for k in ('starts','overlap','reappeared','first_available','strict_chain','any_chain','all_history','veto_return','approval')],1)
rows+=['*The first row in each five-row table is exploratory. It does not enter the six-hour result. The three-hour and daily studies overlap these observations.*','']
p=HERE/'Windows.md';check(p==p.resolve())
raw='\n'.join(rows).encode('utf8')
if not p.exists():
    with p.open('xb')as f:f.write(raw)
check(p.read_bytes()==raw)
print(hashlib.sha256(raw).hexdigest(),len(rows))
