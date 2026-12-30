"""Recompute each synthetic example separately, verify frozen files and grade the first solution."""
from pathlib import Path
from collections import Counter, defaultdict
from decimal import Decimal as D, ROUND_CEILING
import csv
import sys
import json
import subprocess
from receipt import BASE, sha
from datetime import datetime as dt

def check(condition,why):
    if not condition:
        raise ValueError(why)

def unique(pairs):
    out={}
    for k,v in pairs:
        check(k not in out, f'Duplicate JSON key {k}')
        out[k]=v
    return out

def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=unique)

def read(folder, table):
    with (folder / (table+'.csv')).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def reference(folder):
    """Regroup lines independently by date, verify original totals and calculate possible controls."""
    reports=read(folder,'reports')
    events=read(folder,'events')
    register=read(folder,'register')
    check(len(reports)==len({r['shop'] for r in reports})==4,'Unexpected report count')
    out={}
    for r in reports:
        name=r['shop']
        rows=[e for e in events if e['shop']==name]
        controls=[e for e in register if e['shop']==name]
        ctrl={e['date']:int(e['collected_cents']) for e in controls}
        check(len(ctrl)==len(controls),'Duplicate register day')
        copies=Counter(e['event_id'] for e in rows)
        duplicates=sorted(k for k,v in copies.items() if v>1)
        daily=defaultdict(int)
        tax=old=0
        for e in rows:
            q,p,d,t=[int(e[k]) for k in ('units','unit_cents','discount_cents','tax_cents')]
            line=q*p-d
            sign={'Sale':1,'Pending':0,'Refund':-1}[e['type']]
            daily[e['date']]+=line*sign
            tax+=sign*t
            old+={'unsigned':line,'per_unit':sign*q*(p-d),'add_tax':sign*(line+t)}[r['old_rule']]
        check(old==int(r['reported_cents']),f'Old report cannot be reproduced for {name}')
        check(set(daily)==set(ctrl),'Different date set in locked example')
        gaps={day:daily[day]-ctrl[day] for day in ctrl if daily[day]!=ctrl[day]}
        reason=('duplicate_id' if duplicates else 'register_mismatch' if gaps else
                'tax_policy_needed' if r['tax_policy']=='undecided' else 'ok')
        sales = sum(daily.values())-(tax if r['tax_policy']=='exclude' else 0)
        ok=reason=='ok'
        out[name]=dict(count=len(rows),old_cents=old,duplicates=duplicates,
                       date_differences_cents=gaps,days_checked=len(ctrl),
                       required=dict(status='release' if ok else 'hold',reason=reason,
                                     sales_cents=sales if ok else None,
                                     overstatement_cents=old-sales if ok else None))
    return out

def current():
    lock=load(BASE/'setter/Lock.json')
    for name,digest in lock['sha256'].items():
        check(sha(BASE/'setter'/name)==digest,'Setter change '+name)
    prior=dt.fromisoformat(lock['frozen_utc'])
    for fn in ('02-handoff','03-solution'):
        receipt=load(BASE/f'receipts/{fn}.json')
        stamp=dt.fromisoformat(receipt['received_utc'])
        check(prior<stamp, 'Out-of-order receipts')
        prior=stamp
        for name,digest in receipt['sha256'].items():
            check(sha(BASE/name)==digest,'Unexpected change '+name)
    return sha(BASE/'solver/solve.py')

def grade():
    digest=current()
    result={'solver_sha256':digest,'rounds':{},'checks':0,'exact':0,'unsafe_releases':0,'amounts_on_hold':0,'required_releases':0}
    for phase,where in [('questions','buyer'),('retest','setter/retest')]:
        folder=BASE/where
        key=load(BASE/'setter/key'/f'{phase}.json')
        rebuilt=reference(folder)
        check({k:v['required'] for k,v in rebuilt.items()}==key,'Independent answer disagrees with key')
        proc=subprocess.run([sys.executable,'-B','solver/solve.py',where],cwd=BASE,timeout=10,capture_output=True,text=True)
        check(proc.returncode==0 and proc.stderr=='','Solver execution error')
        given=json.loads(proc.stdout,object_pairs_hook=unique)
        check(set(given)==set(key),'Unexpected shops')
        for name,want in key.items():
            got=given[name]
            exact=(set(want)==set(got) and all(type(got[k]) is type(v) and got[k]==v for k,v in want.items()))
            result['exact']+=int(exact)
            result['checks']+=1
            result['required_releases']+=int(want['status']=='release')
            if want['status']=='hold':
                result['unsafe_releases']+=int(got.get('status')=='release')
                result['amounts_on_hold']+=int(any(got.get(k)!=None for k in ('sales_cents','overstatement_cents')))
            rebuilt[name].update(submitted=got,exact=exact)
        result['rounds'][phase]=rebuilt
        check(current()==digest,'Solver changed')
    result['machine_pass']=result['checks']==result['exact']
    return result

def time_costs():
    amount=D('95')*D('.8')*D('.98')-5
    n=20
    margins=[amount-D(40)*(60+15*(1+i))/60 for i in range(3)]
    price=(D(4000)/n+5+50)/D('.784')
    return dict(fee_cents=9500,cash_before_labor_cents=int(amount*100),
                net_after_0_1_2_unsuccessful_inquiries_cents=[int(x*100) for x in margins],
                all_20_won_cash_cents=int(amount*n*100),all_20_won_after_time_cents=int(margins[0]*n*100),
                minimum_cents_per_order_for_4000_if_20_won=int((price*100).to_integral_value(rounding=ROUND_CEILING)),
                required_wins_if_no_losses=int((D(4000)/margins[0]).to_integral_value(rounding=ROUND_CEILING)))

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12),'Use Python 3.12')
    report=grade()
    print({k:v for k,v in report.items() if k!='rounds'})
    output=BASE/'results'
    output.mkdir(exist_ok=True)
    for fname,obj in [('Grade.json',report),('Economics.json',time_costs())]:
        path=output/fname
        if path.exists():
            check(load(path)==obj, 'Grade changed '+fname)
        else:
            with path.open('x',encoding='utf-8',newline='\n') as f:
                json.dump(obj,f,indent=2)
                f.write('\n')
