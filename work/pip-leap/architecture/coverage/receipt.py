"""Check aggregate receipts and recompute the desk presentation. Python 3.11+, offline."""
from pathlib import Path
import datetime as dt
import json,hashlib,math,sys
from metrics import need,CATS
from verify import audit
LOCAL=Path(__file__).resolve().parent
START=1798398000
PIN='bf2556a92626ce549aa585b2d4c8043257d0e912f286c3b821379c9238359a04'
BASE='ea84503c5a249dfec9f5153236e84954185ff459b971617efd17d433c249b757'
SRC='df214fd881ed634e6ee317eb3ed9580133f3efc532fd52d73bd04b89943de0ef'
def sha(data):return hashlib.sha256(data).hexdigest()
def data(x):return json.dumps(x,sort_keys=True,allow_nan=False,separators=(',',':')).encode()
def get(p):
    need(p.resolve()==p and p.is_file() and p.stat().st_size<=1500000,'input')
    return p.read_bytes()
def secure(p,h=None):
    b=get(p);o=json.loads(b)
    need(b==data(o)and(h is None or sha(b)==h),'evidence')
    return o
def seal():
    test=secure(LOCAL/'Test.json',PIN)
    terms=test['terms']
    need(test['at']<START and terms['source']==SRC and len(terms['files'])==5)
    for fn,h in terms['files'].items():
        need(Path(fn).name==fn and sha(get(LOCAL/fn))==h,'source')
    return test
def label(t):
    u=dt.datetime.fromtimestamp(t,dt.timezone(dt.timedelta(hours=2)))
    v=u+dt.timedelta(hours=6)
    return u.strftime('%d %b %H:%M')+' – '+v.strftime('%H:%M'if u.day==v.day else'%d %b %H:%M')
def projection(d):
    audit(d)
    o=d['observed'];z=d['ledger'];p=z['price_sizes']
    a=z['aligned'];s=z['stages']
    def n(k):return p['all_pairs'].get(k,0)
    prices={k:a.get(k,0)for k in CATS}
    # Keep the nine market votes separate from prices collected while disconnected.
    scores=[z['totals'].get(str(i),0)for i in range(10)]
    return dict(index=d['block'],label=label(d['start']),full=d['complete'],gap=d['max_gap'],records=o['n'],
       cycles=o['cycles'],tokens=o['tokens'],safety=o['fields'],absent=o['missing'],oversize=o['oversized'],
       peak=max((j for j,v in enumerate(scores) if v),default=None),totals=scores,roles=z['roles'],veto=z['risk'],
       cleared=o['both'],motor=s,markets=z['markets'],price=prices,
       principal=[n('420000'),n('620000'),n('820000')],pairs=n('quotes'),needs=n('different'),fit=n('fits'),
       reader_pairs=o['priced'],same_after=p['modeled'].get('same',0),same_strict=p['strict'].get('same',0))
def confirm(ids,as_of):
    lock=seal()
    need(type(as_of)in (int,float)and math.isfinite(as_of) and as_of>=START-7200)
    need(type(ids)is list and 1<=len(ids)<=4 and ids[0]==BASE,'baselines')
    rows=[]
    for j,h in enumerate(ids):
        if h is None:
            need(j>0 and as_of>=START+j*21600+60)
            rows.append(dict(index=j,label=label(START+(j-1)*21600),missing=True))
            continue
        obj=secure(LOCAL/f'Block-{j}.json',h)
        need(set(obj)=={'pin','at','data'}and obj['pin']==PIN)
        t=obj['at'];d=obj['data']
        need(d['block']==j and [d['start'],d['end']]==lock['terms']['times'][j])
        need(type(t)in(int,float)and lock['at']<=t<=as_of and d['end']+60<=t and (j>0 or t<START),'collection time')
        rows.append(projection(d))
    return rows
if __name__=='__main__':
    x=secure(LOCAL/'Results.json')
    need(set(x)=={'evidence','as_of','blocks'} and data(x['blocks'])==data(confirm(x['evidence'],x['as_of'])),'summary')
    for row in x['blocks']:
        if row.get('missing'):print(row['label'],'unavailable')
        else:print(row['label'],'checks',row['records'],'six conditions',row['motor']['two_plus'],'modeled cost',row['motor']['cost'],'and recorded gates',row['motor']['actual_macro'])
    print('Recomputed all saved aggregate checks. No raw logs or wallet inputs.')
