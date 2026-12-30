"""Classify every original path with a missing daily price. No carried values or returns."""
import sys,collections,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit import audit, DATES, ENDS, SYMS, D, save, as_csv, as_json, get, BASE, sha
from ledger import PATHS, SYMS as ORDER, buy, guard, HERE
def main():
    px,common,holds,div,spl,description=audit(final=True)
    missing={d:sum((d,s)not in px for s in SYMS) for d in DATES}
    exposure=collections.Counter()
    rows=[('period','start','end','path','capital','bp','dates','incomplete_dates','missing_closes','first_gap','last_gap','action_issues_if_held','decision')]
    annual=[('year',start,end)for start,end in zip(ENDS,ENDS[12:])]
    windows=annual+[('continuous',DATES[0],common[-1])]
    check=list(csv.DictReader(io.StringIO((HERE/'independent'/'DiscreteStarts.csv').read_text(encoding='ascii'))))
    guard(len(check)==len(annual)==132,'independent starts')
    signatures=[]
    for t,(kind,start,end) in enumerate(windows):
        scope=DATES[DATES.index(start):DATES.index(end)+1]
        gaps=[d for d in scope if missing[d]]
        guard(gaps,'priceable path found')
        unavailable=sum(missing[d]for d in gaps)
        if kind=='year':
            ref=check[t]
            guard([str(start),str(end),str(len(scope)),str(len(gaps)),str(unavailable),str(gaps[0]),str(gaps[-1])]==
                [ref[key]for key in ('entry','exit','expected_sessions','incomplete_sessions','missing_closes','first_gap','last_gap')],'calendar mismatch')
            signatures.append((len(gaps),str(start),str(end),unavailable))
        for rule,fractions in PATHS.items():
            relevant=set(s for s,w in zip(ORDER,fractions)if w>0)
            issues=[s+' '+str(a)+' '+label for s,a,b,label,context in holds if s in relevant and start<b and end>=a]
            if issues and kind=='year':exposure[rule]+=1
            for cap in (8,40000):
                for bps in (5,20):
                    actual=[s for s,w in zip(ORDER,fractions)if (start,s)in px and buy(D(cap)*w/100,px[start,s],D(bps)/10000)[0]>0]
                    if any((start,s)not in px for s in relevant):
                        issue_text='entry unknown'
                    else:issue_text=' | '.join(v for v in issues if v.split(' ')[0]in actual)
                    rows.append((kind,start,end,rule,cap,bps,len(scope),len(gaps),unavailable,gaps[0],gaps[-1],issue_text,'withheld'))
    guard(len(rows)==2129 and min(signatures)[0]==109,'unavailable annual count')
    receipt=dict(overlapping_annual_starts=132,admitted_annual_starts=0,fewest_missing_days=min(signatures),
                 annual_settings_withheld=2112,continuous_settings_withheld=16,missing_annual_intervals_cross_checked=len(check),
                 annual_action_holds_assuming_positive_exposure=dict(exposure),return_estimates=0,
                 rows_sha256=save('Withheld.csv',as_csv(rows)),method_sha256=sha(get(BASE/'failures.py')))
    print(save('Holds.json',as_json(receipt)))
    print(receipt)
if __name__=='__main__':main()
