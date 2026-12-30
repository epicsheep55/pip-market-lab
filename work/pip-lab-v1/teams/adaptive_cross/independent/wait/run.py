"""Post-result sensitivity. No re-selection or new information."""
import json
import sys
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from history import HOME, digest, load, require
from engine import PRINCIPAL, expected_hashes, make_targets, table, obj
from ledger import INITIAL, GOAL, ZERO, replay
from replay import waiting


def freeze():
    return expected_hashes() | {f:digest((HOME/f).read_bytes()) for f in
                                ('wait/run.py','wait/replay.py','../wait_for_growth/Plan.md')}


def calculate():
    require(json.loads((HOME/'wait/Seal.json').read_text())['files']==freeze(),'Design revised')
    market,pins=load()
    require(json.loads((HOME/'Reconstruction.json').read_text())['source']==pins,'Source revised')
    accounts,all_months=[],[]
    for cost in ('Base','Stress'):
        menu,_=make_targets(market,cost)
        for p in PRINCIPAL:
            monthly,book,n,level=waiting(market,menu[p],cost=='Stress')
            kept,_=replay(market,menu[p],0,78,cost=='Stress',False)
            when=next((j for j,r in enumerate(kept) if r['economic']>=2*INITIAL),None)
            require(when==n and (n is None or level==kept[n]['economic']),'Wrong trigger')
            count=78 if n is None else n
            require(all(kept[j]['economic']==monthly[j]['economic'] and not monthly[j]['due']
                        for j in range(count)), 'Pre-trigger divergence')
            active=monthly[count:]
            due=[r['due'] for r in active]
            require(sum(due)==book['paid'],'Payment outside eligible months')
            full=[d==GOAL for d in due]
            longest=max((sum(g) for is_full,g in groupby(full) if is_full),default=0)
            # Compare the mark after subtracting all attributed installments through each anniversary.
            consecutive=preserved=0
            for j in range(len(full)-11):
                if all(full[j:j+12]):
                    consecutive+=1
                    if active[j+11]['economic']-sum(due[:j+12])>=level:
                        preserved+=1
            key=dict(policy=p,cost=cost)
            rec=dict(**key,trigger=monthly[n]['month'] if n is not None else '',
                     amount=level if level is not None else '',waiting=count,eligible=len(active),
                     full=book['full_payments'],streak=longest,first12=sum(due[:12]) if len(due)>=12 else '',
                     first12_full=sum(full[:12]) if len(due)>=12 else '',paid=book['paid'],cash=book['cash'],
                     economic=book['economic'],gain_since=book['economic']-level if level is not None else '',
                     max_drawdown=book['max_drawdown'],below80=sum(r['liquid']<2*INITIAL for r in active),
                     paid_years=consecutive,preserved_years=preserved,zero=sum(d==0 for d in due))
            accounts.append(rec)
            all_months.extend(key|r for r in monthly)
    require(len(accounts)==20 and len(all_months)==1560,'Coverage')
    files={k:table('wait/'+k,v) for k,v in [('Accounts.csv',accounts),('Months.csv',all_months)]}
    obj('wait/Reconstruction.json',dict(files=files,plan=freeze(),accounts=len(accounts),months=len(all_months)))
    print('Completed',len(accounts),'paths and',len(all_months),'monthly checks.')


if __name__=='__main__':
    if sys.argv[1:]==['--seal']:
        obj('wait/Seal.json',dict(files=freeze(),utc=datetime.now(timezone.utc).isoformat()))
    else:
        calculate()
