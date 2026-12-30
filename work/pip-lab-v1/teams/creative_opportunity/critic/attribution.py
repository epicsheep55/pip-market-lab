from challenge import HERE, sha
import json
import csv
from pathlib import Path

root = HERE.parent
hashes = json.loads((root/'Receipt.json').read_bytes())['output']

def load(name):
    assert sha(root/name) == hashes[name]
    with (root/name).open(encoding='utf-8', newline='') as f:
        return [r for r in csv.DictReader(f) if r['window']=='full' and r.get('cost','standard')=='standard']

reviews, orders = load('Reviews.csv'), load('Orders.csv')
results = []
for market in ['majors','solana']:
    arms = {role:{r['review']:r for r in orders if r['arm']==role and r['group']==market} for role in ['laggard','peer']}
    for same in (True,False):
        ids = [r['review'] for r in reviews if r['group']==market and r['state']=='signal' and (r['laggard']==r['worst'])==same]
        eligible = [i for i in ids if all(arms[role][i]['net'] for role in arms)]
        net = [int(arms['laggard'][i]['net']) for i in eligible]
        gap = [int(arms['laggard'][i]['net'])-int(arms['peer'][i]['net']) for i in eligible]
        results.append(dict(market=market, same_as_daily_worst=same, starts=len(ids),
                            unmatched=len(ids)-len(eligible), laggard=sum(net), diff_to_peer=sum(gap),
                            less_best_laggard=sum(net)-max([0]+net)))
out=dict(plan_sha256=sha(HERE/'Attribution-plan.md'), receipt_sha256=sha(root/'Receipt.json'),
         code_sha256=sha(Path(__file__)), full_standard=results)
data=json.dumps(out,indent=2,sort_keys=True)+'\n'
path=HERE/'Overlap.json'
if path.exists():
    assert path.read_bytes() == data.encode()
else:
    path.write_bytes(data.encode())
print(data)
