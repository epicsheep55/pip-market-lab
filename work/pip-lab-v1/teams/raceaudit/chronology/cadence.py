"""Derive the effect of a 100-close threshold on long holds. No dependence on tape prices."""
import json,math
from datetime import datetime
from pathlib import Path
here=Path(__file__).resolve().parent
prices=json.loads((here/'receipt.json').read_text())
result={}
for group in ['majors','solana']:
    for phase in ['validation','later']:
        p=prices['baskets'][group]['phase'][phase]
        start=datetime.fromisoformat(p['entry_hour'].replace('Z','+00:00'))
        end=datetime.fromisoformat(p['exit_hour'].replace('Z','+00:00'))
        width=int((end-start).total_seconds()/3600)+2
        final_decision=6*((width-98)//6)
        stops=math.ceil((99*102-final_decision)/96)
        result[f'{group}/{phase}']={'hours':width,'last_possible_decision_hour':final_decision,'max_without_stops':1+final_decision//102,'min_stops_among_first_99_to_reach_100':stops}
print(json.dumps(result,indent=2))
(here/'cadence.json').write_text(json.dumps(result,indent=2)+'\n')
