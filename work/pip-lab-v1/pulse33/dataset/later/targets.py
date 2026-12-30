"""PIP-605. Independent daily chronology and monthly targets, pure standard library."""
from datetime import date,timedelta
from fractions import Fraction as Q
from itertools import combinations
from math import isfinite
from pathlib import Path
from io import StringIO
import csv,json,re

ROOT=Path(__file__).resolve().parent
INPUT=ROOT.parents[1]/"operator/later"
FUNDS=tuple("XLB XLE XLF XLI XLK XLP XLU XLV XLY".split())
COMPANIES=("GOOGL","NVDA")
SYMBOLS=COMPANIES+("SPY",)+FUNDS
MONTHS=("2026-08","2026-09","2026-10","2026-11")
RULES=("index_trend","ai_growth","sectors_us","defensive","spy","equal","fixed_ai","cash")
NEED=dict(index_trend=("SPY",),ai_growth=SYMBOLS[:3],sectors_us=FUNDS,defensive=FUNDS,
          spy=("SPY",),equal=FUNDS,fixed_ai=SYMBOLS[:3],cash=())
CLOSED=set("""2025-07-04 2025-09-01 2025-11-27 2025-12-25
2026-01-01 2026-01-19 2026-02-16 2026-04-03 2026-05-25 2026-06-19
2026-07-03 2026-09-07 2026-11-26 2026-12-25""".split())
SHORT=set("2025-07-03 2025-11-28 2025-12-24 2026-11-27 2026-12-24".split())
SCALE=10**12

def need(ok,message):
    if not ok:
        raise ValueError(message)

def grid():
    first=date(2025,7,1)
    end=date(2026,12,30)
    out=[]
    for i in range((end-first).days+1):
        day=first+timedelta(days=i)
        label=day.isoformat()
        if day.weekday()<5 and label not in CLOSED:
            out.append((label,"09:30","13:00" if label in SHORT else "16:00"))
    return tuple(out)

CAL=grid()
DATES=tuple(day for day,*_ in CAL if day<"2026-12-01")
EVALUATION=tuple(day for day in DATES if day>="2026-08-01")
need(len(DATES)==357 and len(EVALUATION)==84,"independent calendar count")
need({day for day,_,close in CAL if close=="13:00"}==SHORT,"missing half day")

def table(raw,header):
    need(type(raw) is bytes and 0<len(raw)<=5_000_000,"file size")
    try:
        it=csv.reader(StringIO(raw.decode("ascii"),newline=""),strict=True)
        need(tuple(next(it))==header,"header or ordering")
        out=tuple(tuple(row) for row in it)
        need(all(len(row)==len(header) for row in out),"ragged or blank record")
        return out
    except (csv.Error,StopIteration,UnicodeError) as exc:
        raise ValueError("invalid CSV") from exc

def calendar(raw):
    rows=table(raw,("Date","Open","Close"))
    need(rows==CAL,"calendar day, hours, order, or count")
    return rows

def numeric(text):
    if type(text) is not str or not re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,30})?(?:[Ee][+-]?[0-9]{1,3})?",text):
        return None
    n=float(text)
    if not isfinite(n) or n<=0:
        return None
    return Q(text)

def decode(raw):
    rows=table(raw,("Date",*SYMBOLS))
    need(tuple(r[0] for r in rows)==DATES,"missing, duplicate, foreign or disordered price date")
    return {d:{ticker:numeric(field) for ticker,field in zip(SYMBOLS,values,strict=True)}
            for d,*values in rows}

def dates_for(month):
    need(month in MONTHS,"outside the evaluation")
    earlier=tuple(d for d in DATES if d[:7]<month)
    endings={}
    for d in earlier:
        endings[d[:7]]=d
    eom=tuple(endings.values())[-13:]
    warm=earlier[-253:]
    live=tuple(d for d in EVALUATION if d[:7]==month)
    need(len(eom)==13 and len(warm)==253 and eom[-1]==warm[-1]<live[0],"lookback")
    need(all((int(b[:4])-int(a[:4]))*12+int(b[5:7])-int(a[5:7])==1
             for a,b in zip(eom,eom[1:])),"noncontiguous month ends")
    return eom,warm,live

def trace(month):
    ends,warm,live=dates_for(month)
    return dict(month_ends=list(ends),defensive_first=warm[0],defensive_last=warm[-1],
                first_close=live[0],fourth_close=live[3],last_close=live[-1],sessions=len(live))

def cell(panel,ticker,day):
    x=panel.get(day,{}).get(ticker)
    need(type(x) is Q and x>0,"missing or invalid "+ticker+" on "+day)
    return x

def increment(a,b):
    # Round a signed exact rational to the nearest integer. Even wins on a tie.
    u=(b-a)*SCALE/a
    sign=-1 if u<0 else 1
    quotient,rem=divmod(abs(u.numerator),u.denominator)
    if 2*rem>u.denominator or (2*rem==u.denominator and quotient%2):
        quotient+=1
    return sign*quotient

def defensive(panel,warm):
    need(len(warm)==253 and tuple(sorted(set(warm)))==warm,"253 unique dates required")
    changes={}
    for t in FUNDS:
        values=[cell(panel,t,d) for d in warm]
        changes[t]=tuple(increment(a,b) for a,b in zip(values,values[1:]))
    # Directly compare the weakest daily sum for every basket in this window.
    def downside(basket):
        a,b,c,d=(changes[t] for t in basket)
        return min(i+j+k+l for i,j,k,l in zip(a,b,c,d,strict=True))
    selected=min(combinations(FUNDS,4),key=lambda basket:(-downside(basket),basket))
    return {t:.25 for t in selected}

def decision(panel,month,rule):
    need(rule in RULES,"unknown rule")
    ends,warm,_=dates_for(month)
    if rule=="cash":return {}
    if rule=="fixed_ai":return {"SPY":.80,"GOOGL":.10,"NVDA":.10}
    if rule=="equal":return {s:1./9 for s in FUNDS}
    if rule=="spy":return {"SPY":1.}
    if rule=="defensive":return defensive(panel,warm)
    history={s:[Q.from_float(float(cell(panel,s,d))) for d in ends] for s in NEED[rule]}
    if rule=="index_trend":
        times=history["SPY"][-10:]
        return {"SPY":1.} if sum(times[:-1])<9*times[-1] else {}
    if rule=="ai_growth":
        ratios={s:path[-1]/path[0] for s,path in history.items()}
        chosen=[s for s in COMPANIES if ratios[s]>max(Q(1),ratios["SPY"])]
        return {"SPY":(10-len(chosen))/10,**{s:.1 for s in chosen}}
    # Rank on the penultimate month end. The newest close is a second eligibility test.
    records=[(-path[-2]/path[0],s) for s,path in history.items() if min(path[-2:])>path[0]]
    return {s:.25 for score,s in sorted(records)[:4]}

def calculate(panel,rules=RULES):
    need(len(set(rules))==len(rules)>0 and set(rules)<=set(RULES),"rule selection")
    # Coverage is global for dates and scoped for required tickers. No gap is filled.
    need(tuple(panel)==DATES,"daily keys")
    for s in sorted({s for r in rules for s in NEED[r]}):
        for day in DATES:
            cell(panel,s,day)
    return {r:{m:decision(panel,m,r) for m in MONTHS} for r in rules}

def targets(price_bytes,calendar_bytes,rules=RULES):
    calendar(calendar_bytes)
    return calculate(decode(price_bytes),rules)

def read():
    return targets((INPUT/"prices.csv").read_bytes(),(INPUT/"calendar.csv").read_bytes())

def encode(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")

if __name__=="__main__":
    print(encode(read()).decode("ascii"),end="")
