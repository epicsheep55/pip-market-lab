"""Public display values. Full precision remains in the downloadable evidence."""
from pathlib import Path
from fractions import Fraction as Q
import json,base64
from measure import need,high,result,movement,RATES
from tables import utc
BASE=Path(__file__).resolve().parent
FONT=BASE.parents[2]/'pip-marks/dashboard/web'
def rounded(x):
    return None if x is None else round(float(Q(x)),8)
def portfolio(stat):
    def piece(v):
        return {k:rounded(v[k])for k in ('mean','median','trim')}|{k:v[k]for k in ('n','positive','flat')}
    return dict(leads=piece(stat['leads']),controls=piece(stat['controls']),delta=piece(stat['delta']),
        high=piece(stat['high']),low=piece(stat['low']),fee=stat['bps'],equal=rounded(stat['equal']),
        groups={name:piece(d)for name,d in stat['categories'].items()})
def show(b,packets,z,example=False):
    screen=b['screen']['rows']
    s={r['symbol']:r for r in screen}
    t=packets['screen'].get('ticks',{})
    order=z['links'];back={v:k for k,v in order.items()}
    fixed=[]
    missing=0
    counts={}
    for leader,peer in sorted(order.items()):
        q=s[leader]
        counts[q['team']]=counts.get(q['team'],0)+1
        ready=leader in t and peer in t
        if not ready:missing+=1
        profiles=[]
        for cost in RATES:
            if not ready:profiles.append([None,None,None]);continue
            up=result(q['start'],t[leader],cost);other=result(s[peer]['start'],t[peer],cost)
            profiles.append([rounded(up),rounded(other),rounded(up-other)])
        fixed.append(dict(first=leader,peer=peer,team=q['team'],prior=rounded(movement(q)),other=rounded(movement(s[peer])),
                         values=profiles,ready=ready))
    need(missing+z['paired']==len(fixed)==120)
    watch=[]
    for k in ('TAOUSDT','ZECUSDT'):
        r=s[k];in_pair=(k in order or k in back)
        watch.append(dict(symbol=k,move=rounded(movement(r)),matched=in_pair,
                        outcomes=[rounded(result(r['start'],t[k],cost))if k in t else None for cost in RATES]))
    xs=[]
    for row in z['pilot']:
        xs.append({'symbol':row['symbol']}|{k:rounded(v)for k,v in row['values'].items()})
    taken={}
    for k,v in packets.items():
        opening=b[k]['opening']
        ages=[q['at']-row['start']['at']for row in b[k]['rows']if (q:=v.get('ticks',{}).get(row['symbol']))]
        taken[k]=dict(previous=utc(opening),last=utc(v['receipt'])if 'receipt'in v else None,
                        status=v['status'],age=[round(min(ages),2),round(max(ages),2)]if ages else None)
    return dict(example=example,groups=counts,rates=[portfolio(c)for c in z['rates']],higher=z['higher'],total=z['planned'],
                priced=z['priced'],pairs=fixed,count=z['paired'],selected=xs,watch=watch,time=taken,
                summary={k:{'n':x['n'],'up':x['positive'],'mean':rounded(x['mean'])}for k,x in z['holding'].items()})
def raw(path):
    need(path.resolve()==path and path.is_file()and 0<path.stat().st_size<2000000)
    return path.read_bytes()
def page(v,digest):
    need(type(digest)is str and len(digest)==64 and set(digest)<=set("0123456789abcdef"))
    code=raw(BASE/'view.js')
    css=raw(BASE/'view.css').replace(b'_MANROPE_',base64.b64encode(raw(FONT/'manrope.woff2')))
    html=raw(BASE/'view.html')
    data=json.dumps(v,sort_keys=True,allow_nan=False,ensure_ascii=True,separators=(',',':')).encode().replace(b'<',b'\\u003c').replace(b'>',b'\\u003e')
    tag=b'Synthetic check only'if v['example']else b'Public prices'
    for k,val in ((b'_CSS_',css),(b'_SCRIPT_',code),(b'_PRICES_',data),(b'_SOURCE_',tag),(b'_PROOF_',digest.encode())):
        need(html.count(k)==1);html=html.replace(k,val)
    return html
