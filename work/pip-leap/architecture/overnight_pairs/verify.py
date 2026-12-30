"""Offline verification of the public overnight comparison. Python 3.11+."""
from pathlib import Path
from fractions import Fraction as F
from types import ModuleType
from hashlib import sha256
import json,sys
ROOT=Path(__file__).resolve().parent
PIN='b30ecc666b70ed50b94d594fc31e33f06985911f1ec28febd9eb1aa06f47c1fc'
ORIGINAL='f3ec3b4fc965c564f2d1239261a92e4dbedab44a5c1552138df9f090d564919e'
def need(b,note='evidence mismatch'):
    if not b:raise ValueError(note)
def digest(b):return sha256(b).hexdigest()
def raw(f):
    need(f.is_file()and not f.is_symlink()and f.resolve()==f and f.stat().st_size<=6_000_000)
    return f.read_bytes()
def unique(items):
    d=dict(items)
    need(len(items)==len(d),'repeated key')
    return d
def no_const(s):raise ValueError('non-finite number')
def parse(b):return json.loads(b.decode('utf8'),object_pairs_hook=unique,parse_constant=no_const)
def enc(x):return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def pinread(folder):
    b=raw(folder/'Rules.json')
    need(digest(b)==PIN)
    z=parse(b)
    t=z['terms']
    need(t['primary']==ORIGINAL and z['time']<t['start']-60)
    for name,fp in t['files'].items():need(digest(raw(folder/name))==fp,name)
    need(digest(raw(folder/'audit.py'))==t['audit'])
    return t
def checked_module(folder,name,t):
    need(name in ('night_rule','audit'))
    path=folder/(name+'.py')
    m=ModuleType('night_'+name)
    m.__file__=str(path)
    code=raw(path)
    need(digest(code)==(t['audit']if name=='audit'else t['files']['night_rule.py']))
    exec(compile(code,str(path),'exec'),m.__dict__)
    return m
def check_marks(coin,mark):
    need((coin is None)==(mark is None),'missing reading differs')
    if coin is not None:
        need(coin['bid']==mark['bid'] and str(coin['at'])==mark['at'],'different price')
def ordering(x):return -x['yes'],-F(x['volume']),x['symbol']
def cross(xs,closure):
    """Check shared observations against the original, separately released records."""
    rows=closure['records']
    need(len(rows)==len(xs)==4 and closure['through']==4)
    for i,(z,r)in enumerate(zip(xs,rows)):
        need(z['period']==r['i']==i)
        actual=[None if not m else [m[k]for k in ('sent','received','asof','cycle')]for m in z['clocks']]
        need(actual==[r['clock'][0],r['clock'][1],rows[-1]['clock'][3]],'clock mismatch')
        comparable=[m for m in z['clocks']if m]
        ordered=len({v['started']for v in comparable})<2 and all(
            a['cycle']<b['cycle']and a['asof']<b['asof']for a,b in zip(comparable,comparable[1:]))
        by_ticker={a['symbol']:a for a in z['entries']}
        need(len(by_ticker)==len(z['entries']))
        complete=all(v=='ready'for v in z['status'].values())
        leaders=sorted((t['choice']for t in r['rows']if t['state']=='selected'),key=ordering)[:3] if complete else []
        for tile in r['rows']:
            team=tile['team']
            status='missing' if not z['clocks'][0]else 'ready' if tile['state']in ('selected','empty')else tile['state']
            need(status==z['status'][team])
            options=[a for a in by_ticker.values()if a['team']==team]
            if tile['state']!='selected':
                need(not any(a['yes']>=10 for a in options))
                continue
            choice=tile['choice'];target=choice['symbol']
            peers=[v['entry']for v in tile['peers']]
            need({v['symbol']for v in peers}=={v['symbol'] for v in options if v['quote']==choice['quote']})
            for old in peers:
                v=by_ticker[old['symbol']]
                need(all(v[k]==old[k]for k in ('base','team','symbol','quote','yes','minimum','volume','ask')))
                need(str(v['at'])==old['at'])
            need(min((v for v in options if v['yes']>=10),key=ordering)['symbol']==target)
            if complete and ordered and choice in leaders:
                check_marks(z['prices'][0].get(target),tile['marks'][0])
                if i==3:
                    check_marks(z['prices'][1].get(target),tile['marks'][2])
                    for other in tile['peers']:
                        tag=other['entry']['symbol']
                        if tag in z['prices'][1]:
                            check_marks(z['prices'][1][tag],other['mark'])
def independent(xs,out):
    """Cross-check the selected peers and sale arithmetic with a direct cash calculation."""
    for a,b in zip(xs,out['outputs'],strict=True):
        groups={}
        valid=[v for v in a['entries'] if b['entry']]
        for v in valid:
            if v['yes']>=10:groups.setdefault(v['team'],[]).append(v)
        tops=sorted([min(g,key=ordering) for g in groups.values()],key=ordering)[:3]
        need(len(tops)==len(b['pairs'])<=3)
        def show(q):
            if q is None:return None
            return round(float(q),10) or (float(q)if q else 0.0)
        for entry,p in zip(tops,b['pairs']):
            need(entry['symbol']==p['choice']['symbol'])
            peers=[t for t in valid if t['team']==entry['team']and t['quote']==entry['quote']and t['yes']<10]
            def relative(y):
                x=F(y['volume'])/F(entry['volume'])
                return x if x>=1 else 1/x
            if not peers:need(p['peer']is None and p['factor']is None)
            else:
                other=min(peers,key=lambda y:(relative(y),-y['yes'],y['symbol']))
                need(other['symbol']==p['peer']['symbol']and show(relative(other))==p['factor'])
        for s,fee in zip(b['scenarios'],(20,0,50),strict=True):
            need(s['bps']==fee)
            for j,label in enumerate(('early','late')):
                relevant=[]
                for t,h in zip(tops,s['rows'],strict=True):
                    price=a['prices'][j].get(t['symbol'])
                    units=F(82)/F(t['ask'])
                    gain=units*F(price['bid'])*(1-F(fee,10000))-82 if price else None
                    need(show(gain*100/82 if price else None)==h[label],'sale calculation')
                    if t['minimum']and F(t['minimum'])<=F(82,100):relevant.append(gain)
                if s['limited'][j]is not None:
                    need(None not in relevant and show(sum(relevant,F()))==s['limited'][j],'minimum accounting')
def verify(folder=ROOT):
    t=pinread(folder)
    a=checked_module(folder,'audit',t)
    primary=a.audit(folder,4)
    rules=checked_module(folder,'night_rule',t)
    pb=raw(folder/'Pairs.json')
    rb=raw(folder/'Result.json')
    p=parse(pb);r=parse(rb)
    need(pb==enc(p)and rb==enc(r))
    need(set(p)=={'secondary','original','release','data'}and set(r)=={'inputs','output'})
    need(p['secondary']==PIN and p['original']==ORIGINAL)
    need(p['release']==digest(raw(folder/'Period-4.json'))and r['inputs']==digest(pb))
    xs=p['data']
    cross(xs,primary)
    output=rules.evaluate(xs)
    need(enc(output)==enc(r['output']),'calculation changed')
    independent(xs,output)
    return output
def sums(f):return ''.join(digest(f[k])+'  '+k+'\n' for k in sorted(f)).encode()
NAMES=('Rules.json','Plan.md','night_rule.py','night_source.py','test_night.py','audit.py',
    'Period-1.json','Period-2.json','Period-3.json','Period-4.json','Pairs.json','Result.json','Guide.md','verify.py')
def manifest(folder):
    f={name:raw(folder/name)for name in NAMES}
    need(sums(f)==raw(folder/'SHA256SUMS'),'checksum failed')
    return digest(sums(f))
if __name__=='__main__':
    need(len(sys.argv)==1)
    print('SHA-256 manifest',manifest(ROOT))
    out=verify()
    for rec in out['outputs']:
        print(rec['hours'],'hours, timing',rec['timing'],'selection',rec['selection'],'minimum-only cents',rec['scenarios'][0]['limited'])
