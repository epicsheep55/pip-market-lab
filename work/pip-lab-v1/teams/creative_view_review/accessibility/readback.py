"""Read back offline observations against immutable daily account paths and local links."""
import csv,hashlib,json,re,sys
from datetime import date
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit,unquote

here=Path(__file__).resolve().parent
root=here.parents[4]
source=here.parents[2]/'three_places'
html=Path(sys.argv[1]).read_bytes()
digest=hashlib.sha256(html).hexdigest()
summary={'sha256':digest,'receipts':{}}
def load(n):
    raw=(here/(n+'.json')).read_bytes()
    summary['receipts'][n]=hashlib.sha256(raw).hexdigest()
    d=json.loads(raw)
    assert d['sha256']==digest
    return d
panel,screen,detail=[load(n)for n in sys.argv[2:5]]
anchors=json.loads((here/'Anchors.json').read_bytes())
assert hashlib.sha256((source/'Daily.csv').read_bytes()).hexdigest()==anchors['inputs']['Daily.csv']
daily={}
with (source/'Daily.csv').open(encoding='utf-8') as f:
    for r in csv.DictReader(f):
        if not r['excluded']:
            key='/'.join([r['window'],r['cost'],r['mode']])
            daily.setdefault(key,[]).append(r)
titles={'Keep':'Keep','Replace':'Replace','Reset':'Reset','Hold':'Hold three','BTC':'Hold BTC'}
def expected(key,i):
    w,c,m=key.split('/')
    other='Keep' if m in ('Hold','BTC') else 'Hold'
    a=daily[key][i]
    b=daily[f'{w}/{c}/{other}'][i]
    t=date.fromisoformat(a['date'])
    mon='Jan Feb Mar Apr May Jun Jul Aug Sept Oct Nov Dec'.split()[t.month-1]
    p1=f'{titles[m]} $'+format(int(a['equity'])/1e6,'.6f')
    p2=f'{titles[other]} $'+format(int(b['equity'])/1e6,'.6f')
    return [f'{t.day} {mon} {t.year} UTC',p1,p2]
nkeys=ntaps=nlive=0
for profile in panel['profiles']:
    assert not profile['issues'] and not any(profile['events'].values())
    for r in profile['rows']:
        key=r['selected']
        a=anchors['series'][key]
        assert r['sales']==str(a['sales']) and round(Decimal(r['net'].replace('−','-').replace('$',''))*1_000_000)==a['net']
        assert abs(Decimal(r['balance'].strip('$'))*1_000_000-a['final'])<=50
        for i,s in r.get('points',[]):
            assert s=='. '.join(expected(key,i)),(key,i,s,expected(key,i))
            nkeys+=1
for p in detail['profiles']:
    assert not any(p['events'].values())
    if not p['profile'].get('touch'):
        assert p['skip']=='one' and p['next']=='chart' and p['focus'][1]
    for r in p['states']:
        k=r['key']
        a=anchors['series'][k]
        assert r['selected']==k.split('/')[-1]
        sale_word='sale' if a['sales']==1 else 'sales'
        assert r['live']=='polite' and f"{a['sales']} {sale_word}." in r['vote']
        assert f"\u0024{a['final']/1e6:.6f}" in r['vote'] and f"\u0024{a['final']/1e6:.6f}" in r['label']
        assert r['aria']=='. '.join(expected(k,-1)) and r['visual']==' '.join(expected(k,-1))
        nlive+=1
        v=r['vertical']
        assert v['clearance']>0 and (v['scroll']<=v['client']+1 or v['overflow']=='visible')
        for i,s,b in r.get('taps',[]):
            assert s=='. '.join(expected(k,i)) and b==' '.join(expected(k,i))
            ntaps+=1
        if 'taps' in r:
            assert r['taps'][0][0]==0 and r['taps'][-1][0]==a['days']-1 and 0<r['taps'][1][0]<a['days']-1
assert (nkeys,ntaps,nlive)==(240,60,80)
assert all(r['overflow']==0 and r['minimum']>=24 for r in screen['widths'])
assert all(i['name']=='clipped content' and 'final cash' in i['detail'][1] and r['width']==1440 for r in screen['widths'] for i in r['issues'])
class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=set()
        self.hrefs=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if a.get('id'):self.ids.add(a['id'])
        if tag=='a' and a.get('href'):self.hrefs.append(a['href'])
links=Links()
links.feed(html.decode('utf-8'))
missing=[]
for h in links.hrefs:
    u=urlsplit(h)
    assert u.scheme in ('','file')
    if not u.path:
        if u.fragment not in links.ids:missing.append(h)
    else:
        local=Path(unquote(u.path).lstrip('/')).resolve()
        assert local.is_relative_to(root)
        if not local.is_file():missing.append(local.name)
summary.update(keyboard_values=nkeys,touch_values=ntaps,live_announcements=nlive,links=len(links.hrefs),unresolved=missing,
               layouts=screen['checks'],minimum_clearance=min(r['vertical']['clearance']for p in detail['profiles'] if p['profile']['width']==1440 for r in p['states']))
with (here/(sys.argv[5]+'.json')).open('x',encoding='utf-8')as f:
    json.dump(summary,f,indent=2)
    f.write('\n')
print(summary)

