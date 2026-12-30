"""Verify that the new independent calculation nests the prior no-inflow histories."""
from rebuild import BASE,HERE,D,digest,csv,json
import collections

sources = {
    '2016-01':'multi_asset/results/Accounts.csv',
    '2017-01':'adaptive_panel/Accounts.csv',
    '2021-01':'adaptive_panel/Late.csv',
}

def read(path):
    with path.open(encoding='ascii',newline='') as f:
        return list(csv.DictReader(f))

if __name__=='__main__':
    fields = {'final_cash':'cash','gain':'net','fees':'fees','sales':'sales','buys':'buys',
              'closures':'closures','loss_months':'loss_months','allocated':'paid'}
    prior = {(k,row['strategy'],row['cost']):row for k,v in sources.items()
             for row in read(BASE/v) if row['mode']=='retain' and row['start']==k}
    maxerror = collections.defaultdict(int)
    checked = collections.Counter()
    skipped = collections.Counter()
    for row in read(HERE/'Rebuilt.csv'):
        if row['contribution']!='0' or row['mode']!='retain':
            continue
        key = row['start'],row['strategy'],row['cost']
        if key not in prior:
            skipped[key[1]] += 1
            continue
        for name, ref in fields.items():
            maxerror[name] = max(maxerror[name],abs(D(row[name]) - D(prior[key][ref])))
        checked[key[0]]+=1
    result = dict(checked=checked,skipped=skipped,errors_max=maxerror,
                  inputs={v:digest(BASE/v) for v in sources.values()},
                  checker=digest(HERE/'baseline.py'), rebuild=digest(HERE/'Rebuilt.csv'))
    print(json.dumps(result,default=str))
    (HERE/'Baseline.json').write_text(json.dumps(result,indent=2,default=str)+'\n',encoding='ascii')
    assert min(checked.values())>=8 and all(v<D('0.00001') for v in maxerror.values())
