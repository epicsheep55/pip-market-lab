"""Additional regional and industry evidence, include all observed requests in rate checks."""
import csv
from collections import Counter
from datetime import timedelta
import json
from pathlib import Path
import runpy
from io import StringIO

HERE=Path(__file__).resolve().parent
WORLD=HERE.parent
e=runpy.run_path(str(HERE/'evidence.py'))
get,inert,digest,obj,stamp,spacing,hashfile,number,validhash=[e[x] for x in ('get','inert','digest','obj','stamp','spacing','hashfile','number','validhash')]

def regions():
    d=WORLD/'opportunity/regions/first'
    m=get(d,'source.json')
    p=get(d,'evidence/receipt.json')
    original=get(WORLD/'opportunity/first','evidence/receipt.json')
    calls=p['calls']
    sequence='XLON XTKS XTSE BVMF XJSE XPAR XASX XMEX XETR XHKG XNSE XMIL XSHG XAMS XSES XSWX'.split()
    assert sequence==p['venues']==[c['mic'] for c in calls]
    assert p['source']==m['source']=='openfigi_regions' and p['stop']=='end'
    assert p['plan_sha256']==m['plan_sha256']==hashfile(d.parent,'Plan.md')
    begin=stamp(p['started_utc'])
    finish=stamp(p['retrieved_utc'])
    delay=begin-stamp(original['retrieved_utc'])
    assert delay>timedelta(seconds=60) and begin<finish<=begin+timedelta(seconds=360)
    total=continued=0
    starts=[]
    end=None
    records={}
    for c in calls:
        mic=c['mic']
        assert c['query']==dict(original['query'],micCode=mic)
        assert c['query']['includeUnlistedEquities'] is False and c['file']==mic+'.json'
        assert validhash(c['response_sha256']) and number(c['bytes']) and c['bytes']<=262144
        assert number(c['sent_ms']) and number(c['received_ms']) and c['received_ms']>=c['sent_ms']
        if end is not None:assert c['sent_ms']>=end+13000
        end=c['received_ms']
        starts.append(begin+timedelta(milliseconds=c['sent_ms']))
        assert begin<=stamp(c['sent_utc'])<=stamp(c['received_utc'])<=finish
        raw=inert(d,'evidence/'+mic+'.json',320000)
        assert c['stored_sha256']==digest(raw)
        body=obj(raw,320000)
        assert set(body)=={'data','total','more'} and body['more'] is c['more']
        assert len(body['data'])==c['records']<=100 and body['total']==c['total']
        total+=len(body['data'])
        continued+=int(body['more'])
        for r in body['data']:records[(mic,r.get('figi'))]=r
    retained=Counter()
    classes=set()
    for b in inert(d,'rows.jsonl').splitlines():
        r=obj(b)
        source=records[(r['venue'],r['figi'])]
        assert source['ticker']==r['symbol'] and source['name']==r['name']
        assert source['shareClassFIGI']==r['shareclass_figi']
        assert source['exchCode'] in m['venues'][r['venue']]['expected_codes']
        classes.add(r['shareclass_figi'])
        retained[r['venue']]+=1
    assert spacing(starts,5,60)
    assert total==m['observed_records']
    return dict(observed=total,retained=sum(retained.values()),share_classes=len(classes),
                accepted_venues=len(retained),empty=[c['mic'] for c in calls if not c['records']],
                offered_another_page=continued,post_count=len(calls),after_tlv_completion_s=int(delay.total_seconds()),
                peak_per_60s=max(sum(t<=x<t+timedelta(minutes=1) for x in starts) for t in starts))

def industry():
    s=WORLD/'sector'
    m=get(s,'source.json')
    spec={
      'Index.json':'https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets',
      'SicTable.json':'https://www.sec.gov/search-filings/standard-industrial-classification-sic-code-list',
      'Archive.json':'https://www.sec.gov/files/dera/data/financial-statement-data-sets/2026q3.zip'}
    starts=[stamp(get(WORLD/'dataset/first/inputs','sec.receipt.json')['started_utc']),
            stamp(get(WORLD/'dataset/history','input.receipt.json')['started_utc'])]
    starts.extend(stamp(get(WORLD/'operator/filings/first',code+'.json')['requested']) for code in ('EIS','ISRA','VT','ACWI'))
    for fn,link in spec.items():
        f=get(s,fn)
        assert f['url']==link and f['result']=='received' and f['http']==200 and validhash(f['sha256'])
        assert number(f['bytes']) and 0<f['bytes']<=f['cap']<=120000000
        starts.append(stamp(f['started_utc']))
        assert starts[-1]<=stamp(f['retrieved_utc'])
    assert spacing(starts,10,1)
    for name,pin in m['hashes'].items():
        assert hashfile(s,name)==pin
    flags=[]
    for name in ('sub.csv','facts.csv','lines.csv'):
        records=csv.reader(StringIO(inert(s,name).decode('utf-8','strict')),strict=True)
        cols=next(records)
        assert len(cols)==len(set(cols))
        for rec in records:
            assert len(rec)==len(cols)
            if any(v.lstrip().startswith(('=','+','-','@')) for v in rec):flags.append(name)
    listed={}
    for b in inert(WORLD/'dataset/first','rows.jsonl').splitlines():
        z=obj(b)
        listed[(z['venue'],z['symbol'])]=(z['issuer_id'],z['kind'])
    statuses=Counter()
    seen=set()
    for b in inert(s,'rows.jsonl').splitlines():
        r=obj(b)
        key=(r['venue'],r['symbol'])
        assert key not in seen and listed[key]==(r['issuer_id'],r['kind'])
        seen.add(key)
        statuses[r['status']]+=1
    assert len(seen)==m['rows'] and dict(statuses)==m['counts']['listing_status']
    return dict(sec_observed_starts=len(starts),source_digest=hashfile(s,'source.json'),
                files_checked=len(m['hashes']),csv_rows_with_formula_prefix=len(flags),
                linked_directory_rows=len(seen),statuses=dict(statuses),source_archive_retained=False,
                compressed_bytes=m['archive']['bytes'],peak_observed_sec_starts_in_1s=max(sum(t<=v<t+timedelta(seconds=1) for v in starts) for t in starts))
def verify():
    return dict(regions=regions(),industry=industry())
if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
