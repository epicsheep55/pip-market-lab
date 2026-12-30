"""An additional precondition for the two-date Reed exercise. Run from the trial root with -m coverage.check."""
from collections import Counter
import json
from grade import BASE, read, load, sha, check
from solver.solve import reconcile

DAY14, DAY15 = '2026-12-14', '2026-12-15'
AGREED = {DAY14, DAY15}

def test_input(report, events, controls, zero_days):
    actual={e['date'] for e in events}
    if Counter(c['date'] for c in controls)!=Counter(AGREED):
        return 'register_dates',None
    if actual & zero_days:
        return 'contradiction',None
    if actual | zero_days != AGREED:
        return 'activity_unknown',None
    if any(int(c['collected_cents']) for c in controls if c['date'] in zero_days):
        return 'nonzero_control',None
    normalized=[c for c in controls if c['date'] not in zero_days]
    result,old_matches=reconcile(report,events,normalized)
    if not old_matches:
        return 'unexplained_old_report',None
    if result['status']!='release':
        return result['reason'],None
    return 'ok',result['sales_cents']

def run():
    lock=load(BASE/'coverage/Lock.json')
    for p,h in lock['files'].items():
        check(sha(BASE/p)==h,'Frozen dependency changed '+p)
    def reed(name):
        return [x for x in read(BASE/'buyer',name) if x['shop']=='Reed']
    orig,=reed('reports')
    events,controls=reed('events'),reed('register')
    partial=[x for x in events if x['date']==DAY14]
    matched=[x for x in controls if x['date']==DAY14]
    other=matched+[dict(shop='Reed',date=DAY15,collected_cents='0')]
    partial_old=dict(orig,reported_cents=str(4950-605))
    cases=[
        ('complete',orig,events,controls,set(),5265),
        ('absent',orig,[],[],set(),None),
        ('one_day',partial_old,partial,matched,set(),None),
        ('assumed_zero',partial_old,partial,other,set(),None),
        ('confirmed_zero',partial_old,partial,other,{DAY15},4660),
        ('old_total',dict(orig,reported_cents='4951'),events,controls,set(),None),
        ('contradiction',orig,events,controls,{DAY15},None)]
    details={}
    for name,r,e,c,z,target in cases:
        original,old_matches=reconcile(r,e,c)
        reason,after=test_input(r,e,c,z)
        details[name]=dict(original_status=original['status'],original_sales_cents=original['sales_cents'],
                           old_reproduced=old_matches,confirmed_zero_dates=sorted(z),guard_reason=reason,
                           guarded_sales_cents=after,expected_cents=target,matched=(target==after))
    return details

if __name__=='__main__':
    tests=run()
    check(tests==load(BASE/'coverage/Results.json')['tests'],'Changed secondary cases')
    print(sum(int(r['matched']) for r in tests.values()),'of',len(tests),'secondary checks match')
