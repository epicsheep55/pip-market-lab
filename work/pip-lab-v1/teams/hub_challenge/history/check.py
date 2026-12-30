"""Independent offline review of Pip Explore, PIP-242. Run with Python 3.12 -B -I -S."""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal as D, getcontext, ROUND_HALF_UP
from hashlib import sha256
from itertools import permutations
from pathlib import Path
import argparse
import csv
import io
import json
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
ROOT = LAB.parents[1]
CHART = LAB / 'teams/chart_data'
RELEASE = '474605eaba6f66fa2c5b8d67577e5a48b86127539a628f4361cc9413ff5337f4'
HELPERS = {
    'teams/profit_review/browser.cjs':'01b57e334502a1046f852298ede0f3d262d936a5a5242446e2b795883892f192',
    '../pip-next-lab/lab.cjs':'cd4ee2df7e5c80af545f7b1513cc48383056c3efd79cdccf5c07eae031fe4034',
}
MIXED = {254,251,240}
SOURCES = {
    254: ('teams/adaptive_cross',2020),
    256: ('adaptive_panel',2017),
    241: ('multi_asset/results',2016),
    257: ('teams/company_universe/results',2016),
    266: ('teams/global_rotation',2016),
    251: ('teams/growth_reserve',2020),
    240: ('teams/one_portfolio',2020)
}
MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
BASE = D(40000)
TARGET = D(4000)
getcontext().prec = 75
getcontext().rounding = ROUND_HALF_UP


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def loaded(path):
    return json.loads(path.read_bytes(), parse_float=D)


def eq(actual, expected, field):
    if actual != expected:
        raise AssertionError(f'{field} expected {ascii(expected)[:500]} received {ascii(actual)[:500]}')


def near(actual, expected, field, limit=D('1e-8')):
    if abs(actual - expected) > limit:
        raise AssertionError(f'{field} expected {expected} received {actual}')


def usd(value, digits=2, *, signed=False):
    sign = '−' if value < 0 else '+' if value > 0 and signed else ''
    return sign + '$' + f'{abs(value):,.{digits}f}'


def change(value):
    return usd(value,signed=True)


def calendar(start):
    return [f'{year}-{m:02d}' for year in range(start,2027) for m in range(1,13) if year < 2026 or m <= 6]


def label(date):
    return MONTHS[int(date[5:])-1] + ' ' + date[:4]


def authenticate():
    eq(digest(CHART/'Release.json'),RELEASE,'chart release')
    pins = loaded(CHART/'Release.json')['sha256']
    for name, pin in pins.items():
        eq(digest(CHART/name),pin,name)
    for name, pin in HELPERS.items():
        eq(digest(LAB/name),pin,name)
    evidence = loaded(CHART/'independent/Agreement.json')
    run = subprocess.run([sys.executable,'-B','-I','-S',str(CHART/'independent/verify.py')],
                         capture_output=True,timeout=150,check=True)
    eq(json.loads(run.stdout),evidence,'independent reproduction')
    eq(evidence['panel'],pins['Panel.json'],'independent panel')
    return evidence, pins


def original_data():
    """Use only uninterrupted standard/base accounts with no withdrawals."""
    pins = loaded(CHART/'independent/SourceHashes.json')
    tables = defaultdict(list)
    for sid,(folder,year) in SOURCES.items():
        files = {251:['Monthly','Runs'],240:['Months','Summary','Daily']}.get(sid,['Months','Accounts'])
        for index,name in enumerate(files):
            rel = f'{folder}/{name}.csv'
            raw = (LAB/rel).read_bytes()
            eq(sha256(raw).hexdigest(),pins[rel],rel)
            for r in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
                if sid in MIXED:
                    if (r['span'],r['cost'],r.get('mode','Keep')) != ('Long','Base','Keep'):
                        continue
                    key = r['policy'].lower()
                    if sid == 240:
                        key = {'index':'spy','gate':'timed'}.get(key,key)
                else:
                    if (r['cost'],r['mode']) != ('standard','retain'):
                        continue
                    if index and (r['start'] != f'{year}-01' or r['end'] != '2026-06'):
                        continue
                    key = r['strategy']
                tables[sid,key,index].append(r)
    return tables


@dataclass
class Account:
    name: str
    note: str
    values: list
    fees: D
    drop: D
    exits: int

    def __post_init__(self):
        self.n = len(self.values)
        self.gains = [b-a for a,b in zip([BASE]+self.values,self.values)]
        self.years = [sum(self.gains[i-11:i+1]) if i>=11 else None for i in range(self.n)]
        self.losses = sum(v<0 for v in self.gains)
        self.hits = sum(v>=TARGET for v in self.gains)
        self.annual_hits = sum(v is not None and v>=12*TARGET for v in self.years)
        self.avg = sum(self.gains)/self.n
        self.end = self.values[-1]
        self.peak = max(self.values)
        high,dd = BASE,D(0)
        for balance in self.values:
            high = max(high,balance)
            dd = max(dd,1-balance/high)
        self.monthly_dd = dd
        if dd > self.drop + D('1e-12'):
            raise AssertionError('Month-end loss exceeds daily decline')
        self.risk = [change(self.avg), f'{100*self.drop:.2f}%', change(min(self.gains)), change(max(self.gains)),
                     f'{self.hits} / {self.n}',f'{self.annual_hits} / {self.n-11}',usd(self.fees),f'{self.exits:,}']
        self.ytd = [change(sum(self.gains[i:i+12])) for i in range(0,self.n,12)]

    def trailing(self,i):
        if self.years[i] is None:
            missing = 11-i
            return ['Too early',f"{missing} more month{'s' if missing != 1 else ''} needed"]
        short = 12*TARGET-self.years[i]
        return [change(self.years[i]), 'Cleared $48,000' if short <= 0 else usd(short)+' short of $48k']


def account(tables, study, entry):
    sid,key = study['id'],entry['key']
    source = 240 if sid == 251 and key in ('mix','spy','cash') else sid
    eq(entry.get('source_id',sid),source,'control provenance')
    rows = tables[source,key,0]
    summary, = tables[source,key,1]
    eq([r['month'] for r in rows],study['dates'],f'{source}/{key} dates')
    mixed = source in MIXED
    balance = [D(r['liquid' if mixed else 'closing']) for r in rows]
    eq(entry['values'],balance,f'{sid}/{key} original values')
    fees = D(summary['fees'])
    if source == 240:
        daily, = tables[source,key,2]
        drop = D(daily['drawdown'])
        eq(D(daily['economic']),balance[-1],'daily settlement')
    else:
        drop = D(summary['max_drawdown' if source==254 else 'drawdown'])
    if source == 251:
        # All growth lots close at quarter-end. Split also closes one Core holding.
        exits = 3 if key=='hold' else 3*(len(rows)//3) + (key=='split')
        eq(int(summary['sales']),exits,'reserve full sales')
    else:
        exits = int(summary['closures'])
    eq([entry['fees'],entry['drop'],entry['closures']],[fees,drop,exits],f'{sid}/{key} measures')
    a = Account(entry['label'],entry['asset_note'],balance,fees,drop,exits)
    for i,r in enumerate(rows):
        eq(D(r['paid']),0,'no payout')
        eq(int(r.get('refused',r.get('blocked',0))),0,'no skipped trade')
        if mixed:
            eq(D(r['economic']),balance[i],'no paid amount added')
        else:
            eq(D(r['opening']),balance[i-1] if i else BASE,'retained opening')
        near(D(r['change' if mixed else 'net']),a.gains[i],'economic change')
    near(D(summary['final' if source==251 else 'cash']),a.end,'final cash')
    eq(D(summary['paid']),0,'total payout')
    if mixed:
        eq(D(rows[-1]['fees']),fees,'cumulative costs')
        if source != 251:
            eq(sum(int(r['closures']) for r in rows),exits,'summed exits')
    else:
        near(sum(D(r['fees']) for r in rows),fees,'summed costs')
        eq(sum(int(r['closures']) for r in rows),exits,'summed exits')
        eq(max(D(r['drawdown']) for r in rows),drop,'daily high to later low')
        eq([int(summary['loss_months']),int(summary['goal_months'])],[a.losses,a.hits],'monthly counts')
    return a


def check_embedded(doc,panel):
    raw, = re.findall(r'(?m)^\s*const dataset\s*=\s*(\{.*\});\s*$',doc)
    eq(json.loads(raw)['studies'],json.loads((CHART/'Panel.json').read_bytes())['studies'],'browser numbers and labels')
    embedded = json.loads(raw,parse_float=D)['studies']
    deltas = defaultdict(list)
    for g,h in zip(panel,embedded,strict=True):
        for a,b in zip(g['series'],h['series'],strict=True):
            for field in ('values','drop','fees','closures'):
                pairs = zip(a[field],b[field],strict=True) if field=='values' else [(a[field],b[field])]
                deltas[field].extend(abs(x-y) for x,y in pairs if x!=y)
    return {k:{'shortened':len(v),'largest_decimal_difference':str(max(v,default=0))} for k,v in deltas.items()}

def load_reference(doc):
    evidence,pins = authenticate()
    tables = original_data()
    panel = loaded(CHART/'Panel.json')['studies']
    decimal_gaps = check_embedded(doc,panel)
    eq(list(SOURCES),[s['id'] for s in panel],'studies')
    reference = {}
    for study in panel:
        sid = study['id']
        eq(study['initial'],BASE,'initial')
        eq(study['dates'],calendar(SOURCES[sid][1]),'calendar')
        accounts = {t['key']:account(tables,study,t) for t in study['series']}
        eq(len(accounts),len(study['series']),'distinct keys')
        reference[sid] = accounts
        first = next(iter(accounts.values()))
        eq(dict(key=next(iter(accounts)),end=f'{first.end:.2f}',fees=f'{first.fees:.2f}',
                daily_drop_percent=f'{100*first.drop:.2f}',closures=first.exits,loss_months=first.losses,
                gain_at_least_4000=first.hits),evidence['primary_checks'][str(sid)],'published check')
    return panel,reference,decimal_gaps,evidence,pins


RISK = ['Average per month','Peak-to-trough drop','Worst month','Best month',
        '$4k gain months','12 months gaining $48k¹','Trade costs','Full exits']


def monthly(a,b,i,month):
    x,y = a.values[i],b.values[i]
    cx,cy = usd(x),usd(y)
    wanted = BASE + (i+1)*TARGET
    direction = 'above' if x>=wanted else 'below'
    return [str(i),str(i),f'{month} · {cx} compared with {cy}',i==0,i==a.n-1,
            cx,cy,f'{change(a.gains[i])} in {month}',f'{change(b.gains[i])} in {month}',
            *a.trailing(i),usd(wanted,0),f'{usd(abs(wanted-x))} {direction} target',
            f'{month} · Strategy {cx} · Comparison {cy} · Difference {change(x-y)}']


def inspect_graph(svg,a,b,dates,samples):
    """Recover pixel scale from the displayed grid and labels, independently of UI layout constants."""
    grid = svg['axis']
    labels = svg['labels']
    ticks,months = labels[:len(grid)],labels[len(grid):]
    eq([months[0][0],months[-1][0]],[dates[0],dates[-1]],'chart endpoint labels')
    eq(ticks[0][0],'$0','chart zero')
    xmin,xmax,base,_ = grid[0]
    top = grid[-1][2]
    ceiling = 1000*float(ticks[-1][0].removeprefix('$').removesuffix('k'))
    if not xmax>xmin or not base>top or ceiling<=0:
        raise AssertionError('Empty chart axis')
    def px(j):
        return xmin+(xmax-xmin)*j/a.n
    def py(value):
        return base-(base-top)*float(value)/ceiling
    for axis,tick in zip(grid,ticks,strict=True):
        x1,x2,y1,y2 = axis
        eq((x1,x2,y1),(xmin,xmax,y2),'uniform chart grid')
        val = 1000*float(tick[0].removeprefix('$').removesuffix('k'))
        near(y1,py(val),'chart tick',1e-7)
        if abs(tick[2]-y1)>6:
            raise AssertionError('Chart tick label off grid')
    for date,x,_ in months:
        near(x,px(dates.index(date)+1),'chart month position',1e-7)
    paths = [[BASE,*a.values],[BASE,*b.values]]
    if samples is None:
        paths.insert(0,[BASE+i*TARGET for i in range(a.n+1)])
    eq([item[0] for item in svg['lines'][-2:]],svg['marks'],'legend and markers')
    for (_,command),balances in zip(svg['lines'],paths,strict=True):
        coords = [list(map(float,s.strip().split())) for s in command.removeprefix('M').split('L')]
        if max(balances)>ceiling:
            raise AssertionError('Peak clipped')
        for j,((x,y),value) in enumerate(zip(coords,balances,strict=True)):
            near(x,px(j),'chart x',0.005001)
            near(y,py(value),'chart y',0.005001)
    if samples is not None:
        for i,point in enumerate(samples):
            expected = [px(i+1),py(a.values[i]),px(i+1),py(b.values[i]),px(i+1),px(i+1)]
            for seen,expected_coord in zip(point[14:],expected,strict=True):
                near(seen,expected_coord,'month cursor coordinate',1e-7)


def inspect_pair(record,study,a,b,index,dates):
    n = a.n
    eq(record['controls'],['0',str(n-1),'1'],'slider limits')
    expected = dict(runDates=f'{dates[0]} – {dates[-1]} · {n} months',end=usd(a.end),
                    gain=change(a.end-BASE)+' overall',average=change(a.avg),
                    ratio=f'{a.avg*100/TARGET:.1f}% of the $4,000 goal' if a.avg>=0 else 'Average monthly loss',
                    drop=f'−{a.drop*100:.1f}%' if a.drop else '0%',
                    loss=f"{a.losses} losing month{'s' if a.losses!=1 else ''}",edge=change(a.end-b.end),
                    alternate=usd(b.end)+' at comparison end',firstLabel=a.name,secondLabel=b.name,
                    why=study['label'],mainNote=a.note,compNote=b.note,caution=study['note'])
    # Older reviewed wording has the same amounts, units and meanings.
    observed = record['summary'].copy()
    observed['alternate'] = observed['alternate'].replace(' other end value',' at comparison end')
    observed['caution'] = observed['caution'].removeprefix('Study context. ')
    for k,v in expected.items():
        eq(observed[k],v,f'{index} {k}')
    risk = [row.copy() for row in record['risk']]
    if risk[1][0]=='Worst daily decline':
        risk[1][0]=RISK[1]
    eq(risk,[list(row) for row in zip(RISK,a.risk,b.risk,strict=True)],f'{index} risk')
    years = []
    for j,(x,y) in enumerate(zip(a.ytd,b.ytd,strict=True)):
        yr = study['dates'][j*12][:4]
        count = sum(d[:4]==yr for d in study['dates'])
        years.append([yr if count==12 else f'{yr} · {count} mo',x,y,usd(TARGET*count,0)])
    eq(record['annual'],years,f'{index} annual')
    eq(len(record['samples']),n,f'{index} monthly coverage')
    for i,sample in enumerate(record['samples']):
        eq(sample[:14],monthly(a,b,i,dates[i]),f'{index} {dates[i]} display')
    inspect_graph(record['normal'],a,b,dates,record['samples'])
    inspect_graph(record['goal'],a,b,dates,None)


def inspect_all(dom,panel,reference):
    eq(dom['studies'],[[str(s['id']),s['label']] for s in panel],'study labels')
    counts = defaultdict(int)
    examples = {}
    for study,result in zip(panel,dom['readings'],strict=True):
        sid = study['id']
        eq(result['id'],str(sid),'study change')
        paths = reference[sid]
        keys = list(paths)
        dates = list(map(label,study['dates']))
        n = len(dates)
        eq(result['paths'],[[k,z.name] for k,z in paths.items()],'option names')
        eq(result['dates'],[[str(i),v] for i,v in enumerate(dates)],'date menu')
        eq(result['initial'],[*keys[:2],str(n-1),str(n-1)],'study reset')
        eq(result['swaps'],[keys[:2][::-1],keys[:2]],'same-option swaps')
        counts['same_option_swaps'] += 2
        a,b = paths[keys[0]],paths[keys[1]]
        for i,row in zip([n-1,0,10,11,10,n-1],result['probes'],strict=True):
            eq(row,[str(i),str(i),usd(a.values[i]),usd(b.values[i]),*a.trailing(i)],f'{sid} keyboard/select')
            counts['date_control_probes'] += 1
        eq([tuple(record['keys']) for record in result['pairs']],list(permutations(keys,2)),'ordered pairs')
        for record in result['pairs']:
            k,l = record['keys']
            inspect_pair(record,study,paths[k],paths[l],f'{sid} {k}/{l}',dates)
            counts['ordered_pairs'] += 1
            counts['pair_month_readings'] += len(record['samples'])
            counts['paired_calendar_rows'] += len(record['annual'])
            counts['chart_views'] += 2
            counts['svg_points_with_starts'] += 5*(n+1)
            # Count results once per menu entry, independent of how many
            # comparisons repeated them. Shared controls still count as entries.
            if keys[(keys.index(k)+1)%len(keys)]==l:
                counts['entries_in_each_column'] += 1
                counts['balances_in_each_column'] += n
                counts['trailing_years_in_each_strategy'] += n-11
                counts['early_months_in_each_strategy'] += 11
                counts['peaks_checked'] += 1
                counts['negative_months'] += paths[k].losses
                counts['zero_months'] += paths[k].gains.count(0)
                counts['months_gaining_4000_or_more'] += paths[k].hits
                counts['years_gaining_48000_or_more'] += paths[k].annual_hits
        examples[sid] = {
            'key':keys[0], 'start':dates[0], 'months':n, 'end':usd(a.end), 'difference':change(a.end-b.end),
            'peak_month_end':usd(a.peak), 'peak_month':dates[a.values.index(a.peak)],
            'worst_month':change(min(a.gains)), 'best_month':change(max(a.gains)),
            'daily_drop':f'{a.drop*100:.2f}%', 'monthly_drop':f'{a.monthly_dd*100:.2f}%',
            'average':change(a.avg), 'losses':a.losses, 'at_least_4000':a.hits,
            'at_least_48000_rolling':a.annual_hits, 'complete_windows':n-11,
            'first_year':a.ytd[0], 'last_six_months':a.ytd[-1],
        }
    eq((counts['entries_in_each_column'],counts['balances_in_each_column'],counts['ordered_pairs']),
       (62,6696,544),'coverage')
    return dict(counts),examples


def negatives(dom,panel,reference):
    """Challenge only independent copies of observed DOM records."""
    study = panel[0]
    source = dom['readings'][0]['pairs'][0]
    a,b = [reference[study['id']][k] for k in source['keys']]
    labels = list(map(label,study['dates']))
    wrong = [
        ('missing month',lambda r:r['samples'].pop()),
        ('use the entire balance as the first gain',lambda r:r['samples'][0].__setitem__(
            7,change(a.values[0])+' in '+labels[0])),
        ('flip a loss sign',lambda r:r['samples'][1].__setitem__(7,r['samples'][1][7].replace('−','+'))),
        ('omit first month of trailing year',lambda r:r['samples'][11].__setitem__(9,change(sum(a.gains[1:12])))),
        ('double trade costs',lambda r:r['risk'][6].__setitem__(1,usd(a.fees*2))),
        ('monthly decline for daily risk',lambda r:r['risk'][1].__setitem__(1,f'{a.monthly_dd*100:.2f}%')),
        ('full goal on partial year',lambda r:r['annual'][-1].__setitem__(3,'$48,000')),
        ('extra closed position',lambda r:r['risk'][7].__setitem__(1,str(a.exits+1))),
        ('shift comparison date',lambda r:r['samples'][1].__setitem__(6,usd(b.values[0]))),
        ('wrong plotted opening',lambda r:r['normal']['lines'][0].__setitem__(1,
            re.sub(r'^M[\d.]+ [\d.]+','M0 0',r['normal']['lines'][0][1]))),
        ('chart marker at wrong month',lambda r:r['samples'][1].__setitem__(14,r['samples'][0][14])),
        ('lost goal overlay',lambda r:r['goal']['lines'].pop(0)),
    ]
    rejected = []
    for name,edit in wrong:
        copy = deepcopy(source)
        edit(copy)
        if copy == source:
            raise AssertionError('Ineffective mutation '+name)
        try:
            inspect_pair(copy,study,a,b,'control',labels)
        except (AssertionError,ValueError):
            rejected.append(name)
        else:
            raise AssertionError('Undetected mutation '+name)
    return rejected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('relative',help='project-relative HTML draft under work/pip-lab-v1')
    parser.add_argument('pin',help='64 lowercase SHA-256 digits')
    parser.add_argument('--record',action='store_true',help='record a new receipt, or require identical existing bytes')
    opts = parser.parse_args()
    if sys.version_info[:2] != (3,12) or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        parser.error('Use Python 3.12 -B -I -S')
    if not re.fullmatch(r'[\w./-]+',opts.relative) or not re.fullmatch('[0-9a-f]{64}',opts.pin):
        parser.error('Supply a project-relative HTML path and SHA-256 pin')
    doc = (ROOT/opts.relative).resolve(strict=True)
    if not doc.is_relative_to(LAB) or doc.suffix != '.html' or doc.relative_to(ROOT).as_posix()!=opts.relative:
        parser.error('Use a canonical project-relative HTML path inside the lab')
    eq(digest(doc),opts.pin,'target hash')
    own = {p:digest(HERE/p) for p in ['check.py','render.cjs','Scope.md']}
    panel,ref,decimal_gaps,evidence,pins = load_reference(doc.read_text(encoding='utf-8'))
    proc = subprocess.run(['node',str(HERE/'render.cjs'),opts.relative,opts.pin],cwd=ROOT,
                          capture_output=True,timeout=300)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode('utf-8',errors='replace')[:1200])
    dom = json.loads(proc.stdout)
    counts,examples = inspect_all(dom,panel,ref)
    eq(counts['pair_month_readings'],60768,'pair/date checks')
    rejected = negatives(dom,panel,ref)
    eq(digest(doc),opts.pin,'target recheck')
    for name,pin in own.items():
        eq(digest(HERE/name),pin,name)
    for name,pin in HELPERS.items():
        eq(digest(LAB/name),pin,name)
    receipt = {
        'task':'PIP-242', 'scope':'historical comparisons', 'reviewer':'history', 'status':'PASS',
        'as_of_utc':'2026-12-29', 'target':opts.relative, 'sha256':opts.pin,
        'checker_sha256':own, 'helper_sha256':HELPERS, 'chart_release_sha256':RELEASE,
        'panel_sha256':pins['Panel.json'], 'source_manifest_sha256':pins['independent/SourceHashes.json'],
        'independent_agreement_sha256':pins['independent/Agreement.json'],
        'independent_reproduction':evidence['checks'], 'browser':dom['browser'],
        'offline':True, 'unexpected_requests':0, 'page_errors':0,
        'decimal_to_browser_conversion':decimal_gaps,'coverage':counts,
        'default_examples':examples, 'rejected_in_memory_changes':rejected,
    }
    raw = (json.dumps(receipt,sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode('utf-8')
    receipt_file = HERE/f'Receipt-{opts.pin[:12]}.json'
    if opts.record and not receipt_file.exists():
        with receipt_file.open('xb') as out:
            out.write(raw)
    if receipt_file.exists():
        eq(receipt_file.read_bytes(),raw,'receipt recheck')
    print('PASS',opts.pin,counts['ordered_pairs'],'pairs',counts['pair_month_readings'],'pair/months',
          counts['chart_views'],'chart states',len(rejected),'mutations rejected',
          'receipt_sha256',sha256(raw).hexdigest())


if __name__ == '__main__':
    main()


