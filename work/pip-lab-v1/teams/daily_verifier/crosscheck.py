"""Read the published pins again and challenge the fixed calendar and one extreme."""
import sys,io,json,time,unittest
from pathlib import Path
from datetime import date,timedelta
from calendar import monthcalendar
from struct import pack
from contextlib import redirect_stdout
sys.path.insert(0,str(Path(__file__).resolve().parent))
import reader as c
import test
PROOF='4d181024927e080e34c6371dba3697ea2e56d1c40672aaa318d5fec6fce87c8a'
FIX='c44602e2d2c85282bea4af0d6e00b83f3fb0cb56666616576380575bc85ded62'
def nth(y,m,wd,n):
    lst=[w[wd] for w in monthcalendar(y,m) if w[wd]]
    return date(y,m,lst[n])
def observed(y,m,d):
    k=date(y,m,d)
    return k+timedelta(days={5:-1,6:1}.get(k.weekday(),0))
def gf(y):
    # Calculate spring closure with the Gregorian calendar.
    a=y%19; b,c1=divmod(y,100); d,e=divmod(b,4)
    h=(19*a+b-d-((b-(b+8)//25+1)//3)+15)%30
    i,k=divmod(c1,4); l=(32+2*e+2*i-h-k)%7
    n=h+l-7*((a+11*h+22*l)//451)+114
    return date(y,n//31,1+n%31)-timedelta(days=2)
def holidays():
    closed={date(2018,12,5),date(2025,1,9)}
    for y in range(2014,2027):
        jan=date(y,1,1)
        if jan.weekday()!=5:closed.add(observed(y,1,1))
        if y>=2022:closed.add(observed(y,6,19))
        closed.update((nth(y,1,0,2),nth(y,2,0,2),gf(y),nth(y,5,0,-1),observed(y,7,4),nth(y,9,0,0),nth(y,11,3,3),observed(y,12,25)))
    return closed
def run():
    pre=json.loads((c.HOME/'Preliminary.json').read_bytes())
    c.need(c.digest((c.HOME/'Preliminary.json').read_bytes())==PROOF,'source check pin')
    with redirect_stdout(io.StringIO()) as trace:
        c.verify(pre['source'],pre['source_sha256'],pre['comparison'],pre['comparison_sha256'],FIX,None)
    c.need(trace.getvalue().strip().splitlines()[-1]==PROOF,'published check changed')
    ds=c.days()
    expected=holidays()
    all_dates=(c.BEGIN+timedelta(days=n) for n in range(1+(c.END-c.BEGIN).days))
    actual=[d for d in all_dates if d.weekday()<5 and d not in expected]
    c.need(actual==ds,'closure formula drift')
    raw=c.supplied(pre['source'],pre['source_sha256'])
    rows,archive=c.extract(raw,ds)
    p=c.parquet.ParquetFile(c.pa.BufferReader(raw))
    source=[c.parse_date(v)for v in p.read(columns=[archive['index']]).to_pydict()[archive['index']]]
    extra=sorted(str(v)for v in source if c.BEGIN<=v<=c.END and v not in set(ds))
    c.need(len(extra)==archive['other_empty_dates'] and set(extra)=={'2026-05-25'},'extra dates')
    c.need(len(pre['above_25_pct'])==1,'flags changed')
    ticker,day,ret=pre['above_25_pct'][0]
    i=ds.index(date.fromisoformat(day))
    j=c.SYMBOLS.index(ticker)
    next_return=(rows[i+1][1][j]/rows[i][1][j]-1)*100
    following_week=(rows[i+5][1][j]/rows[i-1][1][j]-1)*100
    tests=unittest.TestLoader().loadTestsFromModule(test)
    result=unittest.TestResult()
    names=sorted(t.id()for t in list(list(tests)[0]))
    tests.run(result)
    c.need(result.wasSuccessful() and result.testsRun==len(names)==9,'changed tests')
    report=dict(source_check=PROOF,preflight=FIX,checker=c.digest(Path(__file__).read_bytes()),tests=names,
            computed_calendar_matches=len(actual),closure_rows_sans_selected_data=extra,
            extreme_boundary=dict(symbol=ticker,prior=str(ds[i-1]),event=day,next_session=str(ds[i+1]),
                plus_five_sessions=str(ds[i+5]),event_pct=ret,next_return_pct=round(next_return,8),prior_to_five_session_pct=round(following_week,8)),
            scope='Local extraction only. The extreme move requires reported source review.')
    print(c.write('Crosscheck.json',report))
    print(report['extreme_boundary'])
if __name__=='__main__':run()
