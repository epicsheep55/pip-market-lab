"""Compare the independent exposure results to the primary reports, never importing lead code."""
from hashlib import sha256
import json
import csv
from statistics import median
from exposure import HERE, read_original, trajectories, D, results, cash_round

team = HERE.parent/'exposure'
expected = json.loads((HERE/'Exposure.json').read_text())
observed = json.loads((team/'Results.json').read_text())
assert sha256((team/'Cases.csv').read_bytes()).hexdigest()==observed['cases_sha256']
assert all(sha256((HERE/file).read_bytes()).hexdigest()==digest for file,digest in expected['hashes'].items())
with (team/'Cases.csv').open(newline='',encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
assert len(rows)==6*69
refs={}
try:
    dates,factors,_=read_original()
except FileNotFoundError:
    # The private file is temporary by design. The aggregate comparison is reproducible without it.
    dates=None
if dates:
    schedules=trajectories(factors)
    refs={(fee,rule):results(dates,months,D(fee)/10000) for fee in (0,20,50) for rule,months in schedules.items()}
fields, rows_compared = 0,0
for entry in observed['cases']:
    bp, key = entry['bps'], entry['strategy']
    independent = expected['cases'][str(bp)]
    check = independent[key]
    pair = independent['adaptive_vs_'+key]
    tests = dict(starts=check['starts'],median_terminal=check['median_terminal'],
                 median_drawdown=-check['median_drawdown_fraction'],worst_drawdown=-check['worst_drawdown_fraction'],
                 all_120=check['all_payments'],retained_120=check['kept_wait_wealth'],
                 active_higher=pair['higher_terminal'],active_shallower=pair['shallower_drawdown'],
                 active_more_paid=pair['more_months_paid'])
    for label, val in tests.items():
        assert val==entry[label],(bp,key,label)
        fields+=1
    series=sorted([row for row in rows if int(row['bps'])==bp and row['strategy']==key],key=lambda row:row['start'])
    assert list(range(1928,1997))==[int(row['start']) for row in series]
    assert median(int(row['payments']) for row in series)==check['median_payments']
    assert median(float(row['terminal']) for row in series)==check['median_terminal']
    assert median(float(row['drawdown']) for row in series)==-check['median_drawdown_fraction']
    if refs:
        for primary, other, active in zip(series,refs[bp,key],refs[bp,'adaptive'], strict=True):
            bal,dd,n,end,start=other
            assert float(primary['terminal'])==cash_round(bal)
            assert float(primary['drawdown'])==-round(float(dd),10)
            assert int(primary['payments'])==n
            assert primary['retained']==str(n==120 and end>=start)
            assert primary['active_higher']==str(active[0]>bal)
            assert primary['active_shallower']==str(active[1]<dd)
            assert primary['active_more_paid']==str(active[2]>n)
            rows_compared+=1
for entry in observed['same_vs_constant']:
    pair=expected['cases'][str(entry['bps'])]['same_vs_constant']
    for p,q in [('same_higher','higher_terminal'), ('same_shallower','shallower_drawdown'), ('same_more_paid','more_months_paid')]:
        assert entry[p]==pair[q]
        fields+=1
assert observed['selection_advantage']==all(
    group['adaptive']['median_terminal']>group['same']['median_terminal'] and
    group['adaptive']['all_payments']>group['same']['all_payments']
    for fee,group in expected['cases'].items() if fee!='0')
report = dict(summary_checks=fields, cases_median_checks=18, matched_calendar_rows=len(rows),
              additional_full_path_rows_matched=rows_compared,full_path_fields_matched=7*rows_compared,
              selection_test=True, hashes={s:sha256((HERE/s).read_bytes()).hexdigest()
              for s in ('Exposure.json','exposure_compare.py','../exposure/Results.json','../exposure/Cases.csv')})
file=HERE/'ExposureMatch.json'
text=json.dumps(report,indent=2,sort_keys=True)+'\n'
if not file.exists():
    file.write_text(text,encoding='utf-8',newline='\n')
else:
    recorded=json.loads(file.read_text())
    for k,v in report.items():
        if refs or k not in ('additional_full_path_rows_matched','full_path_fields_matched'):
            assert recorded[k]==v
print(text)
