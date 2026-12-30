"""Offline independent checks. No network, runtime, operator decisions or file writes."""
from pathlib import Path
from collections import Counter
from fractions import Fraction as Q
from hashlib import sha256
from types import SimpleNamespace
import runpy

ROOT = Path(__file__).resolve().parent
T = SimpleNamespace(**runpy.run_path(ROOT / "targets.py"))
UP = T.INPUT
def digest(raw):
    return sha256(raw).hexdigest()

def check(condition, label):
    if not condition:
        raise AssertionError(label)

def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(f"accepted invalid input for {fn.__name__}")

def csvrows(rows):
    return "".join(",".join(r) + "\n" for r in rows).encode("ascii")

def challenge_files():
    prices = [("Date", *T.SYMBOLS), *((d, *("100",)*12) for d in T.DATES)]
    cal = [("Date", "Open", "Close"), *T.CAL]
    pb, cb = csvrows(prices), csvrows(cal)
    out = T.targets(pb, cb)
    panel = T.decode(pb)
    for m in T.MONTHS:
        neutral = dict(cash={}, spy={"SPY":1.}, index_trend={}, ai_growth={"SPY":1.},
                       sectors_us={}, defensive={s:.25 for s in T.FUNDS[:4]},
                       fixed_ai={"GOOGL":.1, "NVDA":.1, "SPY":.8},
                       equal={s:1/9 for s in T.FUNDS})
        check({r:out[r][m] for r in T.RULES} == neutral, "flat-price tie")
    for day in ("2025-07-30","2025-07-31","2026-03-12","2026-10-30","2026-11-30"):
        p = csvrows(r for r in prices if r[0] != day)
        c = csvrows(r for r in cal if r[0] != day)
        reject(T.targets, p, cb)
        reject(T.targets, pb, c)
        reject(T.targets, p, c)
    for source, reader in [(prices,T.decode), (cal,T.calendar)]:
        for i,j in [(5,5),(120,120),(200,201)]:
            bad = list(source)
            if i == j:
                bad[i] = bad[i-1]
            else:
                bad[i],bad[j] = bad[j],bad[i]
            reject(reader,csvrows(bad))
        reject(reader,csvrows([source[0][:-1],*source[1:]]))
        reject(reader,csvrows([*source[:-1],source[-1][:-1]]))
    reject(T.decode, pb + b"2026-12-01" + b",100"*12 + b"\n")
    reject(T.decode, pb.replace(b"GOOGL,NVDA",b"NVDA,GOOGL"))
    reject(T.calendar, cb.replace(b"2026-11-27,09:30,13:00",b"2026-11-27,09:30,16:00"))
    reject(T.calendar, cb.replace(b"2025-07-03",b"2025-07-04"))
    reject(T.calendar, cb.replace(b"2026-09-01,09:30",b"2026-09-01,09:31"))
    for text in ("","NaN","0","-100","Inf","1e999","100%","1/3"):
        bad = pb.replace(b"2025-07-31,100,100,",b"2025-07-31,100,"+text.encode()+b",")
        reject(T.targets, bad, cb)
    part = pb.replace(b"2025-07-31,100,100,",b"2025-07-31,100,,")
    unaffected = ("index_trend","defensive","cash","equal","sectors_us","spy")
    check(T.targets(part,cb,unaffected)=={r:out[r] for r in unaffected},"unaffected rules")
    for r in ("fixed_ai","ai_growth"):
        reject(T.targets,part,cb,(r,))
    reject(T.targets,pb,cb,("cash","cash"))
    reject(T.targets,pb,cb,("substitute",))
    return panel

def challenge_rules(flat):
    aug,sep = T.MONTHS[:2]
    ends,warm,_ = T.dates_for(aug)
    check((ends[0],warm[0],warm[-1]) == ("2025-07-31","2025-07-30","2026-07-31"),"earliest dates")
    start = {d:row for d,row in flat.items() if d != ends[0]}
    for rule in T.RULES[:4]:
        reject(T.decision,start,aug,rule)
    prev = {d:row for d,row in flat.items() if d != warm[0]}
    reject(T.decision,prev,aug,"defensive")
    for rule in T.RULES[:3]:
        check(T.decision(prev,aug,rule)==T.decision(flat,aug,rule),"unrelated warmup")
    reject(T.defensive,flat,warm[1:])
    reject(T.defensive,flat,(warm[1],)+warm[1:])
    trial = {d:row.copy() for d,row in flat.items()}
    last = trial[ends[-1]]
    last.update(SPY=Q(110),GOOGL=Q(110),NVDA=Q(111))
    check(T.decision(trial,aug,"index_trend")=={"SPY":1.},"strict upward change")
    check(T.decision(trial,aug,"ai_growth")=={"SPY":.9,"NVDA":.1},"benchmark tie")
    last.update(SPY=Q(90),GOOGL=Q(100),NVDA=Q(99))
    check(T.decision(trial,aug,"ai_growth")=={"SPY":1.},"absolute tie")
    for i,s in enumerate(T.FUNDS[:5]):
        trial[ends[-2]][s] = Q(110-i)
        last[s] = Q(110+i)
    check(T.decision(trial,aug,"sectors_us")=={s:.25 for s in T.FUNDS[:4]},"penultimate rank")
    last[T.FUNDS[0]]=last[T.FUNDS[1]]=Q(100)
    check(T.decision(trial,aug,"sectors_us")=={s:.25 for s in T.FUNDS[2:5]},"partial allocation")
    for s in T.FUNDS:
        trial[ends[-2]][s] = last[s] = Q(105)
    check(T.decision(trial,aug,"sectors_us")=={s:.25 for s in T.FUNDS[:4]},"alphabetic tie")
    anchor=Q(2*10**12)
    check([T.increment(anchor,anchor+i) for i in (1,3,5,-1,-3,-5)]==[0,2,2,0,-2,-2],"half-even")
    basket={d:row.copy() for d,row in flat.items()}
    for s in T.FUNDS[:4]:
        basket[warm[0]][s] = Q(200)
    check(T.decision(basket,aug,"defensive")=={s:.25 for s in T.FUNDS[4:8]},"oldest joint loss")
    # Four tiny losses on one day can be worse jointly than larger staggered losses.
    staggered = {d:row.copy() for d,row in flat.items()}
    for i,s in enumerate(T.FUNDS):
        first = 1 if i<4 else i-2
        new = Q(99) if i<4 else Q(395,4) if i<8 else Q(90)
        for d in warm[first:]:
            staggered[d][s] = new
    check(T.decision(staggered,aug,"defensive")=={s:.25 for s in ("XLB","XLK","XLP","XLU")},
          "same-day losses, not separate single-fund rankings")
    basket["2026-08-31"]["SPY"] = Q(120)
    check(T.decision(basket,aug,"index_trend")=={} and
          T.decision(basket,sep,"index_trend")=={"SPY":1.},"new price enters next month")

class Access:
    """Permit access to the exact allowed day/ticker pairs, once each."""
    def __init__(self, panel, days, tickers):
        self.panel = panel
        self.remaining = Counter((day,s) for day in days for s in tickers)
    def get(self, day, default=None):
        obj = self
        class Row:
            def get(self, s):
                check(obj.remaining[day,s] == 1, "unexpected cell "+day+" "+s)
                obj.remaining[day,s]-=1
                return obj.panel[day][s]
        return Row()

def challenge_timing(panel, observed):
    counts = {}
    for m in T.MONTHS:
        ends,warm,live = T.dates_for(m)
        history = {d:row for d,row in panel.items() if d < live[0]}
        # Alter every current and subsequent price in every symbol, retaining a valid panel.
        changed = {**history, **{d:{s:Q((i+1)**2*(j+19)+1)
                                     for j,s in enumerate(T.SYMBOLS)}
                                  for i,d in enumerate(T.DATES) if d >= live[0]}}
        recomputed = T.calculate(changed)
        counts[m] = {}
        for r in T.RULES:
            days = warm if r=="defensive" else ends if r in T.RULES[:3] else ()
            restricted = Access(panel,days,T.NEED[r])
            counts[m][r] = restricted.remaining.total()
            expected = observed[r][m]
            check(T.decision(restricted,m,r)==expected and restricted.remaining.total()==0,"access mask")
            check(T.decision(history,m,r)==expected==recomputed[r][m],"current or future dependency")
            check(all(type(w) is float and 0<w<=1 for w in expected.values())
                  and sum(expected.values()) <= 1+1e-14,"invalid target")
    return counts

def verify():
    flat = challenge_files()
    challenge_rules(flat)
    pb,cb = [(UP/name).read_bytes() for name in ("prices.csv","calendar.csv")]
    obs = T.targets(pb,cb)
    raw = (ROOT/"Targets.json").read_bytes()
    check(raw==T.encode(obs),"changed target map")
    access = challenge_timing(T.decode(pb),obs)
    files = [ROOT/"Plan.md",ROOT/"targets.py",ROOT/"verify.py",ROOT/"Targets.json"]
    identity = {f.name:digest(f.read_bytes()) for f in files}
    identity.update({"operator/Plan.md":digest((UP/"Plan.md").read_bytes()),
                     "operator/prices.csv":digest(pb),"operator/calendar.csv":digest(cb)})
    return dict(sha256=identity, chronology={m:T.trace(m) for m in T.MONTHS},
                calendar_sessions=len(T.CAL), price_sessions=len(T.DATES),
                evaluation_sessions=len(T.EVALUATION), normalized_price_cells=len(T.SYMBOLS)*len(T.DATES),
                synthetic="file and rule challenges passed", observed="exact per-cell input guard, truncated history and future perturbation passed",
                exact_cell_reads_by_decision=access, decision_count=len(T.MONTHS)*len(T.RULES),
                matching_controls={r:{m:[c for c in T.RULES[4:] if obs[r][m]==obs[c][m]]
                                       for m in T.MONTHS} for r in T.RULES[:4]})

if __name__=="__main__":
    result = verify()
    check((ROOT/"Receipt.json").read_bytes()==T.encode(result),"input or receipt drift")
    print("PASS 32 decision maps, 357 price rows, 378 calendar sessions, chronology and synthetic controls")
