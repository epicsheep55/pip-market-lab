"""Replicate the three-horizon math against the exact original market study."""
from compare_time import *
import csv,io,unittest
from decimal import Decimal,localcontext
from test_time import Core,Feed
CODE='46776773bbac791ad8d82bfd970cad54926db15a9a90dbfbf558a4a61628f8ba'

def locked():
    plan()
    f=ROOT/'Arithmetic.json'
    require(sha(f)==CODE,'frozen arithmetic')
    v=json.loads(read(f))
    require(datetime.datetime.fromisoformat(v['when']).timestamp()<tag(18)-20 and v['plan']==PIN,'plan or timestamp')
    require(set(v['code'])=={'compare_time.py','test_time.py','stress.py','Example.json'},'code inventory')
    for fn,h in v['code'].items():require(sha(ROOT/fn)==h,fn)

def fmt(x):
    if x is None:return None
    with localcontext()as ctx:
        ctx.prec=75
        return format(Decimal(x.numerator)/Decimal(x.denominator),'.12f')
def grid(rows):
    s=io.StringIO()
    w=csv.DictWriter(s,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader()
    for r in rows:
        for v in r.values():
            if isinstance(v,str):
                require(not v.startswith(('=','@','+','\t',' '))and not any(c in v for c in '\n\r'),'unsafe cell')
                if v.startswith('-'):Decimal(v)
        w.writerow(r)
    return s.getvalue().encode('utf-8-sig')

def tables(doc,res):
    rows=[]
    by={x['start']:x['state']for x in res['sets']['detail']}
    for r in doc['rows']:
        l=r['leader']or {}
        item=dict(start=r['start'],cutoff_utc=label(r['cutoff']),cohort=by[r['start']],team=r['team'],
                  status=r['state'],passing=r['passing'],symbol=l.get('symbol'),quote=l.get('quote'),
                  base=l.get('base'),yes=l.get('yes'),ask=l.get('ask'),original_bid=l.get('bid'),
                  min_order=l.get('minimum'),size_at_par=l.get('min_status'),source_epoch=l.get('time'))
        for key,v in zip(REQUESTS,r['observations']):
            for k in ('start','state','time','bid'):item[key+'_'+k]=v[k]
        for bps in (20,0,50):
            v=rates(r,bps)if l else [None]*3
            for j,k in enumerate(REQUESTS):item[k+'_'+str(bps)+'bp_pct']=fmt(v[j])
            item['difference_'+str(bps)+'bp_pp']=fmt(v[2]-v[0]if v[2]is not None and v[0]is not None else None)
        rows.append(item)
    avg=[]
    for q in res['results']:
        for s in res['sets']['detail']:
            n=s['start'];values=q['by_start'].get(n)
            r=s|dict(bps=q['allowance_bps'])
            for j,k in enumerate(REQUESTS):r[k+'_pct']=fmt(values[j])if values else None
            r['difference_pp']=fmt(values[2]-values[0]) if values else None
            avg.append(r)
    require(len(rows)==279 and len(avg)==93,'export shape')
    return {'Leaders.csv':grid(rows),'Starts.csv':grid(avg)}
def inspect_document(doc):
    locked()
    require(doc['kind']=='recorded' and len(doc['receipts'])==73,'full observations')
    z=evaluate(doc)
    return {'Observations.json':compact(doc),'Findings.json':compact(z)}|tables(doc,z)
def save(folder,items):
    require(folder.resolve()==folder,'folder')
    folder.mkdir(exist_ok=True)
    for k,b in items.items():
        f=folder/k
        require(f.resolve()==f and f.parent==folder,'file')
        if not f.exists():
            with f.open('xb')as g:g.write(b)
        require(read(f)==b,'changed '+k)
def live_study():
    locked()
    doc=observed()
    files=inspect_document(doc)
    save(ROOT/'checked',files)
    print('observations',sha(ROOT/'checked'/'Observations.json'),'summary',sha(ROOT/'checked'/'Findings.json'))
    s=evaluate(doc)
    print(s['sets']['starts'],s['sets']['teams'],s['sets']['minima'])
    print({k:fmt(v) for k,v in s['results'][0]['summary'].items() if k in ('early','hour','long','change')})
def reproduce():
    folder=ROOT.parents[1]
    for ln in read(folder/'Checksums.txt').decode().splitlines():
        h,k=ln.split('  ',1);p=folder/k
        require(p.is_relative_to(folder)and sha(p)==h,'checksum')
    doc=json.loads(read(folder/'Observations.json'))
    files=inspect_document(doc)
    for key,v in files.items():
        require(read(folder/key)==v,'mismatch '+key)
    if (C/'observations').is_dir():
        require(compact(observed())==files['Observations.json'],'original packets')
        print('Reproduced all 73 original public packets')
    print('Verified 279 opportunities and 93 start comparisons')
if __name__=='__main__':
    if sys.argv[1:]==['freeze']:live_study()
    else:
        reproduce()
        unittest.main()
