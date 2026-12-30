"""Replay independent public stock sources concurrently, without any service or account."""
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import re, json, hashlib, runpy, os, sys, datetime
from decimal import Decimal
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
LABELS={'USA':'dataset/first','TelAviv':'opportunity/first','World':'opportunity/regions/first',
        'Taiwan':'execution/first','History':'dataset/history'}
PRICE_FIELDS=('asof','currency','price','price_kind','prior','prior_asof','settlement_date','date_basis')
def need(test):
    if not test:raise ValueError('Missing evidence or mismatch within the sealed study')
def no(message):raise ValueError('malformed data')
def pairs(p):
    out=dict(p)
    need(len(out)==len(p))
    return out
def read(raw):
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=no)
def encode(x):
    return (json.dumps(x,sort_keys=True,ensure_ascii=True,allow_nan=False,separators=(',',':'))+'\n').encode('ascii')
def sha(b):return hashlib.sha256(b).hexdigest()
def regular(data):
    return [read(x)for x in data.splitlines()if x.strip()]
def once(p,b):
    with p.open('xb') as f:
        f.write(b)
        f.flush()
        os.fsync(f.fileno())
def package(location,names):
    out={}
    for name in names:
        p=(BASE/location/name).resolve()
        need(p.is_relative_to(BASE)and p.is_file()and 0<p.stat().st_size<40000000)
        out[name]=p.read_bytes()
    return out,{location+'/'+k:sha(v) for k,v in out.items()}
def snap(place):
    files,pins=package(place,('source.json','rows.jsonl'))
    rows=regular(files['rows.jsonl'])
    note=read(files['source.json'])
    need(len(rows)==note['rows'] and note['status']in('ok','partial'))
    need(all(r['source']==note['source'] and not r.get('synthetic') and not r.get('fixture') for r in rows))
    need(all(r['symbol'] and r['country'] and r['venue'] and r['name']for r in rows))
    return dict(rows=rows,note=note,pins=pins)
def sectors():
    files,pins=package('sector',('source.json','rows.jsonl','filings.jsonl','sales.jsonl'))
    return dict(sic=regular(files['rows.jsonl']),unknown=regular(files['filings.jsonl']),
                sales=regular(files['sales.jsonl']),note=read(files['source.json']),pins=pins)
def key(row):return row['country'],row['venue'],row['symbol']
def company(row):return row['source'],row['venue'],row['symbol'],row.get('issuer_id')
def index(rows,fn):
    out={fn(r):r for r in rows}
    need(len(out)==len(rows)and None not in out)
    return out
def freeze():
    # Files include the unopened raw rows. A stale or less reliable reference
    # is never used to fill the market evidence for the live screen.
    with ThreadPoolExecutor(max_workers=6)as pool:
        jobs={name:pool.submit(snap,path)for name,path in LABELS.items()}
        fs=pool.submit(sectors)
        buckets={k:v.result()for k,v in jobs.items()}
        filing=fs.result()
    pins={}
    for b in [*buckets.values(),filing]:pins.update(b['pins'])
    lib={}
    for k,name in {'resolve':'routing/regions/identity.py','screen':'ideas/screen.py','latest':'validation/sessions.py'}.items():
        lib[k]=runpy.run_path(str(BASE/name))[k]
        pins[name]=sha((BASE/name).read_bytes())
    pins['routing/identity.py']=sha((BASE/'routing/identity.py').read_bytes())
    base=[r for k,b in buckets.items() if k!='History' for r in b['rows']]
    listings=index(base,key)
    proof=lib['resolve'](base)
    need(len(base)==len(proof)and all(j['listing_id']and not j['duplicate'] and not j['identity_conflict'] and not j['price_conflict']for j in proof))
    first=read((HERE/'Cutoff.json').read_bytes())
    cutoff=first['asof']
    signed={c:lib['latest'](c,cutoff)for c in ('US','IL')}
    dates={k:datetime.datetime.fromisoformat(x['note']['retrieved_utc'].replace('Z','+00:00')) for k,x in buckets.items()}
    dates['Sector']=datetime.datetime.fromisoformat(filing['note']['retrieved_utc'].replace('Z','+00:00'))
    need(all(t<=datetime.datetime.fromisoformat(cutoff.replace('Z','+00:00')) for t in dates.values()))
    owners=index(filing['sic'],company)
    others=index(filing['unknown'],lambda r:r['issuer_id'])
    sales=index(filing['sales'],lambda r:r['issuer_id'])
    history=index(buckets['History']['rows'],key)
    need(set(history)<=set(listings))
    docs=[x['note']for x in buckets.values()]+[filing['note']]
    present=set()
    small=set()
    totals=Counter()
    history_only=Counter()
    data=[]
    for row,info in zip(base,proof,strict=True):
        v=row.copy()
        if v['country']=='US'and row['source']=='us_directory':
            c=company(row)
            ident=row.get('issuer_id')
            if c in owners:
                issuer=owners[c]
                if issuer['status']=='matched':
                    v.update(sector=issuer['sector'],sic=issuer['sic'],industry_basis='filing',filed=issuer['filed'])
                    totals['sector_matched']+=1
                    if ident in sales and v['kind']=='common':
                        s=sales[ident]
                        need(s['currency']=='USD'and s['period']=='2026-06-30'and Decimal(s['revenue_usd'])>0)
                        v.update(revenue_usd=s['revenue_usd'],revenue_period=s['period'],revenue_source=filing['note']['source'])
                        totals['annual_sales_rows']+=1
                        present.add(ident)
                        if Decimal(s['revenue_usd'])<100000000:
                            need(s['below_100m'] is True)
                            small.add(ident)
                            totals['under_100m_rows']+=1
            elif row['kind']=='unknown' and ident in others:
                company_data=others[ident]
                need(company_data['status']=='issuer_only')
                v.update(sector=company_data['sector'],sic=company_data['sic'],industry_basis='issuer_only',filed=company_data['filed'])
                totals['sector_issuer_only']+=1
        if v.get('industry_basis'):v['sector_source']=filing['note']['source']
        if info.get('freshness_conflict'):
            v['timing']='Historical identifier · inactive evidence'
            totals['prior_suspension_or_merger']+=1
        elif row['source'].startswith('openfigi'):v['timing']='Directory only · trading status unknown'
        elif row['price_kind']=='close':
            need(row['country']=='TW'and row['currency']=='TWD' and row['asof']=='2026-12-30')
            v['timing']='30 Dec 2026 · closing file'
        else:v['timing']='No verified market price'
        h=history.get(key(row))
        if h:
            need(row['source']=='us_directory' and row['price']is None and row['kind']==h['kind'])
            need(all(row[k]==h[k]for k in ('name','issuer_id','country','symbol','venue')))
            history_only['linked']+=1
            if h['price'] is not None:
                need(h['price_kind']=='reference'and h['currency']=='USD'and h['asof']<cutoff[:10])
                for k in PRICE_FIELDS:v[k]=h[k]
                v.update(price_source=h['source'],timing='Older SEC reference · estimated session')
                history_only['priced']+=1
                if h['prior']:history_only['adjacent']+=1
        if not v['price']:totals['no_value']+=1
        totals['with_sector']+=int(bool(v.get('sector')))
        data.append(v)
    # Research diagnostics use only original market data. No SEC previous-day
    # values enter the current comparison. Holdings remain in a separate page.
    score=lib['screen'](base,asof=cutoff[:10])
    need(not score['watchlist'] and score['summary']['ranked']==0)
    restored=Counter((v['country'],v['venue'])for v in data)
    totals.update(instruments=len(data),venues=len(restored),country_codes=len(set(k[0]for k in restored)),
                  under_100m_issuers=len(small),annual_sales_issuers=len(present),
                  multiple_market_symbols=sum(n>1 for n in Counter(v['symbol'] for v in data).values()),
                  quotes=sum(v['price_kind']=='close'and bool(v['price'])for v in base),
                  dated_stock_closes=sum(bool(v['price']) and v['kind'] in ('common','adr','reit')for v in base))
    need(present==set(sales))
    doc=dict(mode='observed',generated_utc=cutoff,rows=data,sources=docs,
             related=['Holdings.html','Participation.html','Companies.html','ThreeDays.html','Lab.html'])
    totals=dict(sorted(totals.items()))
    receipt=dict(version=1,files=pins,inputs=len(pins),processors=6,dates=signed,output=sha(encode(doc)),
        retrieved_utc={k:t.isoformat() for k,t in dates.items()},cutoff=cutoff,
        totals=totals,markets=dict(Counter(r['country']for r in base)),kinds=dict(Counter(r['kind']for r in base)),
        price_scope=dict(Counter(r['price_kind']for r in data)),references=dict(history_only),
        current_eligibility=score['summary'],funded=False,orders=0,active_recommendations=0)
    return doc,receipt
if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    a,b=freeze()
    print(b['totals'],b['references'],b['dates'],b['current_eligibility']['ranked'])
    for name,data in [('Listings',a),('Sources',b)]:
        path=HERE/(name+'.json')
        if sys.argv[1:]==['seal']:once(path,encode(data))
        if sys.argv[1:]!=['check']:need(path.read_bytes()==encode(data))
