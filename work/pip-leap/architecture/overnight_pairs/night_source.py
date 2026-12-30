"""Handle the four sealed public price packets only. No new market reads."""
from night_rule import *
import sys,json,hashlib,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'separate'
PIN='f3ec3b4fc965c564f2d1239261a92e4dbedab44a5c1552138df9f090d564919e'
AUDIT='7326cbe48931f2261e860f7781cac98bc91690446e77fbb2254e10ace58e6da4'
FILES=('Plan.md','night_rule.py','night_source.py','test_night.py')
def sha(b):return hashlib.sha256(b).hexdigest()
def raw(p):
    ok(p.is_file()and p.resolve()==p and p.stat().st_size<=4_000_000)
    return p.read_bytes()
def enc(x):return json.dumps(x,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
def locktext(p,x):
    b=enc(x);ok(p.resolve()==p and not p.is_symlink()and p.parent==HERE)
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    ok(raw(p)==b,'different evidence');return sha(b)
def methods():
    b=raw(SOURCE/'Frozen.json');ok(sha(b)==PIN and sha(raw(SOURCE/'audit.py'))==AUDIT)
    z=json.loads(b)['terms']
    for k,v in z['files'].items():ok(Path(k).name==k and sha(raw(SOURCE/k))==v)
    for k,v in z['deps'].items():ok((HERE.parent/k).resolve().is_relative_to(HERE.parent) and sha(raw(HERE.parent/k))==v)
    return dict(files={k:sha(raw(HERE/k)) for k in FILES},primary=PIN,audit=AUDIT,start=START)
def freeze():
    ok(time.time()<START-60 and not (HERE/'Rules.json').exists())
    ok(not list((SOURCE/'packets').iterdir()))
    print('pinned',locktext(HERE/'Rules.json',dict(terms=methods(),time=time.time())))
def load_theory(pin):
    lock=raw(HERE/'Rules.json')
    ok(sha(lock)==pin)
    info=json.loads(lock);ok(info['terms']==methods()and info['time']<START-60)
    sys.path.insert(0,str(SOURCE))
    import release as r,audit as a
    ok(Path(r.__file__).resolve()==SOURCE/'release.py' and Path(a.__file__).resolve()==SOURCE/'audit.py')
    w,c=r.locked(PIN)
    ok(r.TEAMS==TEAMS==c.TEAMS and c.ROLES==ROLES)
    for i in range(4):ok(schedule(i)==(r.allowed(i,0),r.allowed(i,1),r.allowed(3,3)))
    return r,w,c,a
def clean(z,entry):
    it={k:z[k]for k in ('base','quote','symbol','team','at','valid_until')}
    it.update(ask=str(z['ask']),bid=str(z['bid']))
    if entry:it.update(yes=z['yes'],passed=z['passed'],votes={t['agent']:t['vote']for t in z['votes']},
            minimum=None if z['min_order']is None else str(z['min_order']),volume=str(z['volume']))
    return it
def moment(item):
    if item['state']!='ready':return None
    m=item['packet']
    return dict(started=m['started'],asof=m['as_of'],cycle=m['cycle'],sent=item['sent'],received=item['received'])
def one(r,c,i,pack):
    initial,early,late=pack
    clocks=list(map(moment,pack))
    valid=clock(clocks,i)
    groups={};entries=[];tops=[]
    for team in TEAMS:
        if not clocks[0]:
            groups[team]='missing';continue
        state,chosen,_,_=r.pick(c,i,team,initial)
        if state in ('invalid','overlap'):
            groups[team]=state;continue
        ok(state in ('selected','empty'))
        groups[team]='ready'
        allrows,faults=c.candidates(initial,team,r.cutoff(i))
        ok(not r.BAD.intersection(faults))
        entries.extend(clean(z,True)for z in allrows.values())
        if chosen:tops.append(clean(chosen,True))
    base_ok=all(v=='ready'for v in groups.values())
    selected,stats=selection(entries if base_ok else [],i)
    if base_ok:ok([x for x,y in selected]==sorted(tops,key=rank)[:3])
    def lookup(t,j,p):
        if valid in ('restart','sequence')or p['state']!='ready':return {}
        sales={}
        for duo in selected:
            for x in duo:
                if x is None:continue
                rows,err=r.bid_at(c,t,j,x['team'],p)
                if r.BAD.intersection(err):continue
                ref=r.price(x,rows,t,j)
                if ref:sales[x['symbol']]=clean(rows[x['symbol']],False)
        return sales
    return dict(period=i,clocks=clocks,status=groups,entries=entries,
        prices=[lookup(i,1,early),lookup(3,3,late)])
def build(pin):
    ok(time.time()>END-109,'Wait for the last observation')
    r,w,c,a=load_theory(pin)
    closure=a.audit(SOURCE/'measured',4)
    receipt=raw(SOURCE/'measured/Period-4.json')
    ok(closure==json.loads(receipt))
    def get(i,j):
        x,h=r.prior(i,j,PIN,w,c)
        rec=closure['sources'][i][j]
        ok(h==rec['digest'] and x['state']==rec['state'] and x.get('cause')==rec['reason'])
        return x
    last=get(3,3)
    items=[]
    for i in range(4):
        start=get(i,0);early=get(i,1)
        items.append(one(r,c,i,[start,early,last]))
    out=evaluate(items)
    x=dict(secondary=pin,original=PIN,release=sha(receipt),data=items)
    y=locktext(HERE/'Pairs.json',x)
    print('release',y,locktext(HERE/'Result.json',dict(inputs=y,output=out)))
    for g in out['outputs']:
        z=g['scenarios'][0]
        print(g['hours'],g['clock'],g['counts']['choices'],g['timing'],g['selection'],
              g['limits'],z['early'],z['late'],z['advantage'],z['increment'],z['limited'])
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:freeze()
    elif len(sys.argv)==3 and sys.argv[1]=='finish':build(sys.argv[2])
    else:raise SystemExit(2)
