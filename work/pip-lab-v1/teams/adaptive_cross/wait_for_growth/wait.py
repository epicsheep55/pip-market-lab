"""Post-result sensitivity, isolated from the original frozen calculations."""
import sys, json, csv
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from study import MAIN, RATES, CAPITAL, Book, ROOT, NAMES, sha, dump, record, check, load, D, utc
from ledger import MONTHLY

def run():
    first = json.loads((ROOT/'Run.json').read_text('utf8'))
    check(not first['withheld'] and first['files']['Targets.csv']['sha256']==sha(ROOT/'Targets.csv'),'original')
    pins = {p:sha(HERE/p) for p in ['Plan.md','wait.py','../Run.json','../Freeze.json']}
    stored = HERE/'Freeze.json'
    if not stored.exists():
        record(stored,dict(utc=utc(),hashes=pins))
    check(json.loads(stored.read_text('utf8'))['hashes']==pins,'changed waiting study')
    with (ROOT/'Targets.csv').open() as f:
        targets = {(r['policy'],r['cost'],r['month']):tuple(D(r[s]) for s in NAMES) for r in csv.DictReader(f)}
    calendar = load()
    accounts, history = [],[]
    for p in MAIN:
        for c in RATES:
            b = Book('Long',p,c,'Wait',calendar[0].start)
            trigger = None
            for i,m in enumerate(calendar):
                terminal = i==len(calendar)-1
                b.cycle(m,targets[p,c,m.id],terminal)
                if trigger is None and b.previous>=2*CAPITAL:
                    trigger = i
                    b.draw = True
                    if terminal:
                        b.rows[-1]['due'] = b.pay(MONTHLY,b.cash)
                        b.rows[-1].update(cash=b.cash,liquid=b.cash,paid=b.paid)
            outcome = b.finish()
            history.extend(b.rows)
            eligible = b.rows[trigger:] if trigger is not None else []
            full_streak = longest = 0
            for r in eligible:
                full_streak = full_streak+1 if r['due']==MONTHLY else 0
                longest = max(longest,full_streak)
            level = eligible[0]['economic'] if eligible else None
            # At a 12-month anniversary use the prior 12 releases, excluding that anniversary's own due.
            windows = [x for x in range(len(eligible)-12)
                       if sum(r['due'] for r in eligible[x:x+12])==12*MONTHLY
                       and eligible[x+12]['economic']-sum(r['due'] for r in eligible[:x+12])>=level]
            accounts.append(dict(policy=p,cost=c,trigger=eligible[0]['month'] if eligible else '',
                       level=level or '',waiting=len(b.rows)-len(eligible),eligible=len(eligible),
                       full_payments=outcome['full_payments'],longest_streak=longest,
                       first12=sum(r['due'] for r in eligible[:12]) if len(eligible)>=12 else '',
                       paid=b.paid,cash=b.cash,after_trigger=b.previous-level if eligible else '',
                       change_in_capital=b.cash-level if eligible else '',
                       full_preserved_years=len(windows),max_drawdown=b.dd))
    dump(HERE/'Accounts.csv',accounts)
    dump(HERE/'Months.csv',history)
    record(HERE/'Run.json',dict(utc=utc(),pins={f:sha(HERE/f) for f in ['Accounts.csv','Months.csv','Freeze.json']},
                               paths=len(accounts),months=len(history),withheld=0))

if __name__=='__main__':
    run()
