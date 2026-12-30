"""Exact comparison after independent report retention. Original starts only after scoring."""
from pathlib import Path
from datetime import UTC,datetime
from collections import Counter
import hashlib,json,sys

HERE=Path(__file__).resolve().parent
PIN='b71350adcbe47608de97e83bd1e5528b653ce77a156a04762469ef97adbed654'

def verify(ok,reason):
    if not ok: raise ValueError(reason)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load(path):
    raw=path.read_bytes()
    return json.loads(raw),hashlib.sha256(raw).hexdigest()

def save(name,data):
    target=HERE/name
    if not target.exists():
        with target.open('x',encoding='ascii',newline='\n') as fp:
            json.dump(dict(utc=datetime.now(UTC).isoformat(),bound=data),fp,sort_keys=True,indent=2)
            fp.write('\n')
    old,receipt=load(target)
    verify(data==old['bound'],'changed '+name)
    print(name,receipt)

def compare(left,right,key,counts):
    verify(type(left)==type(right),'types differ '+key)
    if isinstance(left,dict):
        verify(left.keys()==right.keys(),'fields differ '+key)
        for name in left:
            compare(left[name],right[name],key+'.'+name,counts)
    elif isinstance(left,list):
        verify(len(left)==len(right),'length mismatch '+key)
        for j,entry in enumerate(left):
            compare(entry,right[j],key+f'[{j}]',counts)
    else:
        verify(left==right,'first difference '+key)
        counts[type(left).__name__]+=1

def inspect_summary(group,phase,accounts,fixed,diagnostics):
    prefix=group+'|'+phase
    checks={}
    for policy in ('family','raw'):
        s=accounts[prefix+'|standard|'+policy]
        h=accounts[prefix+'|higher|'+policy]
        baseline=accounts[prefix+'|standard|raw']
        same=fixed[prefix+'|'+policy]
        def complete(a):
            return a['net'] is not None and a['bought']==len(a['positions'])
        def above(x,y=0):
            return None if x is None or y is None else x>y
        tests=dict(standard_priced=complete(s),sol_priced=diagnostics[prefix]['sol_gaps']==0,
                   cash=above(s['net']),sol=above(s['net'],s['sol']),
                   remove_best=above(s['without_best']))
        if policy=='family':
            tests.update(raw_priced=complete(baseline),beat_raw=above(s['net'],baseline['net']))
        if phase=='later':
            tests.update(sales=s['sold']>=100,higher_priced=complete(h),higher_cash=above(h['net']),
                         fixed_cash=above(same['net']))
        checks[policy]=dict(tests=tests,passes=all(tests.values()))
    return checks

def check_starts(accounts,signals):
    archive,source=load(HERE.parents[1]/'week_reference'/'Screen.json')
    verify(source==PIN,'original calendar')
    stats={}
    for key,account in accounts.items():
        group,phase,mode,policy=key.split('|')
        others={str(rule):{(row[0],row[1]) for row in archive[f'{group}|{rule}|{phase}']['events']}
                 for rule in range(1,13)}
        union=set().union(*others.values())
        eligible={(r[0],name) for r in signals[group+'|'+phase] for name in r[4] if name}
        current={(d,name) for d,name,_,reason,*_ in account['positions']
                 if reason not in ('frozen_pending','no_entry')}
        verify(len(current)==account['bought'] and current<=eligible,'unexplained fill')
        partner=accounts['|'.join((group,phase,mode,'raw' if policy=='family' else 'family'))]
        alternate={(d,name) for d,name,_,reason,*_ in partner['positions']
                   if reason not in ('frozen_pending','no_entry')}
        stats[key]=dict(fills=len(current),outside_union=len(current-union),not_nominated=len(current-eligible),
                        absent_by_rule={k:len(current-v) for k,v in others.items()},
                        shared_with_other_policy=len(current&alternate),
                        only_this_policy=len(current-alternate))
    return dict(calendar=source,stats=stats)

def main():
    verify(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
           sys.dont_write_bytecode,'Python 3.12 -I -S -B required')
    evidence,proof=load(HERE/'Receipt.json')
    frozen,seal=load(HERE/'Frozen.json')
    verify(evidence['bound']['method']==seal,'method mismatch')
    for p,h in frozen['bound']['sources'].items():
        verify(digest(HERE/p)==h,'source drift')
    own={}
    for name,expected in evidence['bound']['results'].items():
        own[name],h=load(HERE/name)
        verify(h==expected,'local result drift')
    context=dict(receipt=proof,driver=digest(Path(__file__)))
    if sys.argv[1:]==['compare']:
        accepted={}
        for name in ('Signals.json','Accounts.json','Fixed.json'):
            lead,signature=load(HERE.parent/name)
            counts=Counter()
            compare(own[name],lead,name,counts)
            accepted[name]=dict(lead=signature,independent=digest(HERE/name),
                                keys=len(lead),fields=dict(counts),scalars=sum(counts.values()))
        save('Agreement.json',dict(**context,match=accepted))
    elif sys.argv[1:]==['describe']:
        summary={k:inspect_summary(*k.split('|'),own['Accounts.json'],own['Fixed.json'],own['Diagnostics.json'])
                 for k in own['Signals.json']}
        extra=check_starts(own['Accounts.json'],own['Signals.json'])
        save('Postscore.json',dict(**context,decision=summary,**extra))
    else:
        raise ValueError('use describe or compare')

if __name__=='__main__':
    main()
