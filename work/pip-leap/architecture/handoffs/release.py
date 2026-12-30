"""Publish anonymized, closed segments for offline review. No network access."""
import csv,io,json,hashlib,sys,time
from pathlib import Path
D=Path(__file__).resolve().parent
def need(ok,why):
    if not ok:raise ValueError(why)
def digest(b):return hashlib.sha256(b).hexdigest()
def load(p,stamp=None):
    need(p.resolve()==p and p.is_file(),'source')
    raw=p.read_bytes()
    if stamp:need(stamp==digest(raw),'source checksum')
    return json.loads(raw)
def finish(name,blob):
    p=D/name
    need(p.resolve()==p and p.parent==D,'path')
    if type(blob)!=bytes:blob=json.dumps(blob,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
    if p.exists():
        if p.read_bytes()!=blob and p.suffix=='.json':
            old=load(p);new=json.loads(blob)
            print('fields differ',[k for k in set(old)|set(new) if old.get(k)!=new.get(k)])
        need(p.read_bytes()==blob,'changed '+name)
    else:
        with p.open('xb') as f:f.write(blob)
    print(name,digest(blob))
def tick(n):
    sys.path.insert(0,str(D.parent/'tick'))
    import format_report as f
    need(0<n<=36 and time.time()>f.observe_tick.START+(n-1)*1200+1175,'unreleased')
    h=load(D/'tick-01.json','827184ce52d143769f56f0e04abe10087c827cf9c7cd6681ff9c86bf25d77a03')
    z,p=f.read(n)
    d=p['Summary'];t=p['Timing']
    count=p['Agreement'];clock=p['Clock-agreement']
    need(not count['errors'],'bad summary')
    q={k:{i:d['cohorts'][k]['linked'][i] for i in v} for k,v in h['by_class'].items()}
    report=dict(sample=h['sample'],attribution=f.attribution.describe(t),by_class=q,checks=count['tested'],
        clock_checks=clock['checks'],complete=d['complete'],flag_issues=d['flag_exclusions'],outcomes=d['price'],
        precision=p['Intervals']['supported'],received=len(d['observed']),rows=d['rows'],scheduled=n,
        slots=len(d['slots']),source=d['raw_sha256'],timing=t['results'],timing_rows=t['rows'],vetoed=d['vetoed'])
    tags=(D/'flags-01.csv').read_bytes()
    need(digest(tags)=='68017b41431972cf586967c7134fbf3c941176a63f7af4f4c5e4e211310c0ab3','structure')
    fields=tags.decode('utf-8-sig').splitlines()[0].split(',')
    src=csv.DictReader(io.StringIO(f.ballot_rows(z).decode('utf-8-sig')))
    buf=io.StringIO()
    w=csv.DictWriter(buf,fields,lineterminator='\n',extrasaction='ignore')
    w.writeheader();w.writerows(src)
    need(set(fields)<=set(src.fieldnames),'flags')
    finish(f'tick-{n:02d}.json',report)
    finish(f'flags-{n:02d}.csv',buf.getvalue().encode('utf-8-sig'))
def paired(n):
    sys.path.insert(0,str(D.parent/'comparison'))
    sys.path.insert(0,str(D.parents[1]/'director/prospective'))
    import statistics_check as c
    from verify_stage import compare_stats,csvcheck
    need(0<n<=60 and time.time()>c.at(n-1)+1100,'open')
    h=load(D/'public-09.json','8e702d7ac7d8d6954de05817a6af50ddb909a545b75fa70731655189454becde')
    file=D.parents[1]/'director/prospective'/('prefix-%02d%s.json'%(n,'-final' if n==60 else ''))
    v=load(file)
    o,fs=c.results(n)
    need(not compare_stats(v['summary'],o),'aggregate differences')
    need(not csvcheck(v['pairs'],fs['Matched.csv'].decode('utf-8-sig')),'pair differences')
    rows,_,_,records=c.evidence(n)
    allowed=set(h['records'][0])
    entries=[{k:x[k] for k in allowed} for x in rows]
    keys=[x['sha256']for x in records]
    need(keys==[a['sha256']for a in v['files']],'record identity')
    pub={k:h[k] for k in ['allocation','origin','net_method']}
    pub.update(starts=n,expected_observations=o['observations'],fully_cleared=o['public_rows'],
        observed=o['received'],records=entries,comparisons=o['compared'],sources=keys)
    if n>=9:need(keys[:18]==h['sources'] and entries[:len(h['records'])]==h['records'],'prefix')
    finish(f'public-{n:02d}.json',pub)
def repeat(n):
    need(9<=n<=60,'n')
    src=D.parent/'repeats'/'outcomes'
    q=load(src/f'repeats-{n:02d}.json')
    proof=load(src/f'verification-{n:02d}.json')
    need(q['last']==n and proof,'verification')
    finish(f'repeats-{n:02d}.json',{k:v for k,v in q.items() if k not in ['history','sources']})
if __name__=='__main__':
    action,number=sys.argv[1:]
    {'paired':paired,'tick':tick,'repeat':repeat}[action](int(number))
