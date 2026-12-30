"""PIP-432. Verify the archived audit and ledger without regenerating any history."""
from copy import deepcopy
import csv
from hashlib import sha256
from importlib.util import module_from_spec,spec_from_file_location
import io
import json
from pathlib import Path
from runpy import run_path
import sys
import unittest

D=Path(__file__).resolve().parent
INGEST=run_path(str(D/'inputs.py'))
L=run_path(str(D/'ledger.py'))
need=L['need']

OWNERS={
 'evidence50':'Freeze identity keys, preserve every indexed sale in date order, cross-check all three axes.',
 'calculator':'Reconcile settlements, outstanding debit and account totals.',
 'controls':'Reconstruct six-hour clock coverage, status precedence and sale correspondence.',
 'months':'Bound UTC hour overlap and verify the interval sweep.',
 'status':'Match restart rows to full histories and separate earlier open positions.',
 'regimes':'Trace first cross-feed differences and exact coincidences.',
 'fees':'Separate size, appointment, price and flow reuse under changed charges.',
 'progress_bars':'Test the 100-close denominator and false passes from stacking.',
 'outliers':'Identify shared positive paths by their lowest net in matched cases.',
 'critic':'Independently count exact identities with rational numbers and SQLite.'
}

def encode(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False,ensure_ascii=False)+'\n').encode()

def csvdata(rows):
    output=io.StringIO(newline='')
    writer=csv.DictWriter(output,fieldnames=tuple(rows[0]),lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode()

def test(path,owner):
    spec=spec_from_file_location('p432_'+owner,path)
    module=module_from_spec(spec)
    spec.loader.exec_module(module)
    result=unittest.TestResult()
    unittest.defaultTestLoader.loadTestsFromModule(module).run(result)
    if not result.wasSuccessful() or result.skipped or not result.testsRun:
        raise RuntimeError(owner,result.errors+result.failures+result.skipped)
    return result.testsRun

def cross_check(scopes,pairs,results):
    for scope,item in scopes.items():
        other=results['critic']['scopes'][scope]
        need(item['sales']==other['rows'] and item['review_slots']==other['global_keys']['review_slots'],
             'scope mismatch '+scope)
        need(results['months']['groups'][scope]['distinct_intervals']==item['keys']['interval']['unique'],
             'interval sweep mismatch')
        for field,record in item['keys'].items():
            need(other['global_keys'][field]==record['unique'] and other['with_feed'][field]==record['with_feed'],
                 scope+' '+field+' disagrees')
    checked_metrics=0
    for pair in pairs:
        window,feed,fee=pair['left'].split('|')
        axis=pair['axis']
        if axis=='window':
            direct=results['status']['pairs'][feed+'|'+fee]
            names=('shared','full_only','restart_only')
        elif axis=='fee':
            direct=results['fees']['comparisons'][window+'|'+feed]['counts']
            names=('common','only_0','only_200')
        else:
            direct=results['regimes'][window+'|'+fee]['counts']
            names=('both','kucoin_only','binance_only')
        for k,counts in pair['keys'].items():
            if axis=='fee' and k not in ('choice','path','purchased','closed','priced','flow'):
                continue
            if axis=='window' and k=='exit':
                continue
            ref=k+'_lot' if k in ('purchased','closed','priced') else k
            if axis=='fee' and k=='flow':
                ref='cash_flow'
            need([direct[ref][j] for j in names]==[counts[j] for j in ('common','left_only','right_only')],
                 'unreconciled '+axis+' '+pair['left']+' '+k)
            checked_metrics+=1
    need(checked_metrics==92 and len(pairs)==12,'comparison count')
    need(results['calculator']['sales']==results['controls']['matched_sales']==scopes['all']['sales'],'sale count')
    need(results['critic']['fresh_trades']==results['progress_bars']['verified_trades']==0,'no fresh sales')
    need(results['critic']['false_passes']==results['progress_bars']['false_passes']==4,'stacking')
    return checked_metrics

def checked():
    need(sys.version_info[:2]==(3,12) and __debug__,'Use unoptimized Python 3.12')
    inputs=INGEST['load']()
    sales,reviews,accounts,agreement=inputs
    rows=L['trace'](*inputs)
    tests,results,people={},{},[]
    for name,role in OWNERS.items():
        if name=='evidence50':
            files=[D/f for f in ('test_ledger.py','inputs.py','ledger.py','Protocol.md','check.py')]
        else:
            files=[D/name/k for k in ('test_audit.py','audit.py')]
            results[name]=run_path(str(files[1]))['proof'](*deepcopy(inputs))
        tests[name]=test(files[0],name)
        people.append(dict(owner=name,role=role,tests=tests[name],
                       files={f.relative_to(D).as_posix():sha256(f.read_bytes()).hexdigest() for f in files}))
    groups={}
    for k in ('all','full','restart'):
        def subset(data):
            return [r for r in data if k=='all' or r['window']==k]
        groups[k]=L['dimensions'](subset(rows),subset(reviews))
    pairs=L['comparisons'](rows)
    matched=cross_check(groups,pairs,results)
    special=L['exceptions'](rows)
    pins={**agreement['files'],'Plan.md':INGEST['PLAN'],'Agreement.json':INGEST['PIN']}
    table=csvdata(rows)
    report=dict(study='PIP-432',original='PIP-426',protocol_sha256=INGEST['PROTOCOL'],
                original_inputs=pins,ledger_sha256=sha256(table).hexdigest(),
                columns=dict(sale_i='Sales.csv data index, zero-based',review_i='Reviews.csv data index, zero-based',
                    matching_full_sale_i='Sales.csv data index for same feed, fee and sale in full account',
                    ledger_i='Ledger.csv data index, zero-based, decision UTC then symbol, window, feed and fee',
                    account_sale_number='1-based within account',
                    first_fields='first_* is the earliest matching global ledger_i under each exact key',
                    micro='extra millionths of one dollar per leg'),
                keys=L['CLOCK_FIELDS'],groups=groups,
                examples_ledger_indices=special,threshold=results['progress_bars'],
                shared_trade=results['outliers'],hour_bounds=results['months']['groups'],
                full_vs_restart=results['critic']['lineage'],
                official={'verified_trades':0,'required':100,'new_market_evidence':0,
                          'credit_added':0,'live_authority':False},
                caveat='A count of distinct fields is not a count of independent observations.')
    other=dict(matched_dimensions=matched,pairs=pairs,assessments=results)
    outputs={'Ledger.csv':table,'Result.json':encode(report),'Audit.json':encode(other),
             'Contributions.json':encode(people),'Tests.json':encode(dict(methods=sum(tests.values()),by_owner=tests,
                                        skipped=0,comparisons=len(pairs),reconciled_metrics=matched))}
    return outputs

if __name__=='__main__':
    for name,raw in checked().items():
        need((D/name).read_bytes()==raw,'archived output mismatch '+name)
        print(name,sha256(raw).hexdigest())
