"""Describe when earned, marked growth crossed fixed multiples and whether it held."""
from summary import rows, key, D, MAIN, RATES, ROOT, sha, check, json, dump, defaultdict

def milestones():
    pin = json.loads((ROOT/'Run.json').read_text('utf8'))['files']['Months.csv']['sha256']
    check(sha(ROOT/'Months.csv')==pin,'changed history')
    histories = defaultdict(list)
    for row in rows('Months.csv'):
        if row['span']=='Long' and row['mode']=='Keep' and row['policy'] in MAIN:
            histories[row['policy'],row['cost']].append(row)
    report = []
    for p in MAIN:
        for c in RATES:
            path = histories[p,c]
            check(len(path)==78,'calendar')
            for threshold in [80000,100000,120000,160000]:
                first = next((i for i,r in enumerate(path) if D(r['liquid'])>=threshold),None)
                below = [] if first is None else [i for i,r in enumerate(path) if i>first and D(r['liquid'])<threshold]
                held = below[-1]+1 if below else first
                row = path[first] if first is not None else {}
                report.append(dict(policy=p,cost=c,threshold=threshold,first_mark=row.get('month',''),
                    mark=row.get('liquid',''),realized_to_date=row.get('realized',''),
                    open_pnl=row.get('open_pnl',''),subsequent_months_below=len(below) if row else '',
                    first_held_through_end=path[held]['month'] if held is not None and held<len(path) else ''))
    dump('Milestones.csv',report)

if __name__=='__main__':
    milestones()
