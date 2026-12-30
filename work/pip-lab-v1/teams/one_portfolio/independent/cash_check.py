"""PIP-240. Post-restart reconciliation, independent of both portfolio engines."""
from collections import defaultdict
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal as D, getcontext, ROUND_DOWN
from pathlib import Path
import csv, io, json, sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from source import digest, load, require

getcontext().prec = 64
SEED, PAY, ZERO = D(40000), D(4000), D(0)
ONE = timedelta(days=1)
PINS = {
    '../Score.json': '490c70cb54591714e7699e06b7f1a757d528c1848621ee9733086a78dab30481',
    'Receipt.json': 'bd46354ff310828e62b2f9fad2bb82da2e3efd848b147e8365e96fb62b87f06b',
    '../rolling/Receipt.json': 'faca791635e8b1ea8eca528d5782ab7f2608c2f52c260623bed969139241b6eb',
    'rolling/Receipt.json': 'a8c817d27325ebeb8d9384ad3b8db430a8b6da4fe80ede1cbd12f2f3a4033813',
    '../Summary.json': 'd8ac91b1b79660bda438f01a9952a9323770be04a0fd00cefe559200d591f5a3',
    'Seal.json': 'f38d33981a1144ebcebd391d2ab17ca26e6f2ed860908728918cdd10da7c6af2',
}
KEY = ('span', 'policy', 'cost', 'mode')
TEXT = set(KEY) | {'month', 'phase', 'asset', 'date'}
ASSETS = ('SPY', 'BTC', 'ETH')

def checked(path, ref):
    data = path.read_bytes()
    require(digest(data) == ref, 'File changed ' + str(path))
    return data

def rows(path, ref):
    raw = checked(path, ref)
    return list(csv.DictReader(io.StringIO(raw.decode('ascii'))))

def identity(row):
    return tuple(row[n] for n in KEY)

def grouped(items):
    out = defaultdict(list)
    for item in items:
        out[identity(item)].append(item)
    return out

def unique(items, columns=KEY):
    out = {tuple(r[n] for n in columns):r for r in items}
    require(len(out) == len(items), 'Duplicate observation')
    return out

def money(x):
    return max(ZERO, x).quantize(D('.01'), rounding=ROUND_DOWN)

def same(x, y, note):
    require(abs(D(x) - D(y)) < D('1e-30'), note)

def compare(primary, independent, order):
    fields = KEY + ('month',) + (('phase','asset') if order else ())
    a, b = unique(primary, fields), unique(independent, fields)
    require(a.keys() == b.keys(), 'Different records')
    for k, record in a.items():
        require(record.keys() == b[k].keys(), 'Different columns')
        for c, v in record.items():
            if v != b[k][c]:
                require(c not in TEXT and D(v) == D(b[k][c]), f'{k} {c}')
    return len(a) * len(primary[0])

def context(prices):
    spy, coins = prices
    sessions = defaultdict(list)
    for d in sorted(spy):
        sessions[str(d)[:7]].append(d)
    def mark(a,d):
        if a != 'SPY':
            return coins[a][d][3]
        while d not in spy:
            d -= ONE
        return spy[d]
    return spy, coins, sessions, mark

def challenge(ms, os, positions, summary, market):
    spy, coins, sessions, mark = market
    key = identity(ms[0])
    _, policy, cost, mode = key
    orders = unique(os, ('month', 'phase', 'asset'))
    qty, basis = ({s:ZERO for s in ASSETS} for _ in (1,2))
    cash, paid, profit, fees, last = SEED, ZERO, ZERO, ZERO, SEED
    trail = [('start', SEED)]
    remaining, distributions = [], []
    sales, buys, closures = 0, 0, 0
    first = date.fromisoformat(ms[0]['month']+'-01')
    rate = dict(zip(ASSETS, map(D, ('.0005','.002','.002') if cost == 'Base' else ('.002','.005','.005'))))

    def charge(a, amount):
        return amount * rate[a] + int(a == 'SPY' and amount > 0)
    def equity(day):
        drawn = {a:qty[a]*mark(a, day) for a in ASSETS}
        marked = cash + sum(drawn.values())
        return marked, marked - sum(charge(a, v) for a, v in drawn.items())

    for i, item in enumerate(ms):
        m = item['month']
        begin = date.fromisoformat(m+'-01')
        require((begin.year-first.year)*12+begin.month-first.month == i, 'Date order')
        end = begin.replace(day=monthrange(begin.year, begin.month)[1])
        start_session, purchase, close = sessions[m][0], sessions[m][4 if i else 0], sessions[m][-1]
        prior = begin - ONE
        expected_gate = int(all(mark(a, prior) > mark(a, prior.replace(day=1)-ONE) for a in ASSETS))
        require(expected_gate == int(item['gate']), 'Signal calendar')
        opening, after_costs = equity(prior)
        same(item['prior_gross'], opening, 'Carried gross')
        same(last, after_costs + paid, 'Prior payment counted twice')
        reserve = money(min(PAY, after_costs - SEED)) if mode == 'Draw' and i else ZERO
        same(reserve, item['reserve'], 'Reservation')
        monthly = [0,0,0]
        for phase in ('Sell','Buy','End'):
            if phase == 'Buy' and i:
                eligible = money(min(reserve, cash, profit - paid, equity(purchase-ONE)[1] - SEED))
                same(eligible, ms[i-1]['due'], 'Cash, prior profits or mark unavailable')
                cash -= eligible
                paid += eligible
                if eligible:
                    require(equity(purchase-ONE)[1] >= SEED and paid <= profit, 'Principal at release')
                    distributions.append((ms[i-1]['month'], str(purchase), eligible))
            for a in ASSETS:
                row = orders.pop((m, phase, a), None)
                if not row:
                    continue
                day = start_session if phase == 'Sell' else purchase
                if phase == 'End':
                    require(i+1 == len(ms), 'Premature close')
                    day = close if a == 'SPY' else end
                actual = day + ONE if a != 'SPY' and phase != 'End' else day
                require(str(actual) == row['date'], 'Order clock')
                price = spy[day] if a == 'SPY' else coins[a][actual][3 if phase == 'End' else 0]
                units = D(row['units'])
                require(units > 0 and units % D('1e-8') == 0, 'Invalid units')
                amount = price * units
                fee = charge(a, amount)
                same(amount, row['amount'], 'Wrong price')
                same(fee, row['fee'], 'Wrong fee')
                if a != 'SPY':
                    require(amount >= 5 and units * 100 <= coins[a][day-ONE][4], 'Coin constraints')
                fees += fee
                if phase == 'Buy':
                    spent = amount + fee
                    same(spent, row['basis'], 'Purchase basis')
                    same(0, row['pnl'], 'Purchase gain')
                    qty[a] += units
                    basis[a] += spent
                    cash -= spent
                    monthly[0] += 1
                else:
                    require(qty[a] >= units and amount > fee, 'Unsupported sale')
                    released = basis[a] if qty[a] == units else basis[a] * units / qty[a]
                    same(released, row['basis'], 'Released basis')
                    gain = amount - fee - released
                    same(gain, row['pnl'], 'Sale gain')
                    profit += gain
                    qty[a] -= units
                    basis[a] -= released
                    cash += amount - fee
                    monthly[1] += 1
                    monthly[2] += int(qty[a] == 0)
                require(cash >= 0, 'Overdraft')
            # There is no debit between the first-session sales and fifth-session payment.
        if i+1 == len(ms):
            require(not any(qty.values()) and not any(basis.values()), 'Terminal exposure')
            released = money(min(PAY, cash-SEED)) if mode == 'Draw' else ZERO
            same(released, item['due'], 'Undated final cash')
            cash -= released
            paid += released
            if released:
                require(cash >= SEED, 'Terminal principal')
                distributions.append((m, 'after settlement', released))
        if positions is not None:
            pos = positions[key+(m,)]
            for a in ASSETS:
                same(qty[a], pos[a.lower()+'_units'], 'Position size')
                same(basis[a], pos[a.lower()+'_basis'], 'Position basis')
                same(qty[a]*mark(a,end), pos[a.lower()], 'Position mark')
        gross, liquid = equity(end)
        economic = liquid + paid
        expected = dict(cash=cash, paid=paid, fees=fees, realized=profit, gross=gross,
                        liquid=liquid, economic=economic, change=economic-last,
                        open_cost=sum(basis.values()), buys=monthly[0], sales=monthly[1],
                        closures=monthly[2], refused=0)
        for n, amt in expected.items():
            same(amt, item[n], 'Ledger '+n)
        same(cash + paid + sum(basis.values()), SEED + profit, 'Basis identity')
        buys += monthly[0]
        sales += monthly[1]
        closures += monthly[2]
        trail.append((m, economic))
        remaining.append((m, liquid))
        last = economic
    require(not orders, 'Unmatched orders')
    same(sum(x[2] for x in distributions), paid, 'Release sum')
    same(last-SEED, profit, 'Final profit')
    # All earlier/later pairs let us test both percentage and dollar declines independently.
    drops = [(x, y, (high-low)/high, high-low) for j,(y,low) in enumerate(trail)
             for x,high in trail[:j] if low < high]
    p, t, fall, _ = max(drops, key=lambda q:q[2], default=('','',ZERO,ZERO))
    loss = max((r[3] for r in drops), default=ZERO)
    full = sum(v == PAY for _,_,v in distributions)
    if summary:
        require((p,t) == (summary['drawdown_peak_month'],summary['drawdown_trough_month']), 'Drawdown dates')
        checks = dict(drawdown=fall, max_dollar_decline=loss, cash=cash, paid=paid, full=full, net=profit,
                      fees=fees, buys=buys, sales=sales, closures=closures, positive=len(distributions),
                      economic=last, mean=profit/len(ms), released_per_month=paid/len(ms))
        for n,v in checks.items():
            same(v, summary[n], 'Aggregate '+n)
    dated = [amt for _,when,amt in distributions if when != 'after settlement']
    low_month, low_balance = min(remaining, key=lambda r:r[1])
    return dict(zip(KEY,key), months=len(ms), net=profit, cash=cash, paid=paid, full=full,
                dated_full=dated.count(PAY), dated_paid=sum(dated), terminal_undated=paid-sum(dated),
                payment_months=len(distributions), below_initial=sum(v<SEED for _,v in remaining),
                lowest_month=low_month, lowest_liquid=low_balance, economic_drawdown=fall,
                peak_month=p, trough_month=t, max_dollar_decline=loss, fees=fees, closures=closures)

def record(file, data, save):
    dest = HERE / file
    if save and not dest.exists():
        with dest.open('xb') as f:
            f.write(data)
    require(dest.read_bytes() == data, 'Changed verification '+file)
    return digest(data)

def run(save):
    refs = {f:json.loads(checked(HERE/f, h)) for f,h in PINS.items()}
    checked(HERE/'source.py', refs['Seal.json']['inputs']['source.py'])
    market = context(load(refs['Receipt.json']['equity']))
    summary = unique(rows(HERE.parent/'Summary.csv', refs['../Summary.json']['files']['Summary.csv']))
    positions = unique(rows(HERE.parent/'Position.csv', refs['../Score.json']['files']['Position.csv']), KEY+('month',))
    require(len(summary)==252 and len(positions)==6384, 'Original count')
    impact = unique(rows(HERE/'rolling/Impact.csv', refs['rolling/Receipt.json']['outputs']['Impact.csv']),
                    ('start','policy','cost','mode'))
    results = []
    proof = dict(receipts=PINS, code=digest(Path(__file__).read_bytes()), checks={})
    originals = {}
    for folder, a, b, cols, expected in [('', '../Score.json', 'Receipt.json', 'results', 252),
             ('rolling/', '../rolling/Receipt.json', 'rolling/Receipt.json', 'outputs', 804)]:
        accounts, status = [], {}
        for filename in ['Months.csv','Orders.csv']:
            primary = rows(HERE.parent/folder/filename, refs[a]['files'][filename])
            review = rows(HERE/folder/filename, refs[b][cols][filename])
            count = compare(primary, review, filename == 'Orders.csv')
            status[filename] = {'rows':len(primary), 'exact_numeric_or_text_fields':count}
            accounts.append(grouped(review))
        months, orders = accounts
        require(len(months)==expected and set(orders)<=set(months), 'Coverage')
        january = 0
        ordered = []
        for key, stream in months.items():
            report = challenge(stream, orders[key], None if folder else positions,
                               None if folder else summary[key], market)
            results.append(report)
            ordered.append(report)
            if not folder:
                originals[key] = stream
                continue
            ref = impact.pop(key)
            same(ref['fresh_net'], report['net'], 'Fresh gain')
            same(ref['cash'], report['cash'], 'Fresh cash')
            same(ref['paid'], report['paid'], 'Fresh payment')
            same(ref['fees'], report['fees'], 'Fresh cost')
            same(ref['full_months'], report['full'], 'Fresh full releases')
            path = originals[('Long',) + key[1:]]
            j = next(j for j,r in enumerate(path) if r['month']==key[0])
            require(len(stream)==12 and path[j+11]['month']==stream[-1]['month']==ref['last'], 'Interval')
            if key[2] == 'Base':
                initial = D(path[j-1]['economic']) if j else SEED
                change = D(path[j+11]['economic']) - initial
                same(ref['continuing_start'], initial, 'Carried opening')
                same(ref['continuing_net'], change, 'Carried gain')
                same(ref['continuing_meets'], int(change>=PAY*12), 'Carried goal')
            if key[0].endswith('-01'):
                january += 1
                require([dict(r,span=r['span'][:4]) for r in stream] == originals[(key[0][:4],)+key[1:]], 'January')
        if folder:
            require(january==72 and not impact, 'Missing January challenge')
            status['january_matches'] = january
        status.update(accounts=len(ordered), full=sum(r['full'] for r in ordered),
                      paid_events=sum(r['payment_months'] for r in ordered))
        proof['checks']['fresh' if folder else 'original'] = status
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=list(results[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(results)
    proof['details'] = record('Verified.csv', stream.getvalue().encode('ascii'), save)
    raw = (json.dumps(proof, sort_keys=True, indent=2)+'\n').encode('ascii')
    print(record('Verified.json',raw,save), proof['checks'])

if __name__ == '__main__':
    require(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode and
            sys.flags.isolated and sys.flags.no_site, 'Python 3.12 -I -B -S')
    require(sys.argv[1:] in (['save'],['check']), 'Use save or check')
    run(sys.argv[1]=='save')
