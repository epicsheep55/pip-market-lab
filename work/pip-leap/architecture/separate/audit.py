"""Independent replay of the four time intervals using only the small saved records."""
from pathlib import Path
import json,math,hashlib,sys
from fractions import Fraction as F
from statistics import mean
from collections import Counter
PIN='f3ec3b4fc965c564f2d1239261a92e4dbedab44a5c1552138df9f090d564919e'
HERE=Path(__file__).resolve().parent
START=1798398720
GROUPS='majors networks scaling defi ai infrastructure gaming payments memes'.split()

def sha(b):
    return hashlib.sha256(b).hexdigest()

def verify(value,msg='check failed'):
    if not value:
        raise ValueError(msg)

def number(x):
    return type(x)in(int,float) and math.isfinite(x)

def price(v):
    verify(isinstance(v,str))
    x=F(v)
    verify(x>0)
    return x

def rank(x):
    return -x['yes'],-price(x['volume']),x['symbol']

def sale(e,r,cost):
    return F(10000-cost,100)*price(r['bid'])/price(e['ask'])-100

def opening(e,t,g):
    verify(0<=t-price(e['at'])<=120 and (t==START or t-price(e['at'])<120))
    verify(e['team']==g and e['quote']in ('USDC','USDT') and e['base'].isalnum() and e['symbol']==e['base']+e['quote'])
    verify(type(e['yes'])is int and 2<=e['yes']<=12)
    verify(e['floor']==('unknown'if e['minimum'] is None else 'fits'if price(e['minimum'])<=F('0.82')else'too_high'))
    price(e['ask']);price(e['volume'])

def later(p,t,clock,k):
    if p is None:
        return
    price(p['bid'])
    v=price(p['at'])
    a=t+[900,3300,14100][k]
    verify(a<=v<=a+180 and float(v)<=clock[k+1][2] and clock[k+1][1]-float(v)<=120.000001,'later price age')

def one(row,i,rates):
    verify(type(i)is int and 0<=i<4 and row['i']==i and row['cutoff']==START+14400*i)
    t=row['cutoff']
    verify(len(row['stages'])==len(row['clock'])==4)
    for j,(x,state) in enumerate(zip(row['clock'],row['stages'])):
        if state=='missing':
            verify(x is None)
            continue
        verify(state=='ready')
        a=t+[-20,900,3300,14100][j]
        b=t+[0,1080,3480,14280][j]
        sent,received,asof,z=x
        verify(all(map(number,(sent,received,asof))) and type(z)is int and a<=sent<=received<=b and 0<=received-asof<=120)
    seq=row['sequence']
    if seq=='ready':
        verify(all(row['clock']) and all(x[3]<y[3]for x,y in zip(row['clock'],row['clock'][1:])))
    else:verify(seq in ('unavailable','restart','repeated'))
    verify([x['team']for x in row['rows']]==GROUPS)
    invalid=False;complete=True;choices=[];count=0
    for tile in row['rows']:
        g=tile['team']
        if tile['state']!='selected':
            verify(tile['choice'] is None and tile['state'] in ('invalid','empty','overlap'))
            invalid|=tile['state']!='empty'
            continue
        e=tile['choice']
        count+=1
        opening(e,t,g)
        verify(e['yes']>=10 and float(e['at'])<=row['clock'][0][2])
        entries=[v['entry']for v in tile['peers']]
        verify(len(set(v['base']for v in entries))==len(entries))
        verify(entries and min(entries,key=rank)==e and entries[0]==e)
        verify(len(tile['marks'])==3)
        for k,p in enumerate(tile['marks']):
            later(p,t,row['clock'],k)
            complete&=p is not None
        for peer in tile['peers']:
            v=peer['entry']
            opening(v,t,g)
            verify(v['quote']==e['quote'] and float(v['at'])<=row['clock'][0][2])
            later(peer['mark'],t,row['clock'],2)
            if v==e:verify(peer['mark']==tile['marks'][-1])
        choices.append(tile)
    status='invalid' if invalid else 'empty' if not count else seq if seq!='ready' else 'matched' if complete else 'unpriced'
    verify(status==row['status'],'classification')
    if status!='matched':return None
    gains=[[sale(tile['choice'],m,rates) for m in tile['marks']] for tile in choices]
    early,hour,long=map(mean,zip(*gains))
    gaps=[]
    for tile,z in zip(choices,gains):
        others=tile['peers'][1:]
        if others and all(v['mark'] for v in others):
            s=sum(z[2]-sale(v['entry'],v['mark'],rates) for v in others)
            gaps.append(s/(1+len(others)))
    return dict(early=early,hour=hour,long=long,gain=long-early,relative=mean(gaps) if len(gaps)==count else None)

def compare(z,rows,rate):
    li=[one(r,i,rate) for i,r in enumerate(rows)]
    actual=[v for v in li if v is not None]
    verify(z['n']==len(actual) and z['bps']==rate)
    verify(z['individual']==[{k:str(t) if t is not None else None for k,t in v.items()} if v else None for v in li])
    verify(z['relative_n']==sum(x['relative']is not None for x in actual))
    for key in ('early','hour','long','gain','relative'):
        a=[q[key]for q in actual if q[key]is not None]
        verify(z['mean'][key]==(str(mean(a)) if a else None))
    x=sorted(v['long']for v in actual)[:-1]
    verify(z['less_best']==(str(mean(x)) if x else None))
    for k,checks in [('timing',[v['long']>0 and v['long']>v['early'] for v in actual]),('ranking',[v['relative']>0 for v in actual if v['relative'] is not None])]:
        verify(z[k]==('failed' if False in checks else 'met' if len(checks)==4 else 'unresolved'))

def check(payload):
    d=json.loads(payload)
    verify(d['pin']==PIN)
    s=d['summary'];rows=d['records']
    verify(0<len(rows)==len(d['sources'])==s['through']==d['through']<=4 and s['scheduled']==4)
    verify(s['statuses']==dict(Counter(t['status']for t in rows)))
    picks=[j['choice'] for r in rows for j in r['rows'] if j['state']=='selected']
    verify(s['picks']==len(picks) and s['floors']==dict(Counter(q['floor']for q in picks)))
    verify(len(s['results'])==3)
    for z,rate in zip(s['results'],[20,0,50]):compare(z,rows,rate)
    return d

def audit(folder,n):
    earlier=[];digests=[]
    for i in range(1,n+1):
        p=folder/f'Period-{i}.json'
        verify(p.is_file() and p.resolve()==p and p.stat().st_size<1000000)
        x=p.read_bytes()
        d=check(x)
        verify(d['previous']==digests and d['through']==i)
        for old in earlier:
            for label in ('records','sources'):verify(d[label][:old['through']]==old[label])
        digests.append(sha(x));earlier.append(d)
    print('Checked',n,'periods at three costs. Last digest',digests[-1])
    return earlier[-1]

if __name__=='__main__':audit(HERE/'measured',int(sys.argv[1]))
