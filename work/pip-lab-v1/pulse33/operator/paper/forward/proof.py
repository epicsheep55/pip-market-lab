"""Reconcile two independent offline reviews against stored observations. No network."""
from pathlib import Path
from decimal import Decimal
import runpy,json,sys
HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[2]
S=runpy.run_path(str(HERE/'score.py'))
R=S['R']
need=R['need']
cash=runpy.run_path(str(PULSE/'costs/forward/check.py'))
news=runpy.run_path(str(PULSE/'routing/forward/verify.py'))
def verify(observations):
    present={k:v for k,v in observations.items() if v}
    decisions=[]
    for slot in ('a1','b1','c1'):
        if slot not in present:continue
        event=news['verify'](R['encode'](present[slot]),slot)
        need(event['agrees']is True,'Opening selection disagreement')
        decisions.append(event)
    data=json.loads(R['encode'](present),parse_float=Decimal)
    external=cash['check'](data)
    local=S['score'](observations)
    need(not external['orders']and not external['actual_fills']and not external['capped_entries'],'Boundary')
    need(len(external['rows'])==len(local['rows'])==18,'Incomplete cash table')
    mapping={'entry_charge':'entry_fee_paid','idle_before_sale':'idle','net':'net',
             'gross_sale':'gross_sale','exit_charge':'sale_fee_paid','ending':'ending_cash'}
    counts={'dollar_fields':0,'rows':0,'exit_fee_conventions':0}
    actual={(x['interval'],x['role']):x for x in external['rows']}
    need(len(actual)==18,'Duplicate roles')
    for row in local['rows']:
        role=row['symbol']if row['group']=='fixed'else row['group']
        other=actual[(row['period'],role)]
        state={'priced':'priced','unpriced exit':'open'}.get(row['status'],'no_entry')
        need(other['status']==state and other['symbol']==row['symbol'],'Ledger identity')
        counts['rows']+=1
        for alt in row['model']:
            z=other['costs'][str(alt['per_side_bps'])]
            for src,dest in mapping.items():
                if src=='exit_charge' and state!='priced':
                    need(alt[src]is None and Decimal(z[dest])==0,'Missing exit charged')
                    counts['exit_fee_conventions']+=1
                else:
                    need(alt[src]==z[dest],'Dollar mismatch '+src)
                    counts['dollar_fields']+=1
    return dict(orders=0,research_only=True,selection_checks=decisions,observed_slots=sorted(present),
                counts=counts,case_statuses=external['counts'],no_unpriced_wealth=True,zero_charges_on_missing_sales=True)

def offline():
    m=runpy.run_path(str(HERE/'check.py'))
    checks=m['main']()
    cases={k:m['make'](k)for k in R['SLOTS']}
    first=verify(cases)
    del cases['c2']
    second=verify(cases)
    a=cases['b1']
    a['news_page']['news']=[]
    a.update(R['derive'](a))
    third=verify(cases)
    return dict(orders=0,research_only=True,synthetic=True,fixtures=checks,
                controls=[x['counts'] for x in (first,second,third)])
if __name__=='__main__':
    if sys.argv[1:]==['fixtures']:out=offline()
    elif sys.argv[1:]==['retained']:out=verify(S['packets']())
    else:raise SystemExit('Specify fixtures or retained for a local check')
    print(json.dumps(out,sort_keys=True,indent=2))
