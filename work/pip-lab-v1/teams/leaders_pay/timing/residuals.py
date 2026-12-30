"""Post-result diagnostic of tiny remaining shares against the fixed exit costs."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import json
from check import tag, COSTS, OUT, fmt
from journal import D, ONE, ZERO, FLOOR, HERE, LEAD, SCHEDULE, PINS, defaultdict, export, history, read_csv, near, require, hash_file


def residuals():
    sealed = json.loads((HERE/'Seal.json').read_bytes())
    PINS[SCHEDULE] = sealed['teams/company_only/results/Signals.csv']
    PINS[HERE/'Plan.md'] = sealed['teams/leaders_pay/timing/Plan.md']
    recorded = json.loads((HERE/'Receipt.json').read_bytes())
    for path,h in recorded['inputs'].items():
        require(hash_file(OUT/path)==h,'raw journals')
    for path,h in recorded['outputs'].items():
        require(hash_file(HERE/path)==h,'verified files')
    calendar, prices, _ = history()
    fills = defaultdict(list)
    for r in read_csv(OUT/'Orders.csv'):
        fills[tag(r),r['filled'][:7]].append(r)
    statements = defaultdict(list)
    for m in read_csv(OUT/'Months.csv'):
        statements[tag(m)].append(m)
    negative, low_days = [], []
    for key, data in statements.items():
        holdings = defaultdict(D)
        scale = ONE
        for row in data:
            month = row['month']
            if key.scenario=='gap' and int(row['active']):
                scale = D('0.90')
            for trade in fills[key,month]:
                symbol = trade['ticker']
                if int(trade['closed']):
                    del holdings[symbol]
                elif trade['side']=='buy':
                    holdings[symbol] += D(trade['units'])
                else:
                    holdings[symbol] -= D(trade['units'])
            if D(row['protected']) != FLOOR:
                continue
            days = calendar[month]
            positions = {s:q*scale*prices[days[-1]][s] for s,q in holdings.items()}
            value = sum(positions.values(),ZERO)
            cost = len(positions) + value*COSTS[key.cost]
            near(value,row['open_gross'],'end positions')
            near(cost,row['exit_fee'],'remaining fees')
            if cost>value:
                negative.append(dict(**key._asdict(),month=month,open_count=len(positions),
                                    gross=str(value),exit_fee=str(cost),free=row['free'],minimum=row['daily_min']))
            if D(row['daily_min']) < FLOOR:
                require(not fills[key,month] and cost>value,
                        'daily deficit outside a month with unchanged holdings')
                marks = {}
                for day in days:
                    gross = sum((q*scale*prices[day][s] for s,q in holdings.items()),ZERO)
                    free = D(row['free']) + (D(row['paid']) if day < row['bill_date'] else ZERO)
                    total = FLOOR + free + gross*(ONE-COSTS[key.cost])-len(positions)
                    marks[day] = total
                    if total < FLOOR:
                        low_days.append(dict(**key._asdict(),date=day,total=str(total),deficit=str(FLOOR-total)))
                near(min(marks.values()),row['daily_min'],'deficit date check')
    return dict(tiny_months=len(negative),tiny_cases=len({tag(r) for r in negative}),tiny_hash=export('Residuals.csv',negative),
                sub_floor_days=len(low_days),sub_floor_cases=len({tag(r) for r in low_days}),
                worst=min(low_days,key=lambda r:D(r['total'])),sub_floor_hash=export('Subfloor.csv',low_days),
                code=hash_file(HERE/'residuals.py'),adapter=hash_file(HERE/'verify.py'),
                pricing=hash_file(HERE/'Pricing.csv'),receipt=hash_file(HERE/'Receipt.json'))


if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
            sys.dont_write_bytecode,'Python 3.12 -B -I -S')
    result = residuals()
    print(result)
    print(export('ResidualCheck.json',result))
