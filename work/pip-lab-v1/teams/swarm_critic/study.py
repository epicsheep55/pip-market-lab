"""Freeze or reproduce a synthetic study. Refuses to change any published byte."""
import pathlib,sys,hashlib,json,csv,io,datetime,os
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import economics as e
FILES=('Plan.md','economics.py','tests.py','study.py','math/Freeze.json','adversary/Plan.md','adversary_check.py')
def check(value,why):
    if not value:raise ValueError(why)
def digest(b):return hashlib.sha256(b).hexdigest()
def hashes():
    return {n:digest((HERE/n).read_bytes())for n in FILES}
def encode(o):return (json.dumps(o,indent=2,sort_keys=True,allow_nan=False)+'\n').encode('utf8')
def save(name,raw):
    dest=HERE/name
    check(dest.resolve()==dest and dest.parent==HERE,'path')
    if not dest.exists():
        with dest.open('xb')as h:h.write(raw)
    check(raw==dest.read_bytes(),name)
    return digest(raw)
def rows(values):
    s=io.StringIO()
    tab=csv.DictWriter(s,fieldnames=list(values[0]),lineterminator='\n')
    tab.writeheader()
    tab.writerows(values)
    return s.getvalue().encode('ascii')
def freeze():
    check(not any((HERE/n).exists() for n in ('Freeze.json','Exact.csv','Seeded.csv','Results.json')),'already frozen')
    print('frozen',save('Freeze.json',encode(dict(sources=hashes(),time=datetime.datetime.now(datetime.timezone.utc).isoformat()))))
def verify(pin):
    b=(HERE/'Freeze.json').read_bytes()
    check(digest(b)==pin and json.loads(b)['sources']==hashes(),'source change')
def score(pin):
    verify(pin)
    exact=[]
    seed=[]
    errors=[]
    lookup={}
    for n in e.WEIGHTS:
        for p in (0,1):
            draws=e.simulate(n,p)
            for cost in e.COSTS:
                k=dict(n=n,planted=p,cost=cost)
                true=e.exact(n,p,cost)
                sims=draws[cost]
                exact.append({**k,**true})
                seed.append({**k,**sims})
                lookup[(n,p,cost)]=true
                for m in e.MEASURES:
                    tol=1.6 if m.endswith('mean')else (0 if m=='cutoff'else .012)
                    errors.append({**k,'metric':m,'difference':abs(true[m]-sims[m]),'tolerance':tol})
    by_width=[]
    for L in e.WEIGHTS:
        for copies in (1,10):
            n=e.unique_count(L,copies)
            for p in (0,1):
                for c in e.COSTS:
                    by_width.append(dict(listings=L,copies=copies,n=n,planted=p,cost=c,**lookup[(n,p,c)]))
    verify(pin)
    results={k:save(k,rows(v))for k,v in [('Exact.csv',exact),('Seeded.csv',seed),('Errors.csv',errors),('ListingCounts.csv',by_width)]}
    out=dict(protocol=pin,checks=len(errors),samples_per_width=e.REPS,scenarios=len(exact),outputs=results,
             largest_mean_error=max(x['difference']for x in errors if x['metric'].endswith('mean')),
             largest_probability_error=max(x['difference']for x in errors if x['metric']!='cutoff'and not x['metric'].endswith('mean')),
             beyond_tolerance=[x for x in errors if x['difference']>x['tolerance']])
    null=[lookup[(n,0,40)]for n in e.WEIGHTS]
    out['wider_null_apparent_leader_increases']=all(a['apparent_mean']<b['apparent_mean']for a,b in zip(null,null[1:]))
    out['wider_null_held_leader_same_loss']=all(abs(q['honest_mean']+40)<1e-9 for q in null)
    out['duplicate_control']=all((x['n']==e.unique_count(x['listings'],x['copies'])and all(
        x[m]==lookup[(x['n'],x['planted'],x['cost'])][m] for m in e.MEASURES))for x in by_width)
    out['tag_beats_cash_and_fixed_at_standard']=all(lookup[(n,1,40)]['tag_mean']>max(0,lookup[(n,1,40)]['fixed_mean'])for n in e.WEIGHTS)
    out['tag_fails_stress']=all(lookup[(n,1,100)]['tag_mean']<0 for n in e.WEIGHTS)
    print('receipt',save('Results.json',encode(out)))
    print({k:v for k,v in out.items()if k!='outputs'})
    check(not out['beyond_tolerance'],'simulation mismatch')
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12)and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,'Python 3.12 -B -I -S')
    cmd,*args=sys.argv[1:]
    if cmd=='freeze' and not args:freeze()
    elif cmd=='score'and len(args)==1:score(*args)
    else:raise ValueError('stage')
