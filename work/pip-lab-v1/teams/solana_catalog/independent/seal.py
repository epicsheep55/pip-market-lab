"""Seal expected answers before using the operator implementation."""
import datetime,hashlib,sys,json,pathlib
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import fixtures as f,pages
def enc(x):
    return (json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(',',':'),default=str)+'\n').encode('ascii')
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x):
    if not x:raise ValueError('failed consistency')
def inventory():
    refs={p:sha((HERE/p).read_bytes())for p in ['fixtures.py','pages.py','Challenge.md','seal.py']}
    collisions={}
    total=0
    for n,rows,truth in f.challenges():
        need(truth['rows']==len(rows))
        need(n not in collisions)
        need(len(truth['shortlist'])==min(20,truth['unique_bases']))
        if n.startswith('two_pages_'):need(truth['unique_bases']==int(n.split('_')[2])and len(rows)==2000)
        collisions[n]=sha(enc([rows,truth]))
        total+=len(rows)
    p={n:sha(enc([sha(a),b,c]))for n,a,b,c in pages.pages()}
    t={n:sha(enc(d))for n,*d in pages.times()}
    full,truth=pages.full()
    need(truth['unique_bases']==1379 and truth['eligible_pools']==2000)
    return dict(files=refs,row_challenges=len(collisions),rows_presented=total,case_digests=collisions,
                envelope_digests=p,time_digests=t,paired_pages=list(map(sha,full)),truth=truth)

def confirm():
    b=(HERE/'Seal.json').read_bytes()
    doc=json.loads(b)
    need(enc(doc)==b)
    need(enc(inventory())==enc(doc['reference']))
    return sha(b)

if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site and __debug__)
    if sys.argv[1:]==['freeze']:
        g=inventory()
        doc=dict(reference=g,at=datetime.datetime.now(datetime.timezone.utc).isoformat(),action='Synthetic only')
        with (HERE/'Seal.json').open('xb')as out:out.write(enc(doc))
        print(g['row_challenges'],g['rows_presented'],len(g['envelope_digests']),len(g['time_digests']))
    else:need(sys.argv[1:]==['verify'])
    print('seal',confirm())
