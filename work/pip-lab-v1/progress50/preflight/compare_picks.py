"""Compare proposed nominations before scoring any future batch with the same decision clock and terms."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import json,io,csv,sys,hashlib,itertools,re
from fractions import Fraction
if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
    raise RuntimeError("Use Python 3.12 with -B -I -S and assertions enabled")
HERE=Path(__file__).resolve().parent
P=HERE.parent
PIN='76892f4d642fb866817a256cc2cdbb4511dd393448bf107dd4ba3d2a7616e0fe'
NAMES={'','BNB','BTC','ETH','SOL','TAO','XRP','ZEC'}
UTC=timezone.utc
CLOCK=tuple((datetime(2025,8,1,tzinfo=UTC)+timedelta(hours=i*6)).strftime('%Y-%m-%dT%H:%MZ') for i in range(2056))
def read(p):
    assert p==p.resolve() and p.is_file() and p.is_relative_to(P) and p.stat().st_size<=32000000
    return p.read_bytes()
def sha(b):return hashlib.sha256(b).hexdigest()
def parse(blob,prior=()):
    records=csv.reader(io.StringIO(blob.decode('ascii')),strict=True)
    assert next(records,None)==['rule','decision_utc','symbol']
    named={}
    for row in records:
        assert len(row)==3
        k,stamp,s=row
        assert re.fullmatch('[a-z][a-z0-9_]{0,47}(/[a-z][a-z0-9_]{0,47})?',k) and k not in prior
        picks=named.setdefault(k,[])
        assert len(named)<=128 and len(picks)<len(CLOCK) and CLOCK[len(picks)]==stamp and s in NAMES
        picks.append(s)
    assert 0<len(named)<=128 and all(len(v)==len(CLOCK) for v in named.values())
    return {k:frozenset((i,s)for i,s in enumerate(vals) if s)for k,vals in named.items()}
def index():
    b=read(P/'Nominated.json')
    assert sha(b)==PIN
    info=json.loads(b)
    raw=read(P/'Nominations.csv')
    assert sha(raw)==info['source']
    known=parse(raw)
    assert len(known)==25 and len(set(known.values()))==info['unique']==25
    assert {k:len(a)for k,a in known.items()}==info['nonempty']
    return known,info
def nearest(a,seen):
    if not a:return {'status':'no picks','closest':None,'common':0,'union':0}
    if not seen:return {'status':'distinct','closest':None,'common':0,'union':len(a)}
    ratio,name,n,d=max((Fraction(len(a&b),len(a|b)),k,len(a&b),len(a|b)) for k,b in seen.items())
    return dict(status='same picks' if ratio==1 else 'review overlap' if ratio>=Fraction(19,20) else 'distinct',
                closest=name,common=n,union=d)
def batch(b,known):
    incoming=parse(b,known)
    seen=dict(known)
    report={}
    for k,a in sorted(incoming.items()):
        report[k]=nearest(a,seen)
        seen[k]=a
    return report
def verify():
    known,info=index()
    body=read(P/'Pairs.csv')
    assert sha(body)==info['pairs']
    seen=set()
    pairs=[]
    for r in csv.DictReader(io.StringIO(body.decode('ascii')),strict=True):
        a,b=r['a'],r['b']
        assert a<b and (a,b)not in seen
        seen.add((a,b))
        x=nearest(known[a],{b:known[b]})
        assert x['common']==int(r['same_nonempty']) and x['union']==int(r['union'])
        assert int(r['different_times_or_names'])==x['union']-x['common']
        assert r['identical']=='False' and x['status']!='same picks'
        if x['status']=='review overlap':pairs.append(dict(prior=a,**x))
    assert seen==set(itertools.combinations(sorted(known),2))
    return dict(compared=len(seen),same=0,overlap=pairs,profiles=len(known),source=PIN)
if __name__=='__main__':
    if len(sys.argv)==2 and sys.argv[1]=='verify':
        print(json.dumps(verify(),indent=2))
    elif len(sys.argv)==3 and sys.argv[1]=='check' and re.fullmatch(r'[A-Za-z0-9_-]+\.csv',sys.argv[2]):
        known,_=index()
        print(json.dumps(batch(read(HERE/sys.argv[2]),known),indent=2))
    else:raise SystemExit('verify or check FILE.csv in preflight')
