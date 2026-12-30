"""PIP-291. Post-result, direct balance check of every full VW base payout path."""
from decimal import Decimal as D
from statistics import median
from pathlib import Path
from datetime import datetime, timezone
import json,sys
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from rebuild import read, label, FIRST, START, PAY, digest


def receipts():
    return {name:digest((HERE/name).read_bytes()) for name in ['Plan.md','check.py','../Rebuilt.json']}


def test(data):
    successful = []
    for i in range(len(data)-185):
        cash = START * D(998) / D(1002)
        for j,g in enumerate(data[i:i+186]):
            if j == 126:
                saving = cash
            if j >= 126:
                if cash < START + PAY:
                    break
                cash -= PAY
                assert cash >= START
            cash *= (D(100)+g) * D('0.00999')
        else:
            successful.append((i,saving,cash))
    return successful


if sys.argv[1:] == ['seal']:
    with (HERE/'Seal.json').open('x',encoding='utf-8') as f:
        json.dump({'utc':datetime.now(timezone.utc).isoformat(),'hashes':receipts()},f,indent=2)
else:
    assert json.loads((HERE/'Seal.json').read_text())['hashes'] == receipts()
    prior = json.loads((HERE.parent/'Rebuilt.json').read_text())['cases']['VW/base/top']['spend_126']
    assert test([D(0)]*186) == []
    data,_ = read(sys.argv[1])
    paid = test([row[-1] for row in data['VW'].values()])
    assert len(paid) == prior['all_paid']
    spending_gain = [b+PAY*60-s for i,s,b in paid]
    withdrawn = [s-b for i,s,b in paid if b<s]
    assert abs(float(median(spending_gain))-prior['all_paid_median_during_spending_gain']) < 1e-5
    assert len(withdrawn) == prior['all_paid_below_savings']
    (i,s,b), = [(i,s,b) for i,s,b in paid if b < START]
    output = {
        'all_paid':len(paid), 'below_savings':len(withdrawn),
        'median_depletion_if_below_savings':float(median(withdrawn)),
        'during_spending_loss_count':sum(g<0 for g in spending_gain),
        'worst_during_spending_profit':float(min(spending_gain)),
        'unique_end_below_40000':{'launch':label(FIRST+i),'first_payment':label(FIRST+i+126),
           'last_payment':label(FIRST+i+185),'saved':float(s),'terminal':float(b),
           'end_shortfall':float(START-b),'spending_gain':float(b+60*PAY-s)},
        'utc':datetime.now(timezone.utc).isoformat()
    }
    with (HERE/'Result.json').open('x',encoding='utf-8') as f:
        json.dump(output,f,indent=2)
    print(json.dumps(output))
