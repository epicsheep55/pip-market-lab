"""Verify one extra day of public quotes from the extracted files. Standard Python only."""
import hashlib,json,io,sys,unittest,datetime
from pathlib import Path
from fractions import Fraction as Q
ROOT=Path(__file__).resolve().parent
PIN='c8b666a1a116a1ad57667cd3e08bcba8241a80b44d268fe596848f80ad12aa83'
NAMES={'Question.md','measure.py','origin.py','one.py','test_measure.py','Study.json','Entries.json',
       'Last-screen.json','Last-pilot.json','Measured.json','Markets.csv','Matched.csv',
       'tables.py','verify.py','Readme.md','test_archive.py'}
QUOTE=('screen','pilot')
def need(x):
    if not x:raise ValueError('Evidence does not match the study')
def sha(b):return hashlib.sha256(b).hexdigest()
def obj(b):
    def unique(pairs):
        result={}
        for key,v in pairs:
            need(key not in result);result[key]=v
        return result
    return json.loads(b,object_pairs_hook=unique,parse_constant=lambda v:need(False))
def canonical(data):
    return (json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sums(items):
    need(set(items)==NAMES)
    return ''.join(sha(items[n])+'  '+n+'\n'for n in sorted(items)).encode()
def read(name):
    need(name in NAMES|{'SHA256SUMS'})
    f=ROOT/name
    need(f.is_file()and f.resolve()==f and not f.is_symlink()and 0<f.stat().st_size<=2000000)
    return f.read_bytes()
def enough(x):
    return type(x)in (int,float)and 0<=x<=10**11
def check_records(g,ref,q):
    need(type(q)is dict and q['plan']==PIN and q['group']==g)
    if q['status']=='no reading':
        need(set(q)=={'plan','status','group'})
        return {}
    need({'plan','status','group','ticks','request'}<=q.keys()<={'plan','status','group','ticks','request','receipt','retry'})
    now=ref['opening']+86400
    need(enough(q['request'])and now<=q['request']<=now+178)
    for k in ('receipt','retry'):
        if k in q:need(enough(q[k]))
    rows=q['ticks'];need(type(rows)is dict)
    if q['status']!='received':
        need(q['status']in ('late','cooldown','unavailable')and not rows)
        return {}
    need('retry'not in q and q['request']<=q['receipt']<=now+180)
    need(rows.keys()<={r['symbol'] for r in ref['rows']})
    for p in rows.values():
        need(type(p)is dict and p.keys()=={'at','bid','ask'})
        need(enough(p['at']) and max(now,q['receipt']-120)<=p['at']<=q['receipt'])
        need(all(type(p[k])in (int,float)for k in ('bid','ask'))and 0<p['bid']<p['ask']<float('inf'))
    return rows
def reconstruct(entries):
    # Independently use sums of bid and ask for the 0.70% threshold. The factor of two cancels.
    def cost(r):
        t=r['start'];a=Q(str(t['ask']));b=Q(str(t['bid']))
        return (a-b)/(a+b)
    def move(r):
        u,v=[sum(Q(str(r[i][k]))for k in ('bid','ask'))for i in ('previous','start')]
        return v*1000>=u*1007
    rows=sorted(entries,key=lambda r:r['symbol'])
    lead=[r for r in rows if move(r)]
    rest={r['symbol']:r for r in rows if not move(r)}
    need(len(rows)==326 and len(lead)==147 and len(rest)==179)
    matches={}
    for r in lead:
        valid=[(abs(cost(r)-cost(x)),n)for n,x in rest.items()if x['team']==r['team']and x['quote']==r['quote']]
        if not valid:continue
        _,symbol=min(valid);matches[r['symbol']]=symbol
        rest.pop(symbol)
    need(len(matches)==len(set(matches.values()))==120)
    return matches
def crosscheck(book,quotes,results):
    controls=reconstruct(book['screen']['rows']);need(results['links']==controls)
    rows={r['symbol']:r for r in book['screen']['rows']};y=quotes['screen']
    traded=[(a,b)for a,b in controls.items()if a in y and b in y]
    need(len(traded)==results['paired'])
    for case in results['rates']:
        fee=case['bps'];need(fee in (20,0,50))
        ratio=lambda s:Q(str(y[s]['bid']))/Q(str(rows[s]['start']['ask']))
        change=[(ratio(a)-ratio(b))*(10000-fee)/100 for a,b in traded]
        stat=case['delta']
        need(stat['n']==len(change) and stat['positive']==sum(x>0 for x in change))
        need(stat['mean']==(str(sum(change)/len(change))if change else None))
        need(stat['trim']==(str((sum(change)-max(change))/(len(change)-1))if len(change)>1 else None))
    pilot={r['symbol']:r for r in book['pilot']['rows']}
    for rec in results['pilot']:
        k=rec['symbol'];q=quotes['pilot'].get(k);v=rec['values']
        if q is None:
            need(v['hold']is v['change']is v['fresh']is None);continue
        r=pilot[k]
        for path,basis in (('hold','previous'),('fresh','start')):
            need(Q(v[path])+100==Q(998,10)*Q(str(q['bid']))/Q(str(r[basis]['ask'])))
        need(Q(v['change'])==Q(v['hold'])-Q(v['first']))
def verify(files):
    need(sha(files['Study.json'])==PIN)
    lock=obj(files['Study.json']);config=lock['terms']
    need(config['files'].keys()=={'Question.md','measure.py','origin.py','one.py','test_measure.py'})
    need(all(sha(files[n])==v for n,v in config['files'].items()))
    need(sha(files['Entries.json'])==config['entry'] and lock['locked']<min(config['at'].values())-600)
    book=obj(files['Entries.json'])
    need(all(config['at'][k]==book[k]['opening']+86400 for k in QUOTE))
    packets={k:obj(files[f'Last-{k}.json'])for k in QUOTE}
    cool=packets['screen'].get('retry',0)
    if packets['pilot']['status']=='received':need(cool<=packets['pilot']['request'])
    quotes={k:check_records(k,book[k],packets[k])for k in QUOTE}
    sys.path.insert(0,str(ROOT))
    try:
        import measure,tables
        need(all(Path(mod.__file__).resolve()==ROOT/name and sha((ROOT/name).read_bytes())==sha(files[name])
                 for mod,name in ((measure,'measure.py'),(tables,'tables.py'))))
        result=measure.report(book,quotes)
        need(result['links']==config['controls']and canonical(result)==files['Measured.json'])
        crosscheck(book,quotes,result)
        need(all(files[k]==buf for k,buf in tables.write_tables(book,quotes,result).items()))
    finally:sys.path.pop(0)
    return result
if __name__=='__main__':
    files={k:read(k)for k in NAMES}
    need(sums(files)==read('SHA256SUMS'))
    outcome=verify(files)
    print('Verified 326 markets, 120 frozen matches and eight earlier selections.')
    print('Priced comparisons',outcome['paired'],'of 120. Earlier selections',outcome['holding']['fresh']['n'],'of eight.')
