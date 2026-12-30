"""PIP-240 timing diagnosis. Reconcile independently generated paths first."""
from pathlib import Path
import csv, io, json, sys
from collections import defaultdict
from itertools import groupby, product
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agreement import SCORE, OTHER, REVIEW
from inputs import HERE, sha, check, read
from model import D, Z, CAP, DUE, MODES, COSTS, M_HEADER, O_HEADER
from roll import FOLDER, store, deps
from study import encode
from summary import key, near

PRIMARY = 'faca791635e8b1ea8eca528d5782ab7f2608c2f52c260623bed969139241b6eb'
SECOND = 'a8c817d27325ebeb8d9384ad3b8db430a8b6da4fe80ede1cbd12f2f3a4033813'
CALENDAR = 'dd2c4c1022860d6046bc420bc90423ab29da354578c89f3270167d08c15f9a3e'
SUMMARY = 'd8ac91b1b79660bda438f01a9952a9323770be04a0fd00cefe559200d591f5a3'
PRIMARY_POLICIES = ('Gate','Mix','Index')
ANNUAL = DUE * 12

def get(folder, name, pin):
    return json.loads(read(folder/name, pin))

def table(folder, name, pin):
    reader = csv.DictReader(io.StringIO(read(folder/name, pin).decode('ascii')), strict=True)
    rows = list(reader)
    check(all(len(r)==len(reader.fieldnames) and None not in r and None not in r.values() for r in rows), name)
    return rows

def write(rows):
    out = io.StringIO()
    w = csv.DictWriter(out, list(rows[0]), lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return out.getvalue().encode('ascii')

def index(rows, fields):
    lookup = {tuple(r[f] for f in fields): r for r in rows}
    check(len(lookup)==len(rows), 'duplicate key')
    return lookup

def books(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    return groups

def same(a, b, fields):
    fields = tuple(fields)
    check(len(fields)>0, 'empty comparison')
    for f in fields:
        x, y = str(a[f]), str(b[f])
        check(x==y or (x and y and near(x, y)), f'difference {f} {x} {y}')
    return len(fields)

def check_data(rows, other, original, header, count_key):
    check(list(rows[0])==header==list(other[0]), 'schema')
    locked = set('gate buys sales closures refused units date asset phase span policy cost mode month'.split())
    ref = index(other, header[:count_key])
    lead = index(rows, header[:count_key])
    check(lead.keys()==ref.keys(), 'case set')
    maximum = Z
    for k, row in lead.items():
        for name in header:
            x, y = row[name], ref[k][name]
            if name in locked:
                check((D(x)==D(y) if name=='units' else x==y), f'discrete difference {k} {name}')
            else:
                gap = abs(D(x)-D(y))
                maximum = max(maximum, gap)
                check(gap<=D('0.00000001'), f'value difference {k} {name} {gap}')
    jan = [dict(r, span=r['span']+'-01') for r in original if r['policy'] in PRIMARY_POLICIES and r['span'].isdigit()]
    subset = [r for r in rows if r['span'].endswith('-01')]
    check(len(books(jan))==72 and index(jan,header[:count_key])==index(subset,header[:count_key]), 'original January')
    return dict(matched_rows=len(rows),matched_fields=len(rows)*len(header),max_dollar_difference=str(maximum),
                jan_cases=72,jan_rows=len(jan),jan_fields=len(jan)*len(header),differences=0)

def drawdown(rows):
    high = CAP
    peak = 'start'
    decline = dollars = Z
    left = right = ''
    prev = CAP
    for m in rows:
        now = D(m['economic'])
        check(near(now, prev+D(m['change'])) and near(now,D(m['liquid'])+D(m['paid'])), 'monthly change')
        prev = now
        if now>high: high, peak = now, m['month']
        dollars = max(dollars, high-now)
        if 1-now/high>decline:
            decline, left, right = 1-now/high, peak, m['month']
    return dict(drawdown=decline,drawdown_peak_month=left,drawdown_trough_month=right,max_dollar_decline=dollars)

def compare_windows(k, ms, continuous):
    start, policy, cost, mode = k
    i = next(i for i,x in enumerate(continuous) if x['month']==start)
    window = continuous[i:i+12]
    check(len(ms)==len(window)==12 and [m['month'] for m in ms]==[m['month'] for m in window], 'matching months')
    end = ms[-1]
    prior = continuous[i-1] if i else dict(economic=CAP,liquid=CAP,paid=Z,realized=Z)
    old = window[-1]
    opening = D(prior['economic'])
    earned = sum(D(m['due']) for m in window)
    dated = sum(D(m['due']) for m in continuous[max(i-1,0):i+11])
    unknown = D(old['due']) if i+12==len(continuous) else Z
    change = D(old['economic'])-opening
    fresh = D(end['economic'])-CAP
    paid = D(end['paid'])
    check(near(change,sum(D(m['change']) for m in window)), 'continuous gain')
    check(near(dated+unknown,D(old['paid'])-D(prior['paid'])), 'release timing')
    check(near(fresh, D(end['realized'])) and near(fresh,D(end['cash'])+paid-CAP), 'fresh after liquidation')
    check(paid==sum(D(m['due']) for m in ms) and (mode=='Draw' or not paid), 'fresh payments')
    check(D(end['open_cost'])==0 and D(end['cash'])>=0 and near(end['cash'], end['liquid']), 'all holdings sold')
    pre = Z
    for m in ms:
        check(D(m['prior_gross'])>0 and D(m['cash'])>=0 and D(m['open_cost'])>=0, 'no borrowing')
        check(near(D(m['cash'])+D(m['open_cost'])+D(m['paid'])-CAP,D(m['realized'])), 'cost basis')
        check(Z<=D(m['due'])<=DUE and D(m['paid'])==pre+(D(m['due']) if m==end else Z), 'payout sequence')
        pre += D(m['due'])
    row = dict(start=start,policy=policy,cost=cost,mode=mode,last=end['month'],fresh_net=fresh,initial=CAP,
               meets=int(fresh>=ANNUAL),paid=paid,cash=D(end['cash']),full_months=sum(D(m['due'])==DUE for m in ms),
               fees=D(end['fees']),continuing_start=opening,continuing_net=change,continuing_meets=int(change>=ANNUAL),
               continuing_liquid_start=D(prior['liquid']),continuing_paid_before=D(prior['paid']),
               continuing_liquid_end=D(old['liquid']),continuing_recognized=D(old['realized'])-D(prior['realized']),
               continuing_earned=earned,continuing_dated_release=dated,continuing_settled_unknown=unknown,
               fresh_dated_release=paid-D(end['due']),fresh_settled_unknown=D(end['due']),
               fresh_growth_months=sum(D(m['change'])>=DUE for m in ms),fresh_losses=sum(D(m['change'])<0 for m in ms),
               fresh_below_principal=sum(D(m['liquid'])<CAP for m in ms),closures=sum(int(m['closures']) for m in ms),
               refused=sum(int(m['refused']) for m in ms),**drawdown(ms))
    check(near(row['continuing_net'],row['continuing_liquid_end']+dated+unknown-row['continuing_liquid_start']), 'cash total')
    return row

def totals(rows):
    values = []
    for p,c,m in product(PRIMARY_POLICIES,COSTS,MODES):
        full = [r for r in rows if (r['policy'],r['cost'],r['mode'])==(p,c,m)]
        check(len(full)==67, '67 windows per alternative')
        ordered = sorted(full, key=lambda r:r['fresh_net'])
        top, middle, low = ordered[-1], ordered[33], ordered[0]
        peakpaid = max(full,key=lambda r:r['paid'])
        values.append(dict(policy=p,cost=c,mode=m,windows=len(full),fresh_hits=sum(r['meets'] for r in full),
            continuing_hits=sum(r['continuing_meets'] for r in full),
            fresh_losses=sum(r['fresh_net']<0 for r in full),fresh_worst_start=low['start'],fresh_worst=low['fresh_net'],
            fresh_median=middle['fresh_net'],fresh_best_start=top['start'],fresh_best=top['fresh_net'],
            max_full_payments=max(r['full_months'] for r in full),all_twelve_paid=sum(r['full_months']==12 for r in full),
            max_paid=peakpaid['paid'],max_paid_start=peakpaid['start'] if m=='Draw' else '',
            remaining_at_max_paid=peakpaid['cash'] if m=='Draw' else '',min_remaining=min(r['cash'] for r in full),
            below_principal=sum(r['cash']<CAP for r in full),worst_drawdown=max(r['drawdown'] for r in full),
            jointly_hit=sum(r['meets'] and r['continuing_meets'] for r in full),
            starting_january_hits=sum(r['meets'] for r in full if r['start'].endswith('-01'))))
    return values

def main():
    raw = get(FOLDER,'Receipt.json',PRIMARY)
    alt = get(REVIEW/'rolling','Receipt.json',SECOND)
    orig = get(HERE,'Score.json',SCORE)
    get(REVIEW,'Receipt.json',OTHER)
    check(get(FOLDER,'Seal.json',raw['seal'])['deps']==deps(), 'primary protocol')
    independent = get(REVIEW/'rolling','Seal.json',alt['fresh_seal'])
    check(independent['method']==sha(read(HERE/'Followup.md')) and independent['original']==OTHER, 'reviewer protocol')
    check(independent['fresh_script']==sha(read(REVIEW/'rolling'/'fresh.py')), 'reviewer code')
    check(raw['source']==orig['source'] and not alt['errors'] and raw['scenarios']==alt['cases']==804, 'same study')
    check(raw['months']==alt['months']==9648 and raw['orders']==alt['orders']==19055 and alt['matched_january']==72, 'complete')
    result = dict(primary=PRIMARY,independent=SECOND,calendar=CALENDAR,script=sha(read(HERE/'compare_roll.py')),
                  original=SCORE,scenarios=804,windows_each=67)
    for f,h,n in [('Months.csv',M_HEADER,5),('Orders.csv',O_HEADER,7)]:
        a,b,c = table(FOLDER,f,raw['files'][f]),table(REVIEW/'rolling',f,alt['outputs'][f]),table(HERE,f,orig['files'][f])
        check(len(a)==raw['months' if n==5 else 'orders'], 'file length')
        result[f] = check_data(a,b,c,h,n)
        if n==5: paths, earlier = books(a),books(c)
    check(len(paths)==804 and len(earlier)==252, 'book coverage')
    cal = get(REVIEW,'Calendar.json',CALENDAR)
    impacts = index(table(REVIEW/'rolling','Impact.csv',alt['outputs']['Impact.csv']), ['start','policy','cost','mode'])
    prior = index(table(REVIEW,'Rolling.csv',cal['rolling']), ['start','policy','mode'])
    checked = old_fields = 0
    results = []
    for k, ms in paths.items():
        r = compare_windows(k,ms,earlier[('Long',*k[1:])])
        target = impacts.pop(k)
        checked += same(r,target,[f for f,v in target.items() if v!=''])
        if k[2]=='Base':
            old = prior.pop((k[0],k[1],k[3]))
            ref = dict(policy=k[1],mode=k[3],start=k[0],last=r['last'],opening=r['continuing_start'],
                       growth=r['continuing_net'],recognized=r['continuing_recognized'],earned=r['continuing_earned'],
                       dated_release=r['continuing_dated_release'],settled_unknown=r['continuing_settled_unknown'],full=r['continuing_meets'])
            old_fields += same(ref, old, list(old))
        results.append(r)
    check(not impacts and not prior and len(results)==804 and old_fields==402*11, 'impact coverage')
    result.update(impact_fields=checked,earlier_continuous_fields=old_fields,
                  fields=sum(result[f]['matched_fields'] for f in ('Months.csv','Orders.csv')),
                  files={f:store(f,write(rows)) for f,rows in [('Comparison.csv',results),('Totals.csv',totals(results))]})
    print('Annual starts',store('Agreement.json',encode(result)),result['fields'],'matching fresh fields')

if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, 'Python 3.12 -I -B -S')
    main()
