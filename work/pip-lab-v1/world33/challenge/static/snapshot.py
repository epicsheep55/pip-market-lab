"""Independent projection of source evidence into operator Listings. Reads files as data."""
from collections import Counter
from datetime import date
from fractions import Fraction
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
WORLD=HERE.parents[1]
BASE=WORLD/'operator'
e=runpy.run_path(str(HERE.parent/'evidence.py'))
inert,digest,obj,stamp,hashfile=[e[k] for k in ('inert','digest','obj','stamp','hashfile')]
labels=dict(USA='dataset/first',TelAviv='opportunity/first',World='opportunity/regions/first',Taiwan='execution/first',History='dataset/history',Sector='sector')
modules={'routing/identity.py','routing/regions/identity.py','ideas/screen.py','validation/sessions.py'}
older={('IL','XTAE','RADA','BBG00Z2WSFL2'),('CA','XTSE','AXU','BBG000BB9KX2')}
links=['Holdings.html','Participation.html','Companies.html','ThreeDays.html','Lab.html']
approved={
 'snapshot.py':'bcc3b50d2e054077ba9773a862c75e6bfc279ad4d89af6f97c181f05c9c2c9c6',
 'Cutoff.json':'082ef900be6169ee3dd2b244f1f46a8be94287b12a9f78919f38d6e338503c99',
 'Listings.json':'09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21',
 'Sources.json':'8048e331398ce76c6b5c492b30bb18e62965b72d28123cffec25564ec713cc58',
 'filings/report.py':'385c0a7e0b8c4bd0a5e328e648196926020ee4c180c9a3442b372dc9c942ffe5',
 'filings/page.html.in':'80925c797d7fb31d0f93092de9cb8ab194cf6d2ca2e986d2462206a854e3b2d2',
 'filings/page.js':'7c04598412991100a486a559af5c56da68fd3b0296e2d34f8037f3e5b54e5c98',
 'filings/render.py':'6946bf561a6d53461258050dcab2079ea5fad7ff8aead8e6a3695431ef90a1be',
 'filings/Shares.json':'75d83f647ea27f4b220d0a22d0a4830632ad416ba4660322c74ac3ec6f5dba4f'}
def canonical(d):
    return json.dumps(d,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False)
def key(r):return tuple(r[k] for k in ('country','venue','symbol'))
def lines(name):
    return [obj(x) for x in inert(WORLD,name).splitlines()]
def add(t,r):
    k=key(r)
    if k in t:raise ValueError('duplicate key')
    t[k]=r
def project():
    for file,pin in approved.items():
        assert hashfile(BASE,file)==pin,file
    doc=obj(inert(BASE,'Listings.json'),9000000)
    src=obj(inert(BASE,'Sources.json'))
    seal=obj(inert(BASE,'Cutoff.json'))
    assert src['output']==approved['Listings.json']
    assert set(doc)=={'generated_utc','mode','related','rows','sources'} and doc['related']==links and doc['mode']=='observed'
    assert src['cutoff']==doc['generated_utc']==seal['asof']
    instant=stamp(seal['asof'])
    assert src['funded'] is False and src['active_recommendations']==src['orders']==0
    assert src['current_eligibility']['ranked']==src['current_eligibility']['comparable']==0
    paths={f'{d}/{n}' for d in labels.values() for n in ('source.json','rows.jsonl')}|modules|{'sector/filings.jsonl','sector/sales.jsonl'}
    assert len(paths)==src['inputs']==18 and src['files']=={k:hashfile(WORLD,k) for k in paths}
    assert src['processors']==len(labels)==len(doc['sources'])==6
    records,history={},{}
    for k,d in labels.items():
        m=obj(inert(WORLD,f'{d}/source.json'))
        assert m in doc['sources'] and stamp(m['retrieved_utc'])==stamp(src['retrieved_utc'][k])<=instant
        raw=inert(WORLD,f'{d}/rows.jsonl')
        assert digest(raw)==m['hashes']['rows.jsonl']
        items=lines(d+'/rows.jsonl')
        assert len(items)==m['rows']
        if k=='Sector':continue
        for r in items:
            assert r['source']==m['source']
            add(history if k=='History' else records,r)
    by_id={r['issuer_id']:r for r in lines('sector/filings.jsonl')}
    sales={r['issuer_id']:r for r in lines('sector/sales.jsonl')}
    firms={('US',r['venue'],r['symbol']):r for r in lines('sector/rows.jsonl') if r['status']=='matched'}
    assert len(firms)==2779 and len(sales)==61 and len(records)==len(doc['rows'])==11624
    assert history.keys()<=records.keys()
    assert all(r['prior'] is None for r in records.values())
    seen=set()
    counts=Counter()
    for z in doc['rows']:
        ident=key(z)
        assert ident not in seen
        seen.add(ident)
        r=records[ident].copy()
        issuer=r['issuer_id']
        r['timing']='No verified market price'
        y=history.get(ident)
        if y and y['price']:
            assert r['country']=='US' and not r['price'] and y['kind']==r['kind']
            assert (y['issuer_id'],y['name'])==(issuer,r['name'])
            for f in ('price','price_kind','currency','asof','prior','prior_asof','date_basis','settlement_date'):
                r[f]=y[f]
            r.update(price_source='sec_ftd',timing='Older SEC reference · estimated session')
        elif r['price'] is not None:
            assert r['country']=='TW' and r['currency']=='TWD' and r['asof']=='2026-12-30'
            r['timing']='30 Dec 2026 · closing file'
        elif r['source'].startswith('openfigi'):
            legacy=(*ident,r['figi']) in older
            counts['prior_suspension_or_merger']+=int(legacy)
            r['timing']='Historical identifier · inactive evidence' if legacy else 'Directory only · trading status unknown'
        if r['country']=='US':
            sector=firms.get(ident)
            if r['kind']=='unknown':sector=by_id.get(issuer)
            if sector:
                assert sector['issuer_id']==issuer
                mode='issuer_only' if sector['status']=='issuer_only' else 'filing'
                r.update(sector=sector['sector'],sic=sector['sic'],industry_basis=mode,
                         filed=sector['filed'],sector_source='sec_fsds_2026q3')
                counts['sector_issuer_only' if mode=='issuer_only' else 'sector_matched']+=1
                counts['with_sector']+=1
            if issuer in sales and r['kind']=='common':
                sale=sales[issuer]
                r.update(revenue_usd=sale['revenue_usd'],revenue_period=sale['period'],revenue_source='sec_fsds_2026q3')
                counts['annual_sales_rows']+=1
                counts['under_100m_rows']+=int(Fraction(sale['revenue_usd'])<100000000)
        # Exact canonical comparison protects both types and field sets.
        assert canonical(r)==canonical(z)
    counts.update(instruments=len(records),country_codes=len({r['country'] for r in doc['rows']}),
       venues=len({k[:2] for k in records}),multiple_market_symbols=sum(n>1 for n in Counter(k[2] for k in records).values()),
       annual_sales_issuers=len(sales),under_100m_issuers=sum(Fraction(v['revenue_usd'])<100000000 for v in sales.values()),
       quotes=sum(r['price_kind']=='close' for r in doc['rows']),no_value=sum(r['price'] is None for r in doc['rows']),
       dated_stock_closes=sum(r['price_kind']=='close' and r['kind'] in ('common','adr','reit') for r in doc['rows']))
    assert dict(counts)==src['totals']
    for f,k in (('markets','country'),('kinds','kind'),('price_scope','price_kind')):
        assert dict(Counter(x[k] for x in doc['rows']))==src[f]
    assert src['references']==dict(linked=len(history),priced=sum(bool(r['price']) for r in history.values()),
                                    adjacent=sum(bool(r['prior']) for r in history.values()))
    return doc,dict(hashes=approved,external_input_pins=len(paths),cutoff=src['cutoff'],totals=dict(counts),price_scope=src['price_scope'])
if __name__=='__main__':print(json.dumps(project()[1]['totals'],sort_keys=True))
