"""PIP-105. Check only public market features. Output totals, no per-token records."""
from pathlib import Path
from hashlib import sha256
from collections import defaultdict,Counter
from importlib.util import spec_from_file_location,module_from_spec
import json,sys,time,ast
ROOT=Path(__file__).resolve().parent
LAB=ROOT.parent
FIXED={
'holder_record/check.py':'e46be5d7a22e488f926ce02b8cde991c9f17f21fbbe755f81ba780617491edda',
'holder_record/Counts.json':'ad1b9ca27093f9ad1a4f9347faeb096281e2c1220b5e36326ae0e5e24d276a86',
'entry_clock/boundary3/scratch/core/market_history.py':'09d61c6646e6871d9977d3ace3b0d6a96686ee140f859beaacd5ae52b4f92aac',
'teams/warning_audit/compare.py':'b8b51bc9ec8e32d00ea5bb163f365c1c948e366b898f3895294f79e450332769'}
def need(c):
    if not c:raise ValueError('unproved comparison')
def digest(b):return sha256(b).hexdigest()
def blob(p):
    need(p.resolve()==p and p.is_relative_to(LAB) and p.is_file() and p.stat().st_size<1024*1024)
    return p.read_bytes()
def fixed(n):
    raw=blob(LAB/n);need(digest(raw)==FIXED[n]);return raw
def load(n,file):
    fixed(file)
    s=spec_from_file_location(n,LAB/file)
    m=module_from_spec(s);s.loader.exec_module(m)
    return m
h=load('holder104','holder_record/check.py')
independent=load('secondary105','teams/warning_audit/compare.py').family
r=h.r
WORDS,=[ast.literal_eval(z.value)for z in ast.parse(h.file('entry_clock/boundary3/scratch/agents/strength.py')).body
        if isinstance(z,ast.Assign)and isinstance(z.targets[0],ast.Name) and z.targets[0].id=='WARNINGS']
need(len(WORDS)==len(set(WORDS))==16 and all(type(x)is str and x==x.lower()and x for x in WORDS))
def classify(a,b,s):
    if type(s)is not str or any(i is not None and (type(i)is not int or i<0)for i in (a,b)):
        return 'invalid','uncertain'
    number='two'if a and b else 'rug'if a else 'sale' if b else 'absent'
    text=any(w in s.lower() for w in WORDS)
    return (('both'if text else 'count')if number!='absent' else ('text'if text else 'none')),number
def decode(old,raw):
    v=h.decorate(old,raw)
    e=raw['evidence']
    source=[e[k] for k in ('dev_rugs','dev_dumps','dev_status')]
    k,n=classify(*source)
    need(k==independent(*source))
    v['match']=k;v['code']=n
    return v
def flagged(v,before):
    p=v['cur']
    pts=[u for u in before if r.fresh(u['at'],p['at'],3600)]
    proof=[]
    for b in (True,False):
        view=dict(current=p,previous=pts,flagged=b,verified=True)
        if r.sha(r.enc(dict(version=r.VERSION,history=view)))==v['digest']:proof.append(b)
    need(len(proof)==1 and proof[0]==v['flagged'] and proof[0]==(v['family']=='issuer'))
    need(v['match']=='none' or proof[0])
    return proof[0]
def bucket(v,isflag,earlier):
    mint=v['pool'][0];at=v['cur']['at']
    if v['match']!='none':
        need(isflag)
        return 'row_'+v['match']
    if not isflag:return 'clear'
    seen=any(m==mint and v['cycle']>k and at-3600<=when<at for m,k,when in earlier)
    return 'prior_seen'if seen else 'prior_unlocated'
KINDS='clear row_invalid row_count row_both row_text prior_seen prior_unlocated'.split()
DETAILS='uncertain two rug sale absent'.split()
def report(rows,first,last):
    need(all(n==1 for n in Counter((x['cycle'],x['pool'][0])for x in rows).values()))
    prev=defaultdict(list);signals=[]
    groups={i:[]for i in ('all','seven','mandatory_except_holder','ten')}
    for v in sorted(rows,key=lambda w:(w['at'],w['cycle'])):
        pool=v['pool'];mint=pool[0]
        if v['market'] and first<=v['at']<last:
            active=flagged(v,prev[pool])
            label=bucket(v,active,signals)
            yes=v['yes']
            for name,ok in zip(groups,(True,len(yes)>=7,r.MINIMUM-{h.M}<=yes,len(yes)>=10)):
                if ok:groups[name].append((mint,label,v['code']))
        if v['match']!='none':signals.append((mint,v['cycle'],v['at']))
        prev[pool].append(v['observed'])
    result={}
    for name,items in groups.items():
        marked=[m for m,l,n in items if l!='clear']
        unique=set(m for m,l,n in items)
        g=dict(rows=len(items),tokens=len(unique),warning_rows=len(marked),warning_tokens=len(set(marked)),
               rows_by_source={k:sum(l==k for m,l,n in items)for k in KINDS},
               tokens_by_source={k:len({m for m,l,n in items if l==k})for k in KINDS},
               current_counts={k:sum(n==k for m,l,n in items)for k in DETAILS})
        need(sum(g['rows_by_source'].values())==len(items)==sum(g['current_counts'].values()))
        result[name]=g
    return result
def design():
    for f in FIXED:fixed(f)
    for f in h.FILES:h.file(f)
    return dict(fixed=FIXED,dependencies=h.FILES,local={s:digest(blob(ROOT/s))for s in ('check.py','tests.py','Plan.md')})
def write(name,d):
    p=ROOT/name;need(p.resolve()==p and p.parent==ROOT)
    raw=(json.dumps(d,sort_keys=True,indent=2)+'\n').encode()
    if not p.exists():
        with p.open('xb')as f:f.write(raw)
    need(raw==blob(p));return digest(raw)
def run(x):
    need(sys.version_info[:2]==(3,12)and sys.flags.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    if x=='seal':
        need(not (ROOT/'Design.json').exists())
        print('method',write('Design.json',dict(time=int(time.time()),hashes=design())));return
    raw=blob(ROOT/'Design.json');need(digest(raw)==x and json.loads(raw)['hashes']==design())
    parse=r.parse
    r.parse=lambda raw:decode(parse,raw)
    a,b=h.A,h.B
    rows,errors=r.source(a,b)
    base=json.loads(h.file('visits/window-4.json'))['summary']
    need(r.enc(r.aggregate(rows,errors,a,b))==r.enc(base))
    need(r.enc(h.cs.assess(rows,a,b))==r.enc(json.loads(h.file('visits/causes-4.json'))['subsets']))
    ref=json.loads(fixed('holder_record/Counts.json'))['counts']
    need(r.enc(h.aggregate(rows,a,b))==r.enc(ref))
    result=report(rows,a,b)
    for k,w in result.items():
        need(w['rows']==sum(ref[k].values())and w['warning_rows']==ref[k]['issuer'])
    need(json.loads(raw)['hashes']==design())
    print('evidence',write('Result.json',dict(method=x,counts=result)))
    for k,w in result.items():print(k,w['rows'],w['warning_tokens'],w['rows_by_source'],w['current_counts'])
if __name__=='__main__':
    try:run(sys.argv[1])
    except Exception:raise SystemExit('Withheld. One or more verification steps failed.')
