"""Pip's local stock review. Twelve concurrent research roles, no order or account code."""
from __future__ import annotations
from collections import defaultdict, Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import json, runpy, sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
STAMP = '2026-12-30T16:10:00Z'
TEAMS = ('dataset','opportunity','robustness','execution','costs')
VALID = {'checked','gap','context','stop'}
KINDS = {'common','adr','reit'}
ISSUES = ('halt','risk','legal','regulatory')
def need(ok, message='Decision evidence failed'):
    if not ok:raise ValueError(message)
def encoded(data):
    return (json.dumps(data,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+'\n').encode('ascii')
def pinned():
    raw=(HERE/'Inputs2.json').read_bytes()
    need(sha256(raw).hexdigest()==PIN)
    paths=json.loads(raw)
    for f,digest in paths.items():
        p=(LAB/f)
        need(p.is_file() and p.resolve()==p and sha256(p.read_bytes()).hexdigest()==digest)
    return paths
def amount(x):
    if not isinstance(x,str) or len(x)>25 or x.count('.')>1 or not x.replace('.','').isdecimal() or not x.isascii():
        return None
    n=Decimal(x)
    return n if n>0 else None
def read(file):
    return json.loads((LAB/file).read_bytes())
def stamp(s):
    need(type(s) is str and s.endswith('Z'))
    return datetime.fromisoformat(s)
def tident(row):
    return tuple(row[k] for k in ('country','venue','symbol'))+(row['issuer_id'] if row['country']=='US' else row['figi'],)
def event_ident(r):
    return tuple(r[k] for k in ('country','venue','symbol','instrument_id'))
def result(state,detail):
    need(state in VALID and isinstance(detail,str) and len(detail)>3)
    return {'state':state,'detail':detail}
@dataclass(frozen=True)
class Case:
    listing:dict
    reports:tuple
    macro:tuple
    schedule:dict
    observer:str
    asof:str
    window:dict
    matched:bool
    @property
    def key(self):
        return tident(self.listing)
    @property
    def event(self):
        return self.reports[0]
    @property
    def age(self):
        return (stamp(self.asof).date()-date.fromisoformat(self.event['published_date'])).days
def identity(c):
    name=c.key[1]+' · '+c.key[2]
    if not c.matched:return result('stop','This issuer and venue did not match a unique directory record.')
    if c.listing['kind'] not in KINDS:
        return result('stop',name+' matches the issuer. The exact security type is unconfirmed.')
    return result('checked',name+' matches an exact identifier and share type. Active trading status is separate.')

def document(c):
    n=len(c.reports)
    if any(v['state']!='current' for v in c.reports):return result('stop','A superseded document needs to be replaced.')
    if c.event['category']=='halt':return result('context','Exchange bulletin observed once. Its rotating feed cannot reproduce the original item.')
    if c.event['category']=='filing':return result('context','One dated SEC annual filing. Later amendments were not checked.')
    if not all(urlparse(e['url']).scheme=='https' and e['fact'] and e['source'] for e in c.reports):
        return result('stop','Source verification is incomplete.')
    return result('checked',str(n)+' primary '+('disclosure' if n==1 else 'disclosures')+' in the sample. No linked correction appeared here.')

def publication(c):
    primary=c.event
    if any(stamp(e['available_utc'])>stamp(c.asof) for e in c.reports):
        return result('stop','A document arrived after this review.')
    if primary['published_utc'] is None:
        return result('context','Only the publication date is confirmed. Start any later test from observation time.')
    if stamp(primary['published_utc'])>stamp(primary['available_utc']):
        return result('stop','Publication time conflicts with observation time.')
    return result('checked','Release timestamp supported. Earlier market moves cannot be credited to Pip.')

def catalyst(c):
    if c.event['category'] in ISSUES:return result('stop','The disclosure raises a risk that requires independent resolution.')
    if c.age<0:return result('stop','The source date is in the future.')
    if c.age>=90:return result('context','Archived statement, '+str(c.age)+' calendar days old at review.')
    if c.age>=7:return result('context','Relevant background, outside the seven-date attention window.')
    return result('checked','Within the last seven calendar dates. Check the original numbers before drawing any conclusion.')

def business(c):
    row=c.listing
    if row.get('revenue_usd') and row.get('revenue_period'):
        revenue=amount(row['revenue_usd'])
        if revenue is not None:
            return result('context',f"Annual sales of \u0024{revenue:,.0f} for {row['revenue_period']}. One period cannot show a surprise or earnings quality.")
    if any(x['category']=='earnings' for x in c.reports):
        return result('gap','Results were reported. A dated pre-release expectation and comparable prior figures are missing.')
    if row.get('industry_basis')=='filing' and row.get('sector'):
        return result('context',row['sector']+' industry identified. No comparable earnings or cash flow series.')
    return result('gap','Verify the income statement, cash generation and pending dilution for this company.')

def exchange(c):
    if any(x['category']=='halt' for x in c.reports):
        return result('stop','A halt was reported. A posted reopening time cannot establish that trading resumed.')
    if 'inactive evidence' in c.listing.get('timing',''):return result('stop','Historical inactivity evidence.')
    if any(x['category']=='capital' for x in c.reports):
        return result('gap','The capital change needs a current share count, corporate action and exchange-status check.')
    return result('gap','No complete status and corporate-action feed. Silence cannot rule out an interruption.')

def clock(c):
    w=c.window
    if w.get('status')!='scheduled' or not w.get('start_utc') or stamp(w['start_utc'])<=stamp(c.observer):
        return result('stop','There is no confirmed full session after receipt in the calendar.')
    if c.key[0]=='IL':return result('checked',f"{w['day']} from {w['start_utc'][11:16]} UTC at the earliest to {w['end_utc'][11:16]} UTC. The specific share can open later.")
    return result('checked',f"First complete scheduled session after review is {w['day']} from {w['start_utc'][11:16]} to {w['end_utc'][11:16]} UTC. No fill assumed.")

def backdrop(c):
    country=c.key[0]
    cal=c.schedule
    date_label=cal.get('announcement_date') or cal.get('meeting_start')
    if not c.macro or not date_label:return result('gap','No verified policy context for this market.')
    if date_label<=c.asof[:10]:return result('gap','The scheduled date needs a current outcome.')
    name='Federal Reserve' if country=='US' else 'Bank of Israel'
    return result('context',f'{name} calendar from {date_label}. Compare the stock with its sector and the local index.')

def relative(c):
    if c.listing.get('price_kind')=='reference':
        return result('gap','The SEC value is historical. A matched two-day comparison with the local index is unavailable.')
    if c.listing.get('price_kind')=='close' or c.listing.get('price'):
        return result('stop','Unexpected dated price in the fixed research set. Require an independent comparison.')
    return result('gap','Two closing prices for this stock and its local benchmark are missing.')

def liquidity(c):
    venue=c.key[1]
    if c.listing.get('volume') is not None:
        return result('gap','Volume alone cannot show the bid, ask or depth on both sides.')
    return result('gap',venue+' has no dated order book in this snapshot. A market price alone cannot establish an executable exit.')

def expense(c):
    if c.key[0]=='IL':
        return result('gap','Check share units, agorot, both currency conversions, minimum order and both commissions against $8.')
    if c.listing.get('kind')=='adr':return result('gap','Confirm the receipt ratio, custody charges, minimum order and round-trip costs against $8.')
    return result('gap','No verified fractional access, tradable minimum or complete round-trip cost against $8.')

def downside(c):
    if any(e['category'] in ISSUES for e in c.reports):
        return result('stop','Hold further action until the primary risk notice is independently resolved.')
    if any(len(e['listings'])>1 for e in c.reports):
        return result('gap','Check total issuer exposure across share classes and venues. A costed exit is still missing.')
    if any(x['category']=='earnings' for x in c.reports):
        return result('gap','Check earnings gaps and overnight loss scenarios. There is no independently costed exit.')
    return result('gap','Size, gap risk, shared exposure and a costed exit still need proof.')

ROLES=(
    ('identity','Listing identity',identity),('source','Source review',document),('clock','Publication time',publication),
    ('event','Event relevance',catalyst),('business','Business results',business),('status','Trading status',exchange),
    ('session','Market hours',clock),('macro','Market context',backdrop),('relative','Index comparison',relative),
    ('liquidity','Spread and depth',liquidity),('cost','Cost and access',expense),('risk','Downside and exit',downside))
def safe(job):
    c,(key,title,fn)=job
    try:
        assessment=fn(c)
        need(assessment['state'] in VALID)
    except Exception:
        assessment=result('stop','This check failed. Recheck its source before continuing.')
    return {'id':key,'name':title,**assessment}
def evaluate(cases):
    # Checks share evidence and run together. No ballot can override a missing prerequisite.
    jobs=[(c,role) for c in cases for role in ROLES]
    with ThreadPoolExecutor(max_workers=12,thread_name_prefix='stock-review') as pool:
        reports=list(pool.map(safe,jobs))
    output=[]
    for i,c in enumerate(cases):
        checks=reports[i*12:i*12+12]
        need(len(checks)==len({v['id'] for v in checks})==12)
        blocks=[v['id'] for v in checks if v['state']=='stop']
        gaps=[v['id'] for v in checks if v['state']=='gap']
        stage='risk_hold' if blocks else 'archive' if c.age>=90 else 'investigate' if c.age<7 else 'context'
        output.append(dict(country=c.key[0],venue=c.key[1],symbol=c.key[2],kind=c.listing['kind'],
            issuer=c.event['issuer'],sector=c.listing.get('sector'),latest=c.event['id'],
            documents=[d['id'] for d in c.reports],age=c.age,stage=stage,
            checks=checks,blocks=blocks,gaps=gaps,session=c.window,research_only=True,orders=0,
            ready_to_trade=False,first_considered_utc=c.observer))
    return output

PIN='43a909e7a1f22ce2aab9dadde5c78d9eb026c8456aa6ee0dc11f7ff7cd7d94c7'
def load_cases():
    pins=pinned()
    news=LAB/'news33'
    audit=runpy.run_path(str(news/'evidence50/timeline.py'))['audit']
    resolve=runpy.run_path(str(news/'routing/identity.py'))['resolve']
    session=runpy.run_path(str(HERE.parent/'windows/windows.py'))['session_window']
    inventory=read('world33/operator/Listings.json')
    summary=read('world33/operator/Sources.json')
    rows=inventory['rows']
    all_keys=defaultdict(list)
    for r in rows:
        if r['country'] in ('US','IL'):
            all_keys[tident(r)].append(r)
    cal={x['issuer']:x for x in read('news33/costs/Calendar.json')}
    original=[]
    lane={}
    for team in TEAMS:
        for d in read('news33/'+team+'/Events.json'):
            original.append(d)
            lane.setdefault(d['id'],team)
    timeline=audit(original,STAMP)
    first={a['id']:a for a in timeline}
    all_docs={}
    for e in original:
        a=first[e['id']]
        if e['seen_utc']==a['available_utc']:
            all_docs[e['id']]={**e,**a,'lane':lane[e['id']]}
    need(len(all_docs)==len(timeline))
    attached=defaultdict(list)
    for d in all_docs.values():
        orig=next(r for r in original if r['id']==d['id'])
        links=resolve(orig,rows)
        need(len(links)==len(set(links)) and bool(links)==(d['category']!='macro'))
        if d['state']=='current':
            for key in links:
                need(len(all_keys[key])==1)
                attached[key].append(d)
    context={d['issuer']:d for d in all_docs.values() if d['category']=='macro' and d['state']=='current'}
    cases=[]
    for k,events in sorted(attached.items()):
        issuer='Federal Reserve' if k[0]=='US' else 'Bank of Israel'
        calendar=cal[issuer]
        broader=context[issuer]
        required=[inventory['generated_utc'],broader['available_utc'],calendar['seen_utc'],*[e['available_utc'] for e in events]]
        need(all(stamp(t)<=stamp(STAMP) for t in required))
        # Never backdate research to the publication or to a prior potential session.
        observation=STAMP
        need(summary['cutoff']==inventory['generated_utc'])
        window=session(k[0],observation)
        events.sort(key=lambda x:(x['published_date'],x['available_utc'],x['id']),reverse=True)
        row=all_keys[k][0]
        need(k==tident(row) and all(k in {event_ident(l) for l in e['listings']} for e in events))
        cases.append(Case(row,tuple(events),(broader,),calendar,observation,STAMP,window,True))
    return cases,sorted(all_docs.values(),key=lambda x:(x['published_date'],x['id']),reverse=True),list(cal.values())
def build():
    cases,docs,calendar=load_cases()
    listings=evaluate(cases)
    by_stage=Counter(r['stage'] for r in listings)
    flags=Counter(s['state'] for r in listings for s in r['checks'])
    measures=dict(events=len(docs),distinct_issuers=len({d['issuer'] for d in docs if d['listings']}),company_events=sum(bool(d['listings']) for d in docs),
        timed=sum(d['published_utc'] is not None for d in docs),market=sum(not d['listings'] for d in docs),
        sources=len(set(d['url'] for d in docs)),links=sum(len(e['listings']) for e in docs),
        listings=len(listings),countries=dict(Counter(x['country'] for x in listings)),stages=dict(by_stage),
        checks=sum(flags.values()),states=dict(flags),roles=len(ROLES),orders=0,qualified_exits=0,real_earnings_verified=False)
    need(measures['checks']==len(ROLES)*len(listings))
    return dict(version=1,asof=STAMP,scope='fixed_private_research',summary=measures,events=docs,calendar=calendar,
                stocks=listings,rank_rule='No vote total. Warnings stay visible. A clean source does not establish opportunity or execution.',
                live_authority=False)
if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    need(sys.argv[1:] in (['check'],['seal'],[]))
    data=build()
    print(data['summary'])
    dst=HERE/'StockReview.json'
    if sys.argv[1:]==['seal']:
        with dst.open('xb') as sink:sink.write(encoded(data))
    if sys.argv[1:]!=['check']:need(dst.read_bytes()==encoded(data))
