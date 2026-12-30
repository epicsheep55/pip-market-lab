"""Read recorded lab evidence only. Source metadata never acts as a fetch instruction."""
from collections import Counter
from datetime import timedelta
from pathlib import Path
import json
import re
import runpy

HERE=Path(__file__).resolve().parent
WORLD=HERE.parent
g=runpy.run_path(str(HERE/'guard.py'))
grab=lambda key:g[key]
digest,obj,stamp,must,number,validhash,spacing=[grab(k) for k in ('digest','obj','stamp','must','number','validhash','spacing')]
SOURCES=g['SOURCES']
FACTS={'dataset':{SOURCES['us'],SOURCES['sec']},
       'execution':{SOURCES['twse'],'https://data.gov.tw/en/datasets/11549','https://data.gov.tw/dataset/11549'},
       'opportunity':{SOURCES['xtae'],'https://www.openfigi.com/api/documentation',
                      'https://www.openfigi.com/about/exchange-codes'}}
def inert(base,rel,cap=38000000):
    """No drive names, links, directory escapes, absolute paths or alternate streams."""
    must(type(rel)is str and re.fullmatch('[a-zA-Z0-9._/-]+',rel) and
         all(s not in ('','.','..') for s in rel.split('/')),'unsafe_path')
    p=base
    for s in rel.split('/'):
        p=p/s
        must(not p.is_symlink() and not p.is_junction(),'aliased_path')
    must(p.resolve().is_relative_to(base.resolve()) and p.is_file() and p.stat().st_size<=cap,'unsafe_file')
    return p.read_bytes()

def get(base,rel):
    return obj(inert(base,rel,1048576),1048576)
def hashfile(base,rel):
    return digest(inert(base,rel))
def denominators(rows):
    kinds,dates,countries,marks=Counter(),Counter(),Counter(),Counter()
    counts=Counter()
    for b in rows.split(b'\n'):
        if not b:continue
        r=obj(b)
        kinds[r['kind']]+=1
        dates[r['asof'] or 'undated']+=1
        countries[r['country']]+=1
        marks[r['price_kind']]+=1
        for f in ('price','volume','prior','prior_asof','currency'):
            counts[f]+=int(r[f] is not None)
    return dict(kind=dict(kinds),effective=dict(dates),country=dict(countries),price_kind=dict(marks),present=dict(counts))

def package(team,approved=None):
    base=WORLD/team/'first'
    a,b=[inert(base,s) for s in ('source.json','rows.jsonl')]
    m=obj(a,1048576)
    counts=g['inspect_package'](a,b,approved or FACTS[team],(digest(a),digest(b)))
    must(m['hashes']['rows.jsonl']==digest(b),'rows_digest')
    for rel,expected in m['hashes'].items():
        if team=='execution' and rel=='bulk.bin':
            must(m['capture_directory']=='twse/diagnostic','diagnostic_provenance')
            rel='twse/diagnostic/bulk.bin'
        must(hashfile(base,rel)==expected,'input_digest')
    return dict(source=m['source'],status=m['status'],receipt=digest(a),rows_digest=digest(b),rows=m['rows'],
                files_checked=len(m['hashes']),kinds=counts,details=denominators(b))

def us():
    first=WORLD/'dataset/first'
    d=first/'inputs'
    summary=get(first,'source.json')
    times=[]
    for name,src,fn,cap in [('nasdaq','us','nasdaq.txt',2000000),('sec','sec','sec.json',3000000)]:
        x=get(d,name+'.receipt.json')
        must(x['url']==SOURCES[src] and x==summary['components'][name],'endpoint')
        b=inert(d,fn,cap)
        must(x['http']==200 and x['outcome']=='received' and x['bytes']==len(b) and x['sha256']==digest(b),'US_capture')
        times.extend([stamp(x['started_utc']),stamp(x['retrieved_utc'])])
    must(times==sorted(times),'US_sequence')
    h=WORLD/'dataset/history'
    y=get(h,'input.receipt.json')
    projection=inert(h,'projection.jsonl',18000000)
    must(y['url']==SOURCES['settlement'] and y['http']==200 and y['outcome']=='received','archive_origin')
    must(y['bytes']<=3000000 and validhash(y['sha256']) and y['projection_sha256']==digest(projection),'history_digest')
    must(y['projected']==projection.count(b'\n') and times[-1]<=stamp(y['started_utc'])<=stamp(y['retrieved_utc']),'history')
    assert spacing([times[-2],stamp(y['started_utc'])],10,1)
    return dict(directory_requests=2,sec_history_requests=1,projected=y['projected'],history_digest=hashfile(h,'input.receipt.json'),
                first_to_second_sec_start_s=int((stamp(y['started_utc'])-times[-2]).total_seconds()),
                compressed_source_replayable=False)

def il():
    base=WORLD/'opportunity/first'
    info=get(base,'source.json')
    raw=get(base,'evidence/receipt.json')
    must(raw['query']==info['query']==dict(includeUnlistedEquities=False,marketSecDes='Equity',
                                          micCode='XTAE',securityType='Common Stock'),'query')
    must(raw['query']['includeUnlistedEquities'] is False,'listing_flag')
    pages=raw['pages']
    must(number(raw['calls']) and 1<=len(pages)==raw['calls']<=12 and raw['stop']=='end','page_count')
    start=stamp(raw['started_utc'])
    end=stamp(raw['retrieved_utc'])
    must(start<=end<=start+timedelta(seconds=170),'elapsed')
    times=[]
    total=0
    for i,p in enumerate(pages,1):
        expected=f'page-{i:02}.json'
        must(p['file']==expected and number(p['bytes']) and 0<p['bytes']<=262144,'page_size')
        body=inert(base,'evidence/'+expected,300000)
        must(validhash(p['response_sha256']) and p['stored_sha256']==digest(body),'page_hash')
        body=obj(body,300000)
        must(set(body)=={'data','total','more'} and body['more'] is (i<len(pages)),'cursor_retained')
        must(p['total']==body['total']==info['observed_records'],'count_drift')
        must(0<len(body['data'])==p['records']<=100,'page_rows')
        total+=len(body['data'])
        times.append(stamp(p['received_utc']))
    must(times==sorted(times) and start<=times[0] and times[-1]<=end,'chronology')
    must(spacing(times,5,60),'observed_rate')
    must(total==info['rows']+sum(info['excluded'].values())==info['observed_records'],'dropped_rows')
    return dict(pages=len(pages),seen=total,excluded=info['excluded'],retained=info['rows'],
                completion_gaps_s=[int((b-a).total_seconds()) for a,b in zip(times,times[1:])],
                wall_s=int((end-start).total_seconds()),original_page_bodies_retained=False,
                all_ip_traffic_observed=False,per_request_start_recorded=False)

def tw():
    base=WORLD/'execution/first/twse'
    first=get(base,'request.json')
    second=get(base,'diagnostic/request.json')
    must(first['source_url']==second['source_url']==SOURCES['twse'],'tw_endpoint')
    must(first['status']=='unavailable' and first['error']=='URLError' and 'http_status' not in first,'first_failure')
    must(stamp(first['requested_utc'])<=stamp(first['retrieved_utc'])<=stamp(second['requested_utc'])<=stamp(second['retrieved_utc']),'tw_sequence')
    must(second['status']=='captured' and second['http_status']==200 and second['mime']=='text/csv','tw_type')
    must(first['redirects']==second['redirects']==0,'tw_redirect')
    raw=inert(base,'diagnostic/bulk.bin',2000000)
    must(second['bytes']==len(raw) and second['sha256']==digest(raw),'tw_file')
    return dict(first_digest=hashfile(base,'request.json'),diagnostic_digest=hashfile(base,'diagnostic/request.json'),
                attempts=2,successful_files=1,initial_error='URLError',diagnostic=second['retrieved_utc'])

def fx():
    d=WORLD/'costs/first'
    x=get(d,'Receipt.json')
    raw=inert(d,'ecb.xml',262144)
    must(x['http']==200 and x['url']==SOURCES['fx'] and x['bytes']==len(raw) and x['sha256']==digest(raw),'fx_receipt')
    must(b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper(),'unexpected_declaration')
    return dict(digest=hashfile(d,'Receipt.json'),requests=1,received_time_known=False,role='reference_only')

def inputs():
    fi=WORLD/'execution/first/fi'
    unavailable={}
    for rel in ('request.json','q2/request.json'):
        m=get(fi,rel)
        must(m['source_url'].startswith('https://www.fi.se/FondInnehavLista/download?filnamn=Fondinnehav_2026Q'),'fi_scope')
        must(m['http_status']==404 and m['redirects']==1 and m['status']=='unavailable','fi_outcome')
        unavailable[rel]=hashfile(fi,rel)
    return dict(us=us(),il=il(),tw=tw(),ecb=fx(),fi_unavailable=unavailable)
if __name__=='__main__':
    print(json.dumps(inputs(),sort_keys=True))
