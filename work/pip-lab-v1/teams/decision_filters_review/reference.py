"""PIP-188. Immutable reference based only on the four supplied aggregate studies."""
import csv
import hashlib
import io
import itertools
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal as D
from pathlib import Path

assert sys.version_info[:2] == (3, 12)
HERE = Path(__file__).resolve().parent
TEAMS = HERE.parent
SHA = lambda b: hashlib.sha256(b).hexdigest()
SOURCES = {}
CASH = 8_000_000
GROUPS = ('majors', 'solana')
PERIODS = ('validation', 'later')
CLOCKS = {
    'majors': ('2025-08-01', '2026-02-01', '2026-08-01'),
    'solana': ('2025-12-01', '2026-06-01', '2026-12-01'),
}
def read(name):
    f = TEAMS / name
    assert f.resolve().is_relative_to(TEAMS) and f.is_file()
    b = f.read_bytes()
    SOURCES[name] = SHA(b)
    return json.loads(b) if f.suffix == '.json' else list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))

def tick(date):
    return int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp())

def us(x):
    """Weekly money is in dollars. Convert realized values exactly."""
    if not x:
        return None
    v = D(x) * 1_000_000
    assert int(v) == v
    return int(v)

def envelope(profits):
    """Independent dynamic programming over keep counts, including the empty selection."""
    size = len(profits)
    optimal = [0]
    for value in profits:
        prior = optimal
        optimal = [0] + [max(prior[j], prior[j-1]+value) for j in range(1,len(prior))] + [prior[-1]+value]
    longest = max([j for j,x in enumerate(optimal) if x > 0] or [0])
    best = max(optimal[100:],default=None)
    count = optimal.index(best,100) if best is not None else None
    win = max([0]+profits) if count else None
    return dict(all_net=optimal[-1],wins=sum(x>0 for x in profits),flat=profits.count(0),
                losses=sum(x<0 for x in profits),count_shortfall=max(0,100-size),
                maximum_profitable_count=longest,minimum_losses_removed=size-longest if longest else None,
                minimum_removed_at_100=size-longest if longest>=100 else None,
                profitable_count_shortfall=max(0,100-longest),best_count=count,best_net=best,
                strict_shortfall=max(0,1-best) if count else None,best_gain=win,
                without_best=best-win if count else None,remaining_count=count-int(win>0) if count else None)

def higher_fixed_status(rows):
    """Reproduce original higher-cost funded ticket prefix. Never force a missing sale."""
    net = closed = 0
    for d,_,ticket,state,_,_,higher in rows:
        if ticket+12_400 > min(820_000,(CASH+net)//10):
            return 'capacity',net,closed,d
        if state=='unresolved':
            return 'unknown',net,closed,d
        if state!='canceled':
            net += higher
            closed += 1
    return 'complete',net,closed,None

def turnover(pair):
    base, alt = pair['base'], pair['challenge']
    for branch in (base,alt):
        assert branch['gross']-branch['fees']==branch['closed_net']
        assert branch['fees']==branch['fixed']+branch['variable']
    costs = base['fees']-alt['fees']
    prices = alt['gross']-base['gross']
    assert pair['closed_comparison']==dict(cost_saved=costs,net_change=costs+prices,price_change=prices,
        fixed_saved=base['fixed']-alt['fixed'],proportional_saved=base['variable']-alt['variable'])
    veto = pair['base_only_due_to_veto']['n']
    moved = pair['base_only_due_to_other']['n']
    new = pair['challenge_only']['n']
    assert base['n']==pair['n_common']+veto+moved and alt['n']==pair['n_common']+new
    priced = base['net'] is not None and alt['net'] is not None
    assert pair['eligibility']==('unresolved' if not priced else 'under_100' if min(base['n'],alt['n'])<100 else 'sufficient')
    assert pair['full_net_difference']==(prices+costs if priced else None)
    assert base['hold_sol']==alt['hold_sol']
    if priced:
        assert alt['net']-base['net']==prices+costs
        assert alt['net']<0 and prices+costs>0
    return dict(status=pair['eligibility'],baseline_net=base['net'],filtered_net=alt['net'],sol=base['hold_sol'],
                original_closed=base['n'],filtered_closed=alt['n'],vetoes=alt['vetoes'],direct_vetoes=veto,
                other_displaced=moved,new_sales=new,common_sales=pair['n_common'],resized_common=pair['n_changed_size'],
                saved_charges=costs if priced else None,price_change=prices if priced else None,
                change=pair['full_net_difference'],without_best=alt['final_without_best'] if priced else None)

def build():
    fx = read('turnover_question/Effects.json')['pairs']
    weekrows = read('week_reference/Tracks.csv')
    memrows = read('five_memory/Comparison.csv')
    bounds = read('skip_ceiling/Bounds.json')
    week = {(r['group'],int(r['id']),r['period']):r for r in weekrows}
    memory = {(r['basket'],int(r['rule']),r['period']):r for r in memrows}
    keys = list(itertools.product(GROUPS,range(1,13),PERIODS))
    assert len(weekrows)==len(memrows)==len(bounds)==48 and set(keys)==set(week)==set(memory)
    assert len(fx)==8
    out = {}
    for k in keys:
        basket,rule,period = k
        key = '|'.join(map(str,k))
        z,w,m = bounds[key],week[k],memory[k]
        dates = CLOCKS[basket]
        start,end = dates[0:2] if period=='validation' else dates[1:]
        rows = z['rows']
        assert all(tick(start)<=r[0]<r[4]<tick(end) and r[0]%21600==0 and r[4]%3600==0 for r in rows)
        assert all(x[4]<y[0] for x,y in zip(rows,rows[1:]))
        assert all(r[2]==620_000 for r in rows)
        assert w['reference']==('BTCUSDT' if basket=='majors' else 'SOLUSDC')
        assert w['rule']==m['name']
        assert w['final_pass']==m['fully_qualified']=='False'
        gaps = [(i,r) for i,r in enumerate(rows) if r[3] in ('canceled','unresolved')]
        assert len(gaps)<=1
        strict = not gaps
        gap = gaps[0][1] if gaps else None
        issue = gap[3] if gaps else None
        assert all(r[5] is None and r[6] is None for _,r in gaps)
        closed = [r for r in rows if r[3] in ('stop','time')]
        assert z['closed']==int(w['original_sales'])==int(m['baseline_closes'])==len(closed)
        assert z['scheduled']==len(rows)==len(closed)+len(gaps)
        assert z['prefix']==(gaps[0][0] if gaps else len(closed))
        assert z['first_gap']==(gap[0] if gap else None)
        assert z['canceled']==int(w['original_canceled'])==int(m['canceled_opens'])==int(issue=='canceled')
        assert z['unresolved']==int(w['original_unresolved'])==int(m['unknown_exits'])==int(issue=='unresolved')
        assert strict==(z['status']=='COMPLETE')==(w['comparison_complete']=='True')
        assert (issue!='unresolved')==(m['comparable']=='True')
        assert all(r[5]>r[6] for r in closed)
        original = sum(r[5] for r in closed)
        assert original==int(m['baseline_prefix_net'])
        assert us(w['original_net_usd'])==(None if issue=='unresolved' else original)
        higher_status,prefix,nh,stop = higher_fixed_status(rows)
        assert higher_status==m['stress_original_status'] and prefix==int(m['stress_original_prefix_net'])
        assert m['stress_filtered_status']=='complete'
        sol = us(w['sol_net_usd'])
        assert sol == int(m['sol_net'])
        projected = {}
        for name,index in [('standard',5),('higher',6)]:
            expected = envelope([r[index] for r in closed]) if strict else None
            assert expected == z[name],(key,name)
            projected[name] = expected
        if strict and higher_status=='complete':
            assert projected['higher']['all_net']==prefix
        wf,wh = us(w['filtered_net_usd']),us(w['stress_net_usd'])
        wn = int(w['funded_sales'])
        assert wn==int(w['rising_closed'])
        assert (wf is not None)==(w['standard_status']=='priced')
        assert (wh is not None)==(w['stress_status']=='priced')
        assert int(w['mixed_groups'])>0
        if wf is not None:
            assert wf==us(w['reference_closed_net_usd'])+us(w['others_closed_net_usd']) and wh<wf
        we = D(w['matched_expected_usd'])*1_000_000
        mn,mf,mh = int(m['filtered_closes']),int(m['filtered_prefix_net']),int(m['stress_filtered_prefix_net'])
        assert (mh<mf if mn else mh==mf==0)
        me = D(m['equal_count_net_expectation']) if m['equal_count_net_expectation'] else None
        assert (me is not None)==(m['comparable']=='True')
        if me is not None:
            assert D(m['activity_effect'])==me-original and D(m['selection_effect'])==mf-me
            if not int(m['cold']) and not int(m['unavailable']) and strict:
                assert (D(original)*mn/len(closed)).quantize(D('0.0001'))==me
        if strict:
            assert int(m['skipped'])+mn==len(closed)
            assert wh is not None and wf is not None
        obj = dict(group=basket,rule=rule,name=w['rule'],period=period,start_utc=start,end_exclusive_utc=end,
                   scheduled=len(rows),closed=len(closed),before_first_gap=z['prefix'],strict=strict,
                   exclusion=issue,missing_decision_utc=datetime.fromtimestamp(gap[0],timezone.utc).isoformat() if gap else None,
                   standard_original=original if strict else None,standard_sol=sol,standard_cash=0,
                   higher_original_funding=dict(status=higher_status,closed=nh,net=prefix if higher_status=='complete' else None,
                                                prefix_net=prefix,stopped_at=stop),
                   week=dict(eligible=strict,anchor=w['reference'],retained_closed=wn,standard=wf,higher=wh,
                             random_micro=str(we) if strict else None,selection_micro=str(wf-we) if strict else None,
                             mixed_groups=int(w['mixed_groups']),without_best=us(w['without_best_sale_usd'])),
                   memory=dict(eligible=me is not None,retained_closed=mn,standard=mf,higher=mh,
                               skipped=int(m['skipped']),cold=int(m['cold']),unavailable=int(m['unavailable']),
                               choice=bool(mn) and me is not None,random_micro=str(me) if me is not None else None,
                               selection_micro=str(mf-me) if me is not None else None,
                               without_best=int(m['filtered_minus_best_positive'])),
                   hindsight=projected,turnover=None)
        if rule==1:
            obj['turnover']={label:turnover(fx[f'{basket}/{period}/{cost}'])
                             for label,cost in [('standard','standard'),('higher','stress')]}
            assert obj['turnover']['standard']['baseline_net']==obj['standard_original']
            assert obj['turnover']['standard']['sol']==sol
        out[key]=obj
    return out

def groupstats(rows):
    strict = [x for x in rows if x['strict']]
    result = dict(total=len(rows),strict=len(strict),canceled=sum(x['exclusion']=='canceled' for x in rows),
                  unresolved=sum(x['exclusion']=='unresolved' for x in rows),original_sales=sum(x['closed'] for x in strict),
                  fixed_higher_status=dict(Counter(x['higher_original_funding']['status'] for x in strict)))
    for filter_name in ('week','memory'):
        candidates = [x for x in rows if x[filter_name]['eligible']]
        flt = [x[filter_name] for x in strict]
        result[filter_name] = dict(original_study_eligible=len(candidates),retained_sales=sum(v['retained_closed'] for v in flt),
            ahead_of_original=sum(x[filter_name]['standard']>x['standard_original'] for x in strict),
            ahead_of_sol=sum(x[filter_name]['standard']>x['standard_sol'] for x in strict),
            above_cash=sum(v['standard']>0 for v in flt),higher_above_cash=sum(v['higher']>0 for v in flt),
            idle=sum(v['retained_closed']==0 for v in flt),
            beat_random=sum(D(v['selection_micro'])>0 for v in flt),choice_count=sum(v.get('choice',True) for v in flt))
    for cost in ('standard','higher'):
        vals = [x['hindsight'][cost] for x in strict]
        eligible = [v for v in vals if v['best_net'] is not None]
        result[cost+'_bound'] = dict(eligible=len(eligible),max_profitable_count=max(v['maximum_profitable_count'] for v in vals),
            cash_beaten_at_floor=sum(v['best_net']>0 for v in eligible),
            best_balance_at_floor=CASH+max(v['best_net'] for v in eligible) if eligible else None)
    return result

if __name__=='__main__':
    data = build()
    rows = list(data.values())
    summary = {name:groupstats([x for x in rows if x['period']==name]) for name in PERIODS}
    summary['all'] = groupstats(rows)
    assert summary['all']['strict']==41 and summary['all']['canceled']==2 and summary['all']['unresolved']==5
    assert summary['all']['memory']['original_study_eligible']==43
    assert summary['later']['higher_bound']['best_balance_at_floor']==7341537
    assert summary['later']['higher_bound']['max_profitable_count']==80
    assert sum(v['scheduled'] for v in rows)==3316 and sum(v['closed'] for v in rows)==3309
    report=dict(sha256=SOURCES,checker=SHA(Path(__file__).read_bytes()),version=sys.version.split()[0],summary=summary,
        money='Integer microdollars of change from $8. Fractional microdollars use decimal strings. Only best_balance_at_floor is an ending balance.',
        eligibility='Use strict for shared comparisons. Standalone source fields can be priced on excluded rows. A higher prefix is final only for complete funding.',
        combinations=data)
    target = HERE/'Reference.json'
    content = (json.dumps(report,sort_keys=True,indent=2)+'\n').encode()
    if target.exists():
        assert target.read_bytes()==content, 'Preserve the original reference and use a new version for further changes.'
    else:
        target.write_bytes(content)
    print('Verified',len(rows),'calendars',SHA(content))
    print(json.dumps(summary))
