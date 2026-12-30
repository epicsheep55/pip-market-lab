"""Synthetic boundaries for the first observation and anonymous scheduled slots."""
from pathlib import Path
from runpy import run_path
from copy import deepcopy

HERE=Path(__file__).resolve().parent
load=lambda name:run_path(str(HERE/name))
window=load('window.py')
bind=load('precision/boundary.py')
review=load('critic/review.py')['check']
first=window['load_first']()
keys='pass later reports candidates requested skipped failed pairs approved vetoed full_worker_slots stale outage'.split()


def samples():
    rows=[first]
    for i in range(1,12):
        row=deepcopy(first)
        c=row['counts']
        row.update(at=first['at']+30*i,published=first['published']+30*i,cycle=17738+i)
        c.update(now_ms=first['counts']['now_ms']+30000*i)
        row.update(skipped=2,vetoed=2)
        c.update(requested=1,complete=1,fresh_until_ms=c['now_ms'])
        if i==2: c['fresh_until_ms']-=1
        if i==3: row.update(failed=1);c.update(complete=0,fresh_until_ms=0)
        if i==4: c.update(workers=11)
        if i==5: c.update(risk_outage=True)
        if i==6: c.update(holds=1)
        if i==7: c.update(reports=2,omissions=1)
        if i==8: c.update(reports=0,omissions=3)
        if i==9: row=None
        if i==10:
            c.update(candidates=0,reports=0,requested=0,complete=0,fresh_until_ms=0)
            row.update(vote_counts=[],vetoed=0,skipped=0)
        if i==11: c['fresh_until_ms']+=1
        rows.append(row)
    return rows


def adverse():
    rows=samples()
    metrics=window['summarize'](rows)
    assert metrics['pass']==metrics['later']==2 and metrics['stale']==1
    assert metrics['fresh']==7 and metrics['observed']==11
    assert metrics['states'][9:11]==[(17747,'Missing'),(17748,'Empty')]
    html=window['page'](rows)
    assert bind['check_binding'](html) and review(html)
    assert bind['check_slots']([x['cycle'] if x else None for x in rows])
    assert bind['check_window'](html,{k:metrics[k] for k in keys})
    for defect in ('extra','short','duplicate','reorder','first','timestamp','votes','denominator','boolean'):
        copy=deepcopy(rows)
        if defect=='extra': copy.append(None)
        if defect=='short': copy.pop()
        if defect=='duplicate': copy[3]=copy[2]
        if defect=='reorder': copy[2],copy[3]=copy[3],copy[2]
        if defect=='first': copy[0]=None
        if defect=='timestamp': copy[1]['published']=copy[0]['published']
        if defect=='votes': copy[1]['vote_counts']=[12]
        if defect=='denominator': copy[1]['failed']=2
        if defect=='boolean': copy[1]['approved']=False
        try: window['summarize'](copy)
        except ValueError: continue
        raise AssertionError(defect)
    print('PASS 12 synthetic slots, expiry boundary, missing slots and nine malformed sequences')


if __name__=='__main__': adverse()
