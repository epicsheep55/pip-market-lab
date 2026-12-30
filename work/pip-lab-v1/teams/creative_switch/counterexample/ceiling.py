"""PIP-169. Bound feasible sales before considering wallet cash or account-level suppression."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from support import read, require, publish, synthetic_costs, PLAN, CONFIG, LEAD, HERE, LAB, CASES, exact
from hashlib import sha256
from struct import Struct
from decimal import Decimal
from fractions import Fraction
from datetime import date, timedelta
from functools import lru_cache
import json

DESIGN = '90888fd2e6cb606c30b273644c2568b8988e4a574f4775eef440c623461a6b49'
SCOPE = 'fffe15c1e04090daccad80278f386e9db9d00042cfc386835dc283c98ed10573'
ROW = Struct('<7d')
DAY = timedelta(days=1)
EPOCH = date(1970,1,1)
STYLES = ('momentum','reversal','pressure')

def monday(d):
    return d - d.weekday()*DAY

def dates(begin,end):
    return (begin+DAY*n for n in range((end-begin).days))

def source(group, cfg):
    hashes = cfg['sources'][group]
    meta = json.loads(read(LAB/'inputs'/f'{group}.json',hashes['json']))
    raw = read(LAB/'inputs'/f'{group}.bin',hashes['bin'])
    n = meta['hours']
    require(len(raw)==len(meta['symbols'])*n*ROW.size and meta['sha']==hashes['bin'])
    require(meta['start']%86400 == 0 and meta['end']-meta['start']==3600*n)
    initial = EPOCH+(meta['start']//86400)*DAY

    def bar(s,d,h):
        k = (d-initial).days*24+h
        require(0 <= k < n)
        row = ROW.unpack_from(raw, (meta['symbols'].index(s)*n+k)*ROW.size)
        return row if min(row[:6])>0 else None

    @lru_cache(maxsize=None)
    def raw_picks(d):
        gains, buys = {}, {}
        for s in meta['symbols']:
            rows = [bar(s,d,h) for h in range(-25,-1)]
            if None in rows:
                continue
            gains[s] = Fraction(str(rows[-1][3]))/Fraction(str(rows[0][0]))
            # Normalize both columns as exact decimal inputs. Inputs have at most 17 significant digits.
            quote = sum(Decimal(str(x[4])) for x in rows)
            taker = sum(Decimal(str(x[6])) for x in rows)
            buys[s] = Fraction(taker)/Fraction(quote)
        if len(gains)<4:
            return (None,)*3
        return (min(gains,key=lambda s:(-gains[s],s)), min(gains,key=lambda s:(gains[s],s)),
                min(buys,key=lambda s:(-buys[s],s)))

    @lru_cache(maxsize=None)
    def shadow(d,i):
        s = raw_picks(d)[i]
        if not s or s == raw_picks(d-DAY)[i]:
            return (None,0)
        rows = [bar(s,d,h) for h in range(1,23)]
        if rows[0] is None:
            return (None,0)
        if None in rows:
            return (s,None)
        ratio = Fraction(str(rows[-1][0]))/Fraction(str(rows[0][0]))
        return (s,exact(ratio.denominator,ratio.numerator,*CASES['standard']))

    @lru_cache(maxsize=None)
    def block(start):
        require(start.weekday()==0)
        results = []
        for i in range(3):
            seven = [shadow(d,i)[1] for d in dates(start,start+7*DAY)]
            results.append(None if None in seven else sum(seven))
        return tuple(results)

    def select(start):
        early,recent = block(start-14*DAY), block(start-7*DAY)
        if None in early+recent:
            return 'gap'
        floor = tuple(min(a,b) for a,b in zip(early,recent))
        return STYLES[floor.index(max(floor))] if max(floor)>0 else 'cash'
    return select, raw_picks, shadow

def check_period(start,end,select,raw_picks,shadow):
    grid = list(dates(start,end))
    starts = sorted({monday(d) for d in grid})
    selected = {t:select(t) for t in starts}
    yes = [t for t in starts if selected[t] in STYLES]
    active = [d for d in grid if monday(d) in yes]
    disjoint = []
    for t in yes:
        if not disjoint or t-disjoint[-1]>=14*DAY:
            disjoint.append(t)
    repeats = sum(a+7*DAY==b for a,b in zip(yes,yes[1:]))
    styles = [STYLES.index(selected[monday(d)]) for d in active]
    potential = [shadow(d,i) for d,i in zip(active,styles)]
    possible = [s for s,v in potential if s is not None and v is not None]
    keys = [(d,s) for d in grid for s in raw_picks(d) if s]
    unique = set(keys)
    shared = {d for d in grid if len([s for s in raw_picks(d) if s])>
              len({s for s in raw_picks(d) if s})}
    bound = dict(dates=len(grid),reviews=len(starts),invalid=sum(x=='gap' for x in selected.values()),
                 admitted_reviews=len(yes),adjacent_admissions=repeats,max_disjoint_histories=len(disjoint),
                 admitted_utc_days=len(active),shadow_priced_after_raw_repeat=len(possible),
                 shadow_unresolved=sum(v is None for _,v in potential),could_reach_100_by_calendar=len(active)>=100,
                 raw_suggestions=len(keys),distinct_raw_keys=len(unique),collision_dates=len(shared),
                 admits={t.isoformat():selected[t] for t in yes},
                 disjoint=[t.isoformat() for t in disjoint])
    return bound, set(grid), {d for d,s in unique if s[:-4]=='SOL'}, set(active)

def analyze():
    read(HERE/'Plan.md',PLAN)
    read(HERE/'Calendar.md',SCOPE)
    read(LEAD/'Plan.md',DESIGN)
    cfg = json.loads(read(LAB/'protocol.json',CONFIG))['data']
    out = dict(scope=SCOPE, lead_plan=DESIGN, plan=PLAN, inputs=CONFIG,
               support=sha256(read(HERE/'support.py')).hexdigest(),
               method=sha256(read(Path(__file__).resolve())).hexdigest(),
               synthetic=synthetic_costs(),periods={},shared={})
    overlap = {}
    for group in ('majors','solana'):
        strategy = source(group,cfg)
        bounds = [date.fromisoformat(m+'-01') for m in cfg['periods'][group][1:]]
        for name, start, end in zip(('validation','later'),bounds[:-1],bounds[1:],strict=True):
            key = group+'_'+name
            result,*coverage = check_period(start,end,*strategy)
            out['periods'][key] = result
            overlap[key] = coverage
    for a,x in overlap.items():
        for b,y in overlap.items():
            if not a.startswith('majors') or not b.startswith('solana'):
                continue
            out['shared'][a+'_'+b] = dict(zip(('dates','raw_sol_dates','admitted_dates'),
                                             (len(p&q) for p,q in zip(x,y,strict=True)),strict=True))
    return out

if __name__=='__main__':
    x = analyze()
    print(publish('Ceiling.json',x))
    for k,r in x['periods'].items():
        print(k,{a:b for a,b in r.items() if a not in ('admits','disjoint')})
    print(x['shared'])
