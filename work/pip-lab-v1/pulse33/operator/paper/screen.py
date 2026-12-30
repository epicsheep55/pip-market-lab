"""Offline-only stock and tagged news screen. Never asks for private inputs."""
from pathlib import Path
from decimal import Decimal as D
from hashlib import sha256
from fractions import Fraction
from collections import Counter
import json, re, runpy, sys

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'iex.py'
def need(condition,message):
    if not condition: raise ValueError(message)
def sha(p): return sha256(p.read_bytes()).hexdigest()
need(sha(SOURCE)=='5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6','Roster has changed')
rules=runpy.run_path(str(SOURCE))
clock=rules['count_ns']
second=1_000_000_000
roster=list(rules['SYMBOLS'])
review=rules['REVIEW_ONLY']
def load(name):
    return rules['decode']((HERE/name).read_bytes())
def printout(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=True,allow_nan=False,indent=2)+'\n'

def news(page,seen,asof):
    need(type(page)is dict and type(page.get('more'))is bool and type(page.get('news'))is list and len(page['news'])<=50,'Missing news coverage')
    need(type(seen)is int and type(asof)is int and 0<seen<=asof,'News after selection')
    tags={s:0 for s in roster}
    invalid=set()
    versions={}
    groups={}
    partial=page['more'] or len(page['news'])>=50
    omitted=duplicates=aged=unrelated=0
    publishers=Counter()
    for item in page['news']:
        if type(item)is not dict or type(item.get('id'))is not int or not 0<item['id']<2**63:
            omitted+=1
            continue
        key=item['id']
        try:
            source=item['source']
            need(type(source)is str and source in ('benzinga','fiscal.ai'),'Unknown publisher')
            created,updated=clock(item['created_at']),clock(item['updated_at'])
            need(0<created<=updated<=seen,'Inconsistent dates')
            names=item['symbols']
            need(type(names)is list and 1<=len(names)<=256 and all(type(x)is str and re.fullmatch(r'[A-Z0-9.:-]{1,18}',x) for x in names),'Unverified symbols')
            members=tuple(sorted(set(names)))
            sig=(source,created,updated,members)
            bucket=versions.setdefault(key,set())
            if sig in bucket:duplicates+=1
            bucket.add(sig)
        except (TypeError,KeyError,ValueError,OverflowError,OSError):
            invalid.add(key)
            omitted+=1
    for key,versions_for_id in versions.items():
        origins={(s,c) for s,c,u,m in versions_for_id}
        moments={u for s,c,u,m in versions_for_id}
        if len(origins)!=1 or len(moments)!=len(versions_for_id):
            invalid.add(key)
            omitted+=len(versions_for_id)
            continue
        groups[key]={'origin':next(iter(origins)),'revs':{u:m for s,c,u,m in versions_for_id}}
    for key,g in groups.items():
        if key in invalid:continue
        src,created=g['origin']
        if asof-created>86400*second:
            aged+=1
            continue
        symbols=set(g['revs'][max(g['revs'])]).intersection(tags)
        if not symbols:
            unrelated+=1
            continue
        publishers[src]+=1
        for symbol in symbols:tags[symbol]+=1
    return dict(received=len(page['news']),observed=sum(publishers.values()),publishers=dict(publishers),
                tags=tags,omitted=omitted,older=aged,unrelated=unrelated,invalid_ids=len(invalid),duplicate_revisions=duplicates,
                complete_page=not (partial or omitted or invalid))

def validate(d,mode):
    need(mode in ('entry','exit') and d.get('mode')==mode and d['research_only']is True and type(d['orders'])is int and d['orders']==0,'Unrecognized observation')
    need(d['server']=='Alpaca Trading Paper' and d['in_window']is True and d['is_open']is True and d['feed']=='iex' and d['currency']=='USD','Not regular IEX')
    need(d['symbols']==roster and d['quote_rules_sha256']==sha(SOURCE) and d['reader_sha256']==sha(HERE/'reader.py') and d['plan_sha256']==sha(HERE/'Plan.md'),'Source mismatch')
    need(d['client_sha256']=='fec77e622ad6f7f56da64dfc0cfc52adc0b5e2d86fe05c70460c2ec1c3d2c330','Unrecognized client')
    start=clock('2026-12-30T17:'+('38'if mode=='entry'else'53')+':00Z')
    begin,provider,checked,ask,seen=(clock(d[k]) for k in ('started','clock_utc','clock_seen','quote_start','quote_seen'))
    need(start<=begin<=checked<=ask<=seen<start+120*second,'Observation out of window')
    need(abs(checked-provider)<=30*second and 0<=seen-provider<=30*second,'Stale market clock')
    if mode=='entry':
        need(checked<=clock(d['news_seen'])<=ask and 0<=checked-clock(d['news_start'])-86400*second<second,'News timing')
    else:need('news_page' not in d,'Later news is not an entry signal')
    return seen

def inspect(d,mode):
    seen=validate(d,mode)
    res=rules['parse_quotes'](d['quote_page'],seen)
    n=news(d['news_page'],clock(d['news_seen']),seen) if mode=='entry' else None
    scored=[]
    rows=[]
    for x in res['rows']:
        s=x['symbol']
        row={'symbol':s,'accepted':False,'reason':x['status'],'source_utc':x.get('source_utc'),'age_ms':x.get('age_ms'),
             'bid':x.get('bid'),'ask':x.get('ask'),'spread_bps':x.get('spread_bps')}
        rows.append(row)
        if x['status']!='recent IEX' or s in review:continue
        quote=d['quote_page']['quotes'][s]
        if not (0<=seen-clock(quote['t'])<=5*second):
            row['reason']='over 5 seconds'
            continue
        a,b=Fraction(x['ask']),Fraction(x['bid'])
        gap=20000*(a-b)/(a+b)
        if gap>25:
            row['reason']='over 25 bp'
            continue
        row.update(accepted=True,reason='passes screen',bid_size=quote['bs'],ask_size=quote['as'])
        scored.append((gap,s))
    order=[s for gap,s in sorted(scored)]
    out=dict(research_only=True,orders=0,mode=mode,seen=d['quote_seen'],requested=res['requested'],received=res['received'],
             recent=res['recent'],passed=order,rows=rows,counts=dict(Counter(x['reason'] for x in rows)))
    if n is not None:
        out['news']=n
        out['picks']={'all':next(iter(order),None),'tagged':next((s for s in order if n['complete_page'] and n['tags'][s]),None)}
    return out

def select():
    receipt=inspect(load('Entry.json'),'entry')
    receipt['observation_sha256']=sha(HERE/'Entry.json')
    receipt['analysis_sha256']=sha(Path(__file__))
    return receipt

def run():
    packet=select()
    need(clock(packet['seen'])<=__import__('time').time_ns()<clock('2026-12-30T17:53:00Z'),'Selections must precede the second observation')
    with (HERE/'Selection.json').open('x',encoding='ascii',newline='\n') as f:f.write(printout(packet))
    print('Opening screen',packet['counts'],packet['news']['observed'],packet['picks'],sha(HERE/'Selection.json'))

if __name__=='__main__':
    if sys.argv[1:]!=['freeze']:raise SystemExit('Choose freeze after the entry observation only')
    run()
