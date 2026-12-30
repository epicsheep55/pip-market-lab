"""Recompute first-hour rules on aligned readings and check all public aggregates."""
from values import source, LAB, check, get, ts
from decimal import Decimal
from datetime import datetime, timezone
import csv,json
def csv_rows(p,b):
    return list(csv.DictReader(source(LAB/'teams'/p,b).decode('utf8').splitlines()))
def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%MZ')
def verify(package):
    peaks=csv_rows('bee_peaks/Peaks.csv','bb0f0c65ab942fdcf65fc1ae7ba94a516681f8c33d510654c5180f31914272db')
    hours=csv_rows('bee_peaks/Snapshots.csv','aab73bc4a11d612544b6248ef670957c8942c171453e215413017deb2f8469c6')
    tests=csv_rows('execution20/bee_exit/Decisions.csv','ca9d2f7277ffe42956de9adb5e58f415f25b9795884473edc3b4133b8874100d')
    prev=json.loads(source(LAB/'teams/bee_selection/Results.json','bf3e9a070955f76caea7acc5a28cb1dc788adfebb2db98bc8c3ed62acf29f176'))
    original=package['bees']
    account={k:v['marks'] for k,v in original.items()}
    moments=[t for t,_ in account['total']['ys']]
    check(len(moments)==632 and moments==sorted(set(moments)))
    check({p['series']for p in peaks}==set(account)=={s['series']for s in hours})
    matrix={}
    for item in peaks:
        key=item['series']
        book=account[key];vals=book['ys'];base=book['budget']
        check([t for t,_ in vals]==moments)
        top=max(range(len(vals)),key=lambda i:vals[i][1])
        t,v=vals[top]
        check(item['peak_utc']==iso(t) and int(item['peak'])*10000==v)
        check(int(item['above'])==sum(y>base for _,y in vals))
        check(int(item['giveback'])*10000==v-vals[-1][1])
        same=next(x for x in hours if x['series']==key)
        check(same['hour_utc']==iso(t))
        for k,s in account.items():check(s['ys'][top][1]==int(same[k])*10000)
        out={}
        for rule in ('fixed_1','fixed_2','fixed_5','trail_1'):
            found=[r for r in tests if r['evidence']=='continuous' and r['account']==key and r['rule']==rule]
            check(len(found)==1)
            z=found[0]
            max_seen=0
            for i,(t,x) in enumerate(vals):
                if i and vals[i-1][0]+3600!=t:
                    missing=vals[i-1][0]+3600
                    check(z['status']=='history_gap' and z['stopped_at_first_gap_utc']==iso(missing))
                    check(not any(z[c]for c in ('trigger_utc','needed_next_utc','reading_or_continued_usd','change_before_ai')))
                    out[rule]=dict(missing=missing)
                    break
                max_seen=max(x,max_seen)
                trigger=max_seen*100>=base*101 and x*100<=99*max_seen if rule=='trail_1' else x*100>=base*(100+int(rule[-1]))
                if not trigger:continue
                u,y=vals[i+1]
                check(u==t+3600 and z['status']=='next_mark')
                check(iso(t)==z['trigger_utc'] and iso(u)==z['needed_next_utc'])
                check(all(int(Decimal(z[c])*1000000)==n for c,n in [('trigger_usd',x),('reading_or_continued_usd',y),('change_before_ai',y-base)]))
                out[rule]=dict(signal=[t,x],after=[u,y])
                break
        check(len(out)==4)
        matrix[key]=out
    check(sum('missing'in r for v in matrix.values()for r in v.values())==4)
    combined=account['total']['ys']
    check(sum(y>1000000000 for t,y in combined)==13)
    separate=sum(matrix[k]['fixed_1']['after'][1]for k in ('breezy','bizzy','boozy'))
    check(separate==1027410000)
    # Public-only weekly result was a ratio of two readings. No new fills implied.
    week=dict(account['breezy']['ys'])
    observed=8*Decimal(week[ts('2026-10-16T18:00:00Z')])/Decimal(week[ts('2026-10-09T18:00:00Z')])
    check(format(observed,'.6f')==prev['full_schedule']['compound']['primary']['illustrative_end_usd_from_8']=='7.176886')
    return matrix
