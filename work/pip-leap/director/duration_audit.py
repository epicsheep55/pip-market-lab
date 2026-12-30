"""Independent validation of duration handoff metadata, identities and arithmetic.
Resulting counts condition on source validity. Full competing candidate lists and
receipt clocks cannot be reconstructed from selected quotes.
"""
import json,re
from datetime import datetime,timezone
from hashlib import sha256
from duration_core import *

SYNTHETIC='4061440c4e84f80a53b84a36525021de6838a3f6d48e2cea9f2660a06c9ad773'
ORIGIN=int(datetime(2026,12,26,21,0,tzinfo=timezone.utc).timestamp())
PERIODS=('early','hour','long')


def unique(items):
    d={}
    for k,x in items:
        require(k not in d,'duplicate field')
        d[k]=x
    return d


def decimal(s):
    require(type(s)is str and len(s)<=96 and re.fullmatch(
        r'(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]{1,3})?',s),'expected exact decimal text')
    return F(s)


def row(r):
    i,n,t=r['index'],r['start'],r['team']
    require(type(i)is int and type(n)is int and n==i+1 and n in STARTS,'start index')
    origin=ORIGIN+1200*i
    require(type(r['cutoff'])is int and r['cutoff']==origin,'clock origin')
    st=r['state']
    require(st in ('selected','empty','invalid'),'unknown selection')
    who=r['leader']
    if st=='selected':
        require(type(who)is dict and who['team']==t,'wrong leader')
        require(type(r['passing'])is int and r['passing']>=1,'missing contest')
        require(type(who['base'])is str and who['base'] and who['base']+who['quote']==who['symbol'],'wrong symbol')
        ask=decimal(who['ask'])
        require(0<decimal(who['bid'])<=ask,'book')
        require(origin-120<=decimal(who['time'])<origin,'entry time')
        minimum=None if who['minimum']is None else decimal(who['minimum'])
        status='unknown' if minimum is None else 'fits'if minimum<=F(82,100)else 'too_high'
        require(status==who['min_status'],'floor parity')
    else:
        require(who is None and r['passing']==0,'unexpected leader')
    data=r['observations']
    require(type(data)is list and len(data)==3,'three observations required')
    bids=[];why=[]
    for name,delt,v in zip(PERIODS,HORIZONS,data):
        ix=i+delt
        require(type(v['index'])is int and type(v['start'])is int and
                v['period']==name and v['index']==ix and v['start']==ix+1,'follow-up role')
        mode=v['state']
        require(type(mode)is str and mode.strip(),'follow-up state')
        require((mode=='not_selected')==(st!='selected'),'sale without leader')
        if mode=='priced':
            require(all(who[k]==v[k]for k in ('team','symbol','base','quote')),'identity changed')
            require(900<=decimal(v['time'])-(ORIGIN+ix*1200)<=1080,'off-clock sale')
            bids.append(decimal(v['bid']))
            why.append(None)
        else:
            require(v['bid']is None and v['time']is None,'price inserted for missed sale')
            bids.append(None)
            why.append(mode)
    if st!='selected':return Cell(n,t,st)
    return Cell(n,t,'leader',who['symbol'],who['quote'],who['yes'],ask,
                tuple(bids),minimum,tuple(why))


def audit(raw,expected,kind):
    require(kind in ('synthetic','recorded'),'unexpected release')
    require(type(raw)is bytes and sha256(raw).hexdigest()==expected,'handoff digest')
    if kind=='recorded':require(expected!=SYNTHETIC,'synthetic not actual')
    p=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique)
    require(p['method']==PLAN and p['kind']==kind,'origin')
    result=summarize(row(v)for v in p['rows'])
    result.update(kind=kind,source=expected,scope='Follow-up key, bid, market time and matched arithmetic. Leader membership, packet eligibility and receipt freshness are upstream attestations.')
    return result
