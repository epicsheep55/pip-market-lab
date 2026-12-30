"""Read the original account series only. Emit observed values apart from hypothetical examples."""
from datetime import datetime, timedelta, UTC
from fractions import Fraction as Q
from pathlib import Path
from hashlib import sha256
from math import ceil, floor
import csv, io, json, re, sys

HERE = Path(__file__).resolve().parent
CSV = HERE.parents[1]/"beebots"/"beebots-30-days-hourly.csv"
pins = {"csv":"c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308",
        "protocol":"2c68fe94b54373419fd2361ba80fb1e10ce0dfec937b0d9532c67bc016887764",
        "plan":"dcf1d1a6348320fc0763173e5eb283c9515a35966c626158a5f6f5b0df98c519"}
names = ("Breezy","Bizzy","Boozy")
hour,week = timedelta(hours=1),timedelta(hours=168)
anchor = datetime(2026,9,25,17,tzinfo=UTC)
stamp = "%Y-%m-%dT%H:00Z"

def require(x):
    if not x:
        raise ValueError("check failed")

def parse_amount(s):
    require(re.fullmatch(r"[0-9]+(?:[.][0-9]{1,2})?",s))
    q = Q(s)*100
    require(q>0 and q.denominator==1)
    return int(q)

def load():
    for name,path in (("csv",CSV),("protocol",HERE.parent/"Plan.md"),("plan",HERE/"Plan.md")):
        require(sha256(path.read_bytes()).hexdigest()==pins[name])
    reader=csv.reader(io.StringIO(CSV.read_text(encoding="utf-8-sig")))
    require(next(reader)==["hour_utc","breezy_usd","bizzy_usd","boozy_usd","total_usd"])
    marks={}
    previous=anchor-hour
    for row in reader:
        require(len(row)==5)
        t=datetime.strptime(row[0],stamp).replace(tzinfo=UTC)
        require(t.strftime(stamp)==row[0] and t>previous)
        marks[t]=tuple(map(parse_amount,row[1:]))
        previous=t
    require(min(marks)==anchor and len(marks)==632)
    return marks

def ratios(start,end):
    return tuple(Q(end[i],start[i]) for i in range(3))

def weekly(marks):
    def gaps(t):
        return sum(t+i*hour not in marks for i in range(169))
    out=[]
    for k in (1,2,3):
        when=anchor+k*week
        ranking=ratios(marks[when-week],marks[when])
        leader=max(range(3),key=ranking.__getitem__)
        primary=leader if ranking[leader]>1 else None
        start=when+hour
        move=ratios(marks[start],marks[start+week]) if start+week in marks else None
        out.append(dict(decision=when.strftime(stamp),leader=names[leader],
                    chosen=names[primary] if primary is not None else "cash",
                    ranking_gaps=gaps(when-week),measurement_gaps=gaps(start),
                    primary=Q(1) if primary is None else move[primary] if move else None,
                    forced=move[leader] if move else None,equal=sum(move)/3 if move else None))
    return out

def display(x):
    return {"factor":str(x),"change_pct":round(float((x-1)*100),8),
            "illustrative_usd":round(float(8*x),9)}

def main():
    require(sys.version_info[:2]==(3,12))
    marks=load()
    original=marks.copy()
    opening=anchor+3*week+hour
    endpoint=opening+week
    require(endpoint not in marks)
    rows=weekly(marks)
    require(rows==weekly({t:r for t,r in marks.items() if t<=endpoint}))
    require(rows[-1]["chosen"]=="cash" and rows[-1]["primary"]==1)
    require(rows[-1]["forced"] is None and rows[-1]["equal"] is None)
    p,f,e=[rows[0][k]*rows[1][k] for k in ("primary","forced","equal")]
    leader=names.index(rows[-1]["leader"])
    base=marks[opening][:3]
    threshold=p/e
    forced_threshold=p/f*base[leader]
    examples=[]
    for label,rounding in (("below",lambda v:ceil(v)-1),("above",lambda v:floor(v)+1)):
        # Hypothetical only. No guessed value is written into the timeline.
        hypothetical=tuple(rounding(x*threshold) for x in base)
        require(min(hypothetical)>0)
        fractions=ratios(base,hypothetical)
        equal=e*sum(fractions)/3
        forced=f*fractions[leader]
        require((p>equal if label=="below" else p<equal))
        require((p>forced)==(hypothetical[leader]<forced_threshold))
        examples.append(dict(synthetic_only=label,endpoint_cents=dict(zip(names,hypothetical)),
                     equal_thirds=display(equal),primary_minus_equal_usd_exact=str(8*(p-equal)),
                     forced=display(forced),primary_beats_equal=p>equal,
                     primary_beats_forced=p>forced,primary_beats_cash=p>1))
    require(marks==original and weekly(marks)==rows and sha256(CSV.read_bytes()).hexdigest()==pins["csv"])
    require(p<1)
    require(f*Q(ceil(forced_threshold)-1,base[leader])<p<=f*Q(ceil(forced_threshold),base[leader]))
    output=dict(
        sha256=dict(pins,script=sha256(Path(__file__).read_bytes()).hexdigest()),
        observed=dict(hours=len(marks),weekly_factors=rows,missing_endpoint=endpoint.strftime(stamp),
            final_opening_cents=dict(zip(names,base)),common_prefix_weeks=2,
            prefix=dict(primary=display(p),forced=display(f),equal=display(e)),
            full_period=dict(primary=display(p),cash=display(Q(1)),equal=None,forced=None,
                primary_beats_cash=p>1,primary_beats_equal=None,matched_comparison=None,
                strict_joint_success_possible=False)),
        algebra_for_unknown_endpoint=dict(
            primary_beats_equal_iff_mean_of_three_endpoint_to_open_ratios_below=str(threshold),
            required_equal_week_change_pct_strictly_below=round(float(100*(threshold-1)),10),
            forced_leader=names[leader],
            primary_beats_forced_iff_leader_endpoint_cents_below=str(forced_threshold),
            largest_integer_cents_beating_forced=ceil(forced_threshold)-1),
        synthetic_only=examples,
        checks=dict(actual_rows_unchanged=True,later_rows_excluded=True,
                    exact_equal_order_reversal=True,forced_integer_boundary=True))
    print(json.dumps(output,indent=2,default=str,allow_nan=False))

if __name__=="__main__":
    main()
