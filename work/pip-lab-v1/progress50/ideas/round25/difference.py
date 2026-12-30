"""Reconcile removed and added lots using only previously settled matched ledgers."""
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D
from pathlib import Path
import csv
import json
import io
import runpy
import sys

HERE = Path(__file__).resolve().parent
helpers = runpy.run_path(str(HERE/'freeze.py'))
read, sha, save, SOURCE = [helpers[x] for x in ('read','sha','save','SOURCE')]
AGREEMENT = '06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9'


def ledgers(folder, receipt):
    raw = json.loads(receipt.read_bytes())
    groups = defaultdict(lambda: {'Accounts':{}, 'Sales':{}, 'Reviews':{}})
    for section in ('Accounts', 'Sales', 'Reviews'):
        name = section + '.csv'
        assert sha(folder/name) == raw['files'][name]
        for row in read(folder/name):
            if folder == SOURCE:
                if row['mode'] != 'daily' or row['signal'] != row['execution']:
                    continue
                row['feed'] = row['execution']
            k = row['window'],row['feed'],row['micro']
            t = row.get('decision',''), row.get('symbol','')
            assert t not in groups[k][section]
            groups[k][section][t] = row
    return groups


def totals(group, rows):
    values = [D(group[k]['net']) for k in rows]
    wins = [x for x in values if x>0]
    losses = [x for x in values if x<0]
    return dict(count=len(rows), gains=len(wins), losses=len(losses),
                net_gains=sum(wins,D(0)), net_losses=sum(losses,D(0)), net=sum(values,D(0)))


def hours(group):
    seconds = sum((datetime.fromisoformat(t['exit']) - datetime.fromisoformat(t['entry'])).total_seconds()
                  for t in group.values())
    assert seconds % 3600 == 0
    return int(seconds//3600)


def compare(k,old,new):
    p,feed,micro = k
    original, limited = old['Sales'], new['Sales']
    a,b = old['Accounts']['',''], new['Accounts']['','']
    assert old['Reviews'].keys()==new['Reviews'].keys()
    assert D(a['cash']) == D(b['control'])
    start = datetime.fromisoformat(('2025' if p=='full' else '2026') + '-08-01T00:00Z')
    end = datetime.fromisoformat('2026-12-01T00:00Z')
    span = end-start
    assert span==timedelta(hours=6*len(new['Reviews']))
    assert all(start <= datetime.fromisoformat(t[0]) < end for t in new['Reviews'])
    kept = original.keys() & limited.keys()
    removed = original.keys()-limited.keys()
    added = limited.keys()-original.keys()
    for t in kept:
        for field in ('entry','exit','reason'):
            assert original[t][field] == limited[t][field]
        for field in ('cap','units','buy','sell','debit','credit','net','gross'):
            assert D(original[t][field])==D(limited[t][field])
    blocked = {k for k in removed if new['Reviews'][k]['status']=='budget'}
    displaced = {k for k in removed if new['Reviews'][k]['status']=='busy'}
    assert blocked | displaced == removed
    assert all(old['Reviews'][k]['status']=='busy' for k in added)
    result = dict(window=p,feed=feed,micro=micro,days=span.days,hours=span.days*24,
                  old_hours=hours(original), new_hours=hours(limited), common=len(kept),
                  old_cash=D(a['cash']),new_cash=D(b['cash']),delta=D(b['cash'])-D(a['cash']),
                  old_gross=D(a['gross']),new_gross=D(b['gross']), old_cost=D(a['cost']),new_cost=D(b['cost']),
                  gross_change=D(b['gross'])-D(a['gross']),cost_saved=D(a['cost'])-D(b['cost']))
    for label, source, subset in [('removed',original,removed), ('added',limited,added),
                                   ('blocked',original,blocked), ('displaced',original,displaced)]:
        result.update({label+'_'+name:value for name,value in totals(source,subset).items()})
    result['common_change'] = totals(limited,kept)['net']-totals(original,kept)['net']
    assert result['common_change']==0
    assert result['removed_net']==result['blocked_net']+result['displaced_net']
    assert result['delta']==result['gross_change']+result['cost_saved']==result['added_net']-result['removed_net']
    return result


def run(create=False):
    assert sha(HERE/'Agreement.json') == AGREEMENT
    assert sha(SOURCE/'Receipt.json')==helpers['PIN']['source/Receipt.json']
    old, new = ledgers(SOURCE,SOURCE/'Receipt.json'),ledgers(HERE,HERE/'Agreement.json')
    assert len(old) == 8 and old.keys()==new.keys()
    pairs = [compare(k,old[k],new[k]) for k in old]
    out = io.StringIO(newline='')
    writer = csv.DictWriter(out, fieldnames=list(pairs[0]),lineterminator='\n')
    writer.writeheader()
    for row in pairs:
        writer.writerow({k:format(x,'f') if isinstance(x,D) else x for k,x in row.items()})
    print('Difference.csv',save('Difference.csv',out.getvalue().encode(),create))


if __name__=='__main__':
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in ([],['create']):
        raise SystemExit('Requires Python 3.12 -B -I -S')
    run(bool(sys.argv[1:]))
