"""Offline rules for six named US observations. No time shifting or substitution."""
from pathlib import Path
from fractions import Fraction as F
from hashlib import sha256
import json,runpy
HERE=Path(__file__).resolve().parent
P=HERE.parent
def need(valid,msg):
    if not valid:raise ValueError(msg)
def digest(path):return sha256(Path(path).read_bytes()).hexdigest()
def encode(x):return (json.dumps(x,allow_nan=False,sort_keys=True,indent=2)+'\n').encode('ascii')
def load(path):return json.loads(Path(path).read_bytes())
need(digest(P/'market_check.py')=='1ec6c5fcea451e54dfb245c04bc23635d12f892a54db780577c9e16ad8284591','Reader changed')
M=runpy.run_path(str(P/'market_check.py'))
SEC=M['SEC']
clock,stamp=M['clock'],M['stamp']
def utc(hhmm):return '2026-12-30T'+hhmm+':00Z'
SLOTS={k:clock(utc(v)) for k,v in dict(a1='18:30',a2='18:47',b1='19:02',b2='19:19',c1='20:32',c2='20:49').items()}
SINCE={'a1':utc('18:15'),'b1':utc('18:47'),'c1':utc('20:17')}
FIXED=('AAPL','AMZN','GOOGL','NVDA')
CORE=set(M['symbols'])-set(M['screen']['review'])
need(len(CORE)==18 and set(FIXED)<=CORE,'Frozen listings')
def inside(k,ts):return k in SLOTS and SLOTS[k]<=ts<SLOTS[k]+120*SEC
def issuer(s):return 'Alphabet' if s in ('GOOG','GOOGL')else s
def spread(row):
    a,b=F(row['ask']),F(row['bid'])
    need(a>b>0,'Bad price')
    return 20000*(a-b)/(a+b)
def accepted(panel):
    q={r['symbol']:r for r in panel['rows'] if r['status']=='research price'}
    need(q.keys()<=CORE and len(q)==panel['research_prices'],'Price roster')
    return q

def choose(page,k,read_ns,seen,panel):
    news=M['screen']['news'](page,read_ns,seen)
    meta={'news':None,'control':None,'source':None,'published':None,'revised':None,
          'mentions_excluded':[],'received':news['received'],'complete':news['complete_page'],
          'publications':None,'single_issuer':None,'priced_publications':None}
    if not news['complete_page']:return dict(meta,reason='news incomplete')
    lower=clock(SINCE[k])
    last={}
    excluded=set()
    for item in page['news']:
        key=item['id']
        revised=clock(item['updated_at'])
        if lower<=revised<=read_ns:excluded.update(issuer(s)for s in item['symbols'] if s in CORE)
        if key not in last or revised>clock(last[key]['updated_at']):last[key]=item
    meta['mentions_excluded']=sorted(excluded)
    current=[(key,r)for key,r in last.items()if lower<=clock(r['created_at'])<=read_ns]
    names=accepted(panel)
    scored=[]
    single=0
    for key,row in current:
        tags=set(row['symbols'])
        if not tags or not tags<=CORE or len(set(map(issuer,tags)))!=1:continue
        single+=1
        for s in tags & set(names):
            if clock(names[s]['source_utc'])<clock(row['updated_at']):continue
            scored.append((-clock(row['created_at']),spread(names[s]),s,key))
    meta.update(publications=len(current),single_issuer=single,priced_publications=len({x[3] for x in scored}))
    if not scored:
        reason='no new publications' if not current else 'no single issuer' if not single else 'no fresh price after publication'
        return dict(meta,reason=reason)
    when,gap,s,key=min(scored)
    choices=[(abs(spread(q)-gap),other) for other,q in names.items()
             if issuer(other)!=issuer(s) and issuer(other)not in excluded]
    if not choices:return dict(meta,reason='no distinct untagged comparison')
    row=last[key]
    return dict(meta,news=s,control=min(choices)[1],reason='paired',
                source=row['source'],published=row['created_at'],revised=row['updated_at'])

def derive(d):
    k=d['slot']
    need(k in SLOTS and d['research_only']is True and type(d['orders'])is int and d['orders']==0
         and d['open'] is True and d['feed']=='iex' and d['currency']=='USD','Scope')
    start,checked,provider,requested,seen=(clock(d[x]) for x in ['started','checked','provider','requested','seen'])
    need(inside(k,start)and inside(k,seen)and start<=checked<=requested<=seen,'Outside slot')
    need(d['symbols']==M['symbols']and d['sizing']==M['guard']['check']() and not d['sizing']['execution_allowed'],'Limits')
    if k in SINCE:
        ts=clock(d['news_seen'])
        need(checked<=ts<=requested and d['news_start']==SINCE[k],'News timing')
        page=d['news_page']
        need(set(page)=={'news','more'} and type(page['more'])is bool,'Unsupported news format')
        raw={'news':page['news']}
        if page['more']:raw['next_page_token']='omitted'
    else:
        need(not {'news_page','news_start','news_seen','selection'}.intersection(d),'Later news')
        raw={'news':[]}
        ts=checked
    panel=M['evaluate'](d['quote_page'],raw,ts,seen,provider,checked,True)
    need(not panel['trade_candidates']and panel['orders']==0,'Research only')
    result=dict(screen=panel)
    if k in SINCE:
        result['selection']=choose(page,k,ts,seen,panel)
    else:
        for row in panel['rows']:row.pop('tags',None)
        panel.update(news_count=None,news_complete=None,unrelated=None)
    return result

def confirm(d,slot):
    need(d['slot']==slot,'Wrong slot')
    for key,result in derive(d).items():need(encode(d[key])==encode(result),'Stored fields differ')
    return d
