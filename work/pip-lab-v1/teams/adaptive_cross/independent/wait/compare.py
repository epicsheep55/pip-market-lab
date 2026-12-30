"""Compare both cash-flow conventions and every lead month following the extension seal."""
import csv
import json
from decimal import Decimal as D
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from history import HOME, digest, require
from engine import obj


HERE=HOME/'wait'
LEAD=HOME.parent/'wait_for_growth'
own=json.loads((HERE/'Reconstruction.json').read_text())
their=json.loads((LEAD/'Run.json').read_text())
for source,files in [(HERE,own['files']),(LEAD,their['pins']),(HOME,own['plan']),
                     (LEAD,json.loads((LEAD/'Freeze.json').read_text())['hashes'])]:
    require(all(digest((source/name).read_bytes())==sha for name,sha in files.items()),'Evidence mismatch')


def get(path,name):
    result={}
    with (path/(name+'.csv')).open() as stream:
        for r in csv.DictReader(stream):
            key=(r['policy'],r['cost'])+((r['month'],) if name=='Months' else ())
            require(key not in result,'Duplicate row')
            result[key]=r
    return result


def compare(a,b,fields):
    require(a.keys()==b.keys(),'Key coverage')
    worst=D(0)
    for key,p in a.items():
        for k,j in fields.items():
            x,y=p[k],b[key][j]
            if x=='' or y=='' or k=='trigger':
                require(x==y,'Calendar or missing-data difference')
            else:
                delta=abs(D(x)-D(y))
                require(delta <= D('1E-9'), 'Value difference')
                worst=max(worst,delta)
    return {'rows':len(a),'checks':len(a)*len(fields),'max_difference':str(worst)}


accounts=get(HERE,'Accounts')
other=get(LEAD,'Accounts')
months=get(HERE,'Months')
rows=get(LEAD,'Months')
agreed=compare(accounts,other,{'amount':'level','gain_since':'after_trigger','trigger':'trigger',
    'waiting':'waiting','eligible':'eligible','full':'full_payments','streak':'longest_streak',
    'first12':'first12','paid':'paid','cash':'cash','max_drawdown':'max_drawdown'})
periods=compare(months,rows,{n:n for n in ('economic','liquid','change','paid','due','cash','basis',
    'realized','fees','buys','sales','closures','refused')})
anniversaries=[]
for k,a in accounts.items():
    if not a['trigger']:
        require(not other[k]['change_in_capital'] and D(a['paid'])==0,'Never reached trigger')
        continue
    level=D(a['amount'])
    require(abs(D(a['cash'])-level-D(other[k]['change_in_capital'])) < D('1E-9'),'Capital change')
    eligible=[months[q] for q in sorted(months) if q[:2]==k and q[2]>=a['trigger']]
    kept=0
    for m in range(12,len(eligible)):
        if all(D(q['due'])==4000 for q in eligible[m-12:m]):
            total=sum(D(q['due']) for q in eligible[:m])
            amount=D(eligible[m]['economic'])-total
            kept+=int(amount>=level)
            anniversaries.append(dict(policy=k[0],cost=k[1],first=eligible[m-12]['month'],
                anniversary=eligible[m]['month'],amount=str(amount),level=str(level),
                erosion=str(level-amount)))
    require(kept==int(other[k]['full_preserved_years']), 'Anniversary definition')
require(len(accounts)==20 and len(months)==1560 and not their['withheld'],'Coverage')
data=dict(lead=their['pins'],independent=own['files'],accounts=agreed,months=periods,
          anniversary_checks=anniversaries,script=digest((HERE/'compare.py').read_bytes()))
obj('wait/Agreement.json',data)
print(json.dumps(data,indent=2))
