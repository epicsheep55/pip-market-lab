"""A separate three-month contract duration disproof. Python 3.12."""
from pathlib import Path
import hashlib, json, csv

root = Path(__file__).resolve().parent
m = json.loads((root.parent / 'Model.json').read_text(encoding='utf-8-sig'))
data = {}
ledger = []
for churn in [m['churn_rate'], 0.]:
    months = []
    life = sum((1-churn)**age for age in range(3))
    fee = m['price']
    keep = 1-m['fee_rate']
    service = 40*m['fulfillment_hours']
    acquisition = 40*m['cac_hours']
    fixed = 40*m['fixed_hours']
    for i in range(16):
        active = sum((1-churn)**age for age in range(min(3,i+1)))
        assert active <= m['cap_active'] and m['new_per_month'] == 1
        received = 0 if i < m['lag_months'] else months[i-m['lag_months']]['earned']
        hours = (m['setup_hours'] if i == 0 else 0.) + m['fixed_hours'] + m['fulfillment_hours']*active + m['cac_hours']
        months.append(dict(churn=churn,month=i+1,active=active,earned=active*fee,
                           paid=received,cash=received*keep,hours=hours,net=received*keep-40*hours))
    ledger.extend(months)
    scale = m['cap_active']
    after_service = fee*keep - service
    ceiling = scale * max(0., after_service-acquisition/life) - fixed
    needed = ((4000 + acquisition + fixed)/life + service)/keep
    r = {k:round(sum(row[k] for row in months[:12]),2) for k in ('earned','paid','cash','hours','net')}
    r.update(steady_net=round(months[-1]['net'],2),
             steady_active=life, steady_hours=round(months[-1]['hours'],2),
             ideal_max_sustained_month=round(ceiling,2),
             signings_needed_to_fill=round(scale/life,5),
             fee_needed_at_1_signing=round(needed,4),
             margin_share_needed=round(needed/3500,6),
             target_months=sum(row['net']>=4000 for row in months[:12]),
             negative_months=sum(row['net']<0 for row in months[:12]))
    assert abs(life * after_service-acquisition-fixed - months[-1]['net'])<1e-7
    assert ceiling < 4000
    if not churn:
        assert ceiling == 3968
    data[str(churn)] = r
with (root/'Monthly.csv').open('w',encoding='utf-8',newline='') as f:
    out = csv.DictWriter(f,fieldnames=ledger[0])
    out.writeheader()
    for row in ledger:
        out.writerow({k:round(v,6) for k,v in row.items()})
data['sha256'] = {file:hashlib.sha256((root / file).read_bytes()).hexdigest()
                   for file in ['Plan.md','../Model.json','duration.py','Monthly.csv']}
(root/'Results.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
print(json.dumps(data,indent=2))
