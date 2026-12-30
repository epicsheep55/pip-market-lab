"""Independent reconstruction of every missing key, hold and eligible start."""
from pathlib import Path
from fractions import Fraction as F
from collections import Counter
import csv,io,sys
from datetime import date
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from diagnostics import inspect,audit_keys,rows_csv,DAYS,ENDS,LOC,SYMBOLS,BASE,BATCHES,RAW,asdate,ALLOCATION,final
from market_source import runtime,check,digest,safe,obj,encode,write_or_check,REV
from action_checks import ratios,quarter,refs_check,SERIES_END
PINS={'BasisReview.json':'0fafaa57faacb32f738693fca97a44f977cb38375f7a320ea8429d1cebbcfc2f',
      'DiscreteSource.json':'48b012c242907f6e570401a04a9d2abc595c0c7eb180f6b2947a40ae82caff82',
      '../discrete/Coverage.json':'71dbf204af9b87188412126a99bdc677ca58b2082248268cd63203c8fb8d2c06',
      '../discrete/RequestLog.json':'3304a9b0617b83166f5ef3d20a01a170b38b963e67a1ab3a4fa32932685bfaa7',
      '../discrete/ActionExceptions.csv':'adc3c8ca57e465b4797e9077a7d1aa5411ad5c45756efbb13a0c8c5a0e8a42f4',
      '../discrete/Differences.csv':'13575b85bc5fdf438f9d20440ce8bb2ddaae662cd88538f3f10d994a2507b6fe',
      '../discrete/Missing.csv':'e8d8f1558cf2f3037e78e71d37061035013ade4d345c22811f875f328c7c1635'}
def parse_csv(b):
    items=csv.reader(io.StringIO(b.decode('ascii')),strict=True)
    next(items)
    return list(items)
def verify_requests(rec,lead):
    check(lead['calls']==rec['total_study_attempts']==14 and lead['received_bytes']==rec['total_observed_bytes']==110377,'calls')
    check(lead['revision']==REV and lead['stops']==['keys_02'],'stopped')
    for (k,r),l in zip(rec['calls'].items(),lead['records'],strict=True):
        expected=dict(name=k,start=r['start'],end=r['end'],nbytes=r['nbytes'],code=r['http'],rows=r.get('rows'),
            status=r['status'],error=r['error'],accepted=r['accepted'],start_sha256=rec['files'][k+'.start'],
            record_sha256=rec['files'][k+'.record'],body_sha256=obj(safe(RAW/(k+'.record')))['sha256'])
        check(l==expected,'record '+k)
    earlier=obj(safe(HERE.parent/'longer/q2026.record'))
    latest=obj(safe(RAW/'keys_02.record'))
    check(earlier['sha256']==latest['sha256'] and earlier['nbytes']==latest['nbytes']==426,'body fingerprint')
    check(not latest['approved'] and latest['categories']==['deadline','exceeded','context'] and not latest['restriction'],'known stop')
    return len(lead['records'])
def eligible(problems,holds):
    rows=[]
    exposure=Counter()
    for a,b in zip(ENDS,ENDS[12:]):
        ds=DAYS[LOC[a]:LOC[b]+1]
        misses=[d for d in ds if d in problems]
        positions={s for d,s in holds if a<d<=b}
        for path,weights in ALLOCATION.items():
            if any(w and s in positions for w,s in zip(weights,SYMBOLS)):exposure[path]+=1
        check(misses,'unexpected complete year')
        rows.append((a,b,len(ds),len(misses),sum(len(problems[d]) for d in misses),min(misses),max(misses),'|'.join(sorted(positions)),'unpriced'))
    check(len(rows)==132,'windows')
    raw=rows_csv('entry,exit,expected_sessions,incomplete_sessions,missing_closes,first_gap,last_gap,action_issues_if_held,result',rows)
    file=write_or_check('DiscreteStarts.csv',raw)
    last=max(d for d in DAYS if d not in problems)
    begin=DAYS[1+max(LOC[d] for d in problems if d<last)]
    short=min(d for d in ENDS if begin<=d<=last)
    return dict(annual_missing=len(rows),annual_priced=0,continuous_priced=False,smallest_annual_gap_days=min(q[3]for q in rows),
                annual_rows=file,action_only_holds_assuming_positive_exposure=exposure,annual_settings_unpriced=len(rows)*16,
                latest_unbroken_start=begin.isoformat(),latest_unbroken_end=last.isoformat(),
                earliest_month_end_in_run=short.isoformat(),sessions_in_run=LOC[last]-LOC[begin]+1)
def check_ratios(rows,tables):
    p=tables['prices']
    sp=tables['splits']
    div=tables['dividends']
    _,series=refs_check(p)
    expected={}
    for k in p:
        info=ratios(k,p,sp,div,series)
        if not info or info[-1]is None:continue
        f,c,a,h,r=info
        left=(a-r)*10000
        right=(h-r)*10000
        low=min(abs(left),abs(right))
        if f!=1 or c or low>1:expected[k]=(f,F(c,BASE),left,right,low)
    check(len(rows)==len(expected),'ratio inventory')
    for day,s,*values in rows:
        f,c,a,h,lo=expected.pop((asdate(day),s))
        n,v,*others=map(F,values)
        check((f,c)==(n,v),'basis units')
        check(all(abs(x-y)<F(1,10**56) for x,y in zip((a,h,lo),others,strict=True)),'exact raw comparison')
    return len(rows)
def check_missing(lead,derived):
    translate={'missing from accepted response':'returned without this quote','request not accepted':'query rejected','not requested':'unrequested'}
    a=sorted((x,y,z,translate[w])for x,y,z,w in parse_csv(derived))
    b=sorted(tuple(r) for r in lead)
    check(a==b and len(a)==len(set(a)),'missing dates or causes')
    return Counter(r[-1]for r in a)
def normalize(v):
    return str(v)
def check_coverage(tables,report,lead,exception_rows,missing,problems):
    summary=report['daily']
    checks=report['pairs']
    check(list(SYMBOLS)==lead['components'] and lead['absent']==missing,'universe or gap')
    check(lead['required_closes']==3*len(DAYS)==summary['missing_or_invalid']+summary['valid_quotes'],'coverage')
    check(lead['accepted_closes']==summary['raw_quotes']==summary['valid_quotes'],'positive prices')
    check(lead['complete_sessions']==summary['complete_sessions'] and lead['incomplete_sessions']==summary['missing_or_invalid_session_count'],'sessions')
    check(lead['last_common_date']==summary['last_complete']and lead['complete_month_ends']==sum(d not in problems for d in ENDS),'calendar bounds')
    check(lead['matched_known_closes']==report['reference_check']['exact_matches']==4,'prior closes')
    check(lead['events']==len(tables['dividends']) and lead['payment_dates']==0 and lead['split_rows']==len(tables['splits']),'action counts')
    check(lead['control_rows']==checks['pairs']and lead['stock_price_daily_gaps_over_1bp']==checks['minimum']['above_one_bp'],'ratios')
    check(lead['source_only_events']==report['action_rows_after_adjusted_cutoff'] and lead['reference_cutoff']==report['adjusted_calendar_end'],'as-of')
    for s in SYMBOLS:
        a=report['affordability'][s]
        b=lead['source'][s]
        ds=[d for d,symbol in tables['prices'] if s==symbol]
        check(a['positive_quotes']==b['closes'] and a['lowest_day']==b['minimum_date'] and F(a['lowest_price'])==F(b['minimum']),'minimum')
        check(str(min(ds))==b['first']and str(max(ds))==b['last'],'bounds')
        check(report['dividends']['counts'][s]==b['events'],'events')
        check(b['unconfirmed_event_dates']==[r[0]for r in report['post_cutoff']if r[1]==s],'single source dates')
        check({bp:r['standalone_8_affordable'] for bp,r in a['per_cost'].items()}==b['fits_eight_dollars'],'affordable')
        diffs=report['by_symbol'][s]
        check(b['checks']==diffs['pairs'] and b['over_1bp']==diffs['minimum']['above_one_bp'] and b['over_10bp']==diffs['minimum']['above_ten_bp'],'rates')
    anomalies=[]
    for issue in report['split_conflicts']:
        n,d=issue['reported']
        anomalies.append([issue['ticker'],issue['day'],issue['day'],'unverified split',str(F(n)/F(d))])
    for s,y,q in report['dividends']['missing_quarters']:
        ds=[d for d in DAYS if quarter(d)==(y,q)]
        anomalies.append([s,str(min(ds)),str(max(ds)),'quarterly dividend count',f'{y} Q{q} count 0'])
    check(sorted(lead['disputed_or_missing'])==sorted(anomalies)==sorted(exception_rows),'exclusions')
def main():
    runtime()
    files={k:safe((HERE/k).resolve())for k in PINS}
    check({k:digest(b)for k,b in files.items()}==PINS,'pins')
    rec,tables=audit_keys()
    final(rec)
    report,problems,holds,items=inspect(rec,tables)
    report.update(source=PINS['DiscreteSource.json'],files={k:digest(b)for k,b in items.items()})
    check(encode(report)==files['BasisReview.json'],'independent repeat')
    calls=verify_requests(rec,obj(files['../discrete/RequestLog.json']))
    gaps=check_missing(parse_csv(files['../discrete/Missing.csv']),items['MissingCloses.csv'])
    count=check_ratios(parse_csv(files['../discrete/Differences.csv']),tables)
    check_coverage(tables,report,obj(files['../discrete/Coverage.json']),parse_csv(files['../discrete/ActionExceptions.csv']),gaps,problems)
    out=dict(pins=PINS,source=digest(safe(Path(__file__))),requests_matched=calls,identical_body_digest_on_both_stops=True,
        original_error_body_available=False,missing_rows_matched=sum(gaps.values()),gaps=gaps,compared_action_ratios=count,
        compared_all_coverage_metrics=True,all_ratio_checks=report['pairs']['pairs'],ratio_match_tolerance_bp='1e-56',
        eligibility=eligible(problems,holds),disagreements=0)
    print(write_or_check('CoverageMatch.json',encode(out)))
if __name__=='__main__':main()
