"""Audit dated funding, costs, and exposure keys. Reconcile independent PIP-169 conclusions."""
import csv
import json
from pathlib import Path
from collections import defaultdict,Counter
from fractions import Fraction
from datetime import date
from hashlib import sha256
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from support import read, require, publish, BUY, CASES, CONFIG, HERE, LEAD, exact
from ceiling import DESIGN, DAY, dates, monday
from attribution import CEILING, POLICIES

LEAD_RESULTS='049b5196cb6baadbbca7821e51b80cc112c6f348ca09796e69a4c946e6d07f09'
OWN='ab0a99e1d55afdbcc88faa8806fea850890380a1e3a4bc70feea9206511231cb'
CASES_CHECK='8e0d42bd1853dd8596f3ef5bd0c7223eeb44302396aa432d5e7df06905956bce'
COMPONENTS='82487f34563099a0f928f8e8cae23334dc2af46ce700bc0038c19c62bb053858'

def check():
    read(LEAD/'Attribution.md',COMPONENTS)
    read(LEAD/'Plan.md',DESIGN)
    ceiling = json.loads(read(HERE/'Ceiling.json',CEILING))
    original = json.loads(read(LEAD/'Results.json',LEAD_RESULTS))
    read(LEAD/'switch.py',original['method'])
    own = json.loads(read(HERE/'Attribution.json',OWN))
    tests = json.loads(read(HERE/'Challenge.json',CASES_CHECK))
    require(own['ceiling']==CEILING and original['protocol']==CONFIG and original['plan']==DESIGN)
    require(ceiling['lead_plan']==DESIGN==tests['lead_plan'])
    files = {name:read(LEAD/name,digest) for name,digest in original['files'].items()}
    weeks = json.loads(files['Monday.json'])
    rows = list(csv.DictReader(files['Decisions.csv'].decode('ascii').splitlines()))
    grouped = defaultdict(list)
    require(len(rows)==original['rows'])
    for r in rows:
        grouped[(r['group'],r['phase'],r['cost'],r['policy'])].append(r)
    require(len(grouped)==64)
    sol = defaultdict(set)
    totals, details, shared = Counter(), {}, {}
    for (group,phase,case,policy),daily in sorted(grouped.items()):
        key = group+'/'+phase
        block = original['windows'][key]
        monthly = block[case]['accounts'][policy]
        ch = ceiling['periods'][group+'_'+phase]
        status = block['status']
        require(status['active_dates']==ch['admitted_utc_days'] and status['collision_dates']==ch['collision_dates'])
        require(status['unique_date_asset']==ch['distinct_raw_keys'] and status['raw_choices']==ch['raw_suggestions'])
        require(ch['admits']=={w:r['choices']['cautious'] for w,r in weeks[key].items() if r['choices']['cautious']})
        require(status['week_status'].get('unpriced',0)==ch['invalid'])
        start,end = date.fromisoformat(block['left']), date.fromisoformat(block['right_exclusive'])
        require([r['day'] for r in daily]==[str(d) for d in dates(start,end)])
        bp,fee = CASES[case]
        money=8_000_000
        entered,assets,gains = {},Counter(),[]
        halt = None
        for r in daily:
            day = r['day']
            stamp = date.fromisoformat(day)
            require(r['week']==str(monday(stamp)))
            require(r['style']==(weeks[key][r['week']]['choices'][policy] or ''))
            why = r['reason']
            if halt:
                require(why=='halted' and r['net']=='' and r['entry']=='' and int(r['available'])==money)
            elif why in ('closed','unpriced'):
                require(BUY+2*fee<=min(820_000,money//10))
                require(r['symbol']!=entered.get(str(stamp-DAY),[None])[0])
                require(day not in entered and r['entry'])
                if r['symbol'][:-4]=='SOL':
                    sol[(case,policy,group,phase)].add(day)
                if why=='unpriced':
                    money -= BUY+fee
                    halt = day
                    require(r['gap'] and not r['net'] and not r['exit'])
                    entered[day]=[r['symbol'],None]
                else:
                    ratio=Fraction(r['exit'])/Fraction(r['entry'])
                    gross = exact(ratio.denominator,ratio.numerator,0,0)
                    net = exact(ratio.denominator,ratio.numerator,bp,fee)
                    require(int(r['gross'])==gross and int(r['net'])==net and int(r['charge'])==gross-net)
                    entered[day]=[r['symbol'],net]
                    assets[r['symbol']]+=net
                    gains.append((gross,net))
                    money += net
            else:
                require(why in ('repeat','account_repeat','cash','no_signal','no_entry','funding'))
                if why=='funding':
                    require(BUY+2*fee>min(820_000,money//10))
                require(not r['entry'] and not r['exit'] and int(r['net'])==0)
            require(int(r['available'])==money and (r['settled']=='' if halt else int(r['settled'])==money))
            totals[why]+=1
        require(monthly['purchases']==len(entered) and monthly['sales']==len(gains) and monthly['available']==money)
        require(monthly['net']==(None if halt else money-8_000_000))
        if case=='standard' and policy in POLICIES:
            ref = own['periods'][group+'_'+phase]['ledger'][policy]
            require(ref['entries']==entered and ref['net']==monthly['net'] and ref['unresolved']==halt)
            totals['matched_account_histories']+=1
            totals['matched_purchases']+=len(entered)
        if policy=='cautious':
            require(len(gains)<=ch['admitted_utc_days'] and not halt)
            gross_sum = sum(x for x,_ in gains)
            net_sum = sum(y for _,y in gains)
            fixed = 2*len(gains)*fee
            totals['checked_cautious_histories']+=1
            require(net_sum==monthly['net'] and gross_sum==monthly['gross'])
            require(monthly['without_best_sale']==net_sum-max([0]+[y for _,y in gains]))
            require(monthly['without_best_asset']==net_sum-max([0]+list(assets.values())))
            details[key+'/'+case]=dict(gross=gross_sum,ex_best_gross=gross_sum-max([0]+[x for x,_ in gains]),
                                       fixed=fixed,proportional=gross_sum-net_sum-fixed,before_fixed=net_sum+fixed,
                                       net=net_sum,ex_best_asset=monthly['without_best_asset'],
                                       ex_best_sale=monthly['without_best_sale'])
    for key,want in original['same_policy_SOL_dates_majors_solana'].items():
        case,policy,a,b=key.split('/')
        overlap=sol[case,policy,'majors',a]&sol[case,policy,'solana',b]
        require(sorted(overlap)==want)
        if overlap:
            shared[key]=want
    require(totals['matched_account_histories']==20 and totals['checked_cautious_histories']==8)
    require(not original['eligible_for_research'])
    return dict(test_method=sha256(read(Path(__file__).resolve())).hexdigest(),
                own=OWN,primary=LEAD_RESULTS,ceiling=CEILING,challenge=CASES_CHECK,
                components_protocol=COMPONENTS,rows=len(rows),accounts=len(grouped),
                cases=tests['total'],tally=dict(totals),cautious=details,same_policy_shared_SOL=shared)

if __name__=='__main__':
    obj=check()
    print(publish('Agreement.json',obj))
    print(obj['tally'])
    print(obj['cautious'])
