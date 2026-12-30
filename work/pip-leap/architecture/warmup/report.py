"""Only aggregate results leave the offline study. No individual ballots, IDs or account details."""
from readiness import *
import csv,io
SITE=HOME.parents[3]/'outputs/Pip-Leap/Readiness'
PIN='c86437b938d45cf42ed9bc724c18a84f4adc1f635a93d2219e51e385d7064d79'
TITLES=['Rug checks clear','Migration confirmed','Market trend in range','Entry chart ready','Holder checks clear','Two other signals present']
def validate(r):
    q=r['stats'];roles=q['whole'];n=roles.get('reviews',0)
    issues=r['issues']
    need(n+sum(v for k,v in issues.items()if k not in ('file_issues','candidate_records'))==issues.get('candidate_records',0),'total')
    for interval in ('whole','last_hour'):
        m=q[interval];upper=m.get('reviews',0)
        need(0<=upper<=n,'range')
        for key in ORDER:
            v=m.get('through_'+key,0)
            need(0<=v<=upper and v<=m.get(key,0)<=m['reviews'] if upper else v==0,'chain')
            upper=v
    need(sum(q['after_chart'].values())==roles.get('through_chart',0),'issuer')
    need(q['after_chart'].get('met',0)==roles.get('through_holder',0),'holder condition')
    need(sum(q['factors'].values())==sum(q['signature'].values())==roles.get('through_holder',0),'eligibility')
    need(sum(v for k,v in q['signature'].items()if int(k).bit_count()>=2)==roles.get('through_two_plus',0),'optional')
    need(q['isolated'].get('none',0)==roles.get('through_two_plus',0),'none')
    need(sum(q['isolated'].values())==n,'exclusive')
    for reason,data in q['gap_reasons'].items():
        need(sum(data.values())==n,'reason coverage')
    need(0<=q['eligible_pools']<=q['pools']<=n and q['mints']<=n,'unique')
    for key,num in q['funnel_mints'].items():
        need(num<=min(q['mints'],roles.get('through_'+key,0)),'mint cap')
    need(bool(q['timing_seconds'])==bool(q['eligible_pools']),'time')
    return q
def project(data):
    files={'Method.md':read(HOME/'Readiness.md'),'Calculation.py.txt':read(HOME/'readiness.py'),
           'Validation.py.txt':read(HOME/'test_warmup.py'),'Formula.json':read(HOME/'lock.json'),'Inputs.json':read(HOME/'study.json')}
    csvbuf=io.StringIO()
    w=csv.writer(csvbuf,lineterminator='\n')
    w.writerow(['block','from_UTC','until_UTC','scope','step','test','review_count','independent','retained','omitted_here'])
    for x in data:
        q=validate(x)
        files[x['name']+'.json']=(json.dumps(x,indent=2,allow_nan=False,sort_keys=True)+'\n').encode()
        for scope in ('whole','last_hour'):
            m=q[scope]
            size=previous=m.get('reviews',0)
            for j,(code,label) in enumerate(zip(ORDER,TITLES)):
                through=m.get('through_'+code,0)
                a,b=(datetime.fromtimestamp(t,timezone.utc).isoformat() for t in
                      (x['begin']if scope=='whole'else x['end']-3600,x['end']))
                w.writerow([x['name'],a,b,scope,j+1,label,size,m.get(code,0),through,previous-through])
                previous=through
    files['Conditions.csv']=csvbuf.getvalue().encode('utf-8-sig')
    files['Readme.txt']=b"""Only the aggregate reports and the code used to create and check them are included. The code refers to the local Pip source tree and private local research storage. The original rows are excluded. No token or user identifiers, execution or recovery information are included. The private history index is neither read nor changed.

A row may miss several conditions. Independent is how often the condition alone was present. Retained means that it and all earlier conditions were present. Omitted here depends on the displayed order. All three columns count reviews, so the same mint can be counted several times. The last hour is a subset. The block boundaries are inclusive on the left and exclusive on the right.

The calculation counts possible public evidence during a watch-only period. It cannot determine what would happen in an authorized wallet session. There is no price forecast. It does not place orders, use simulated wallet votes or assert that any route exists.
"""
    files['SHA256SUMS.txt']=''.join(sha256(v).hexdigest()+'  '+k+'\n'for k,v in sorted(files.items())).encode()
    return files
def inspect(tag):
    need(tag in ('a','b'),'tag')
    lock=HOME/'lock.json'
    need(digest(lock)==PIN,'lock')
    d=design()
    z=json.loads(read(lock))
    need(z['plan']==LOCK,'study')
    for k,v in z['files'].items():need(digest(HOME/k)==v,'formula')
    data=[]
    for index,label in enumerate('a'if tag=='a'else'ab'):
        blob=json.loads(read(HOME/f'block-{label}.json'))
        need([blob['begin'],blob['end']]==d['blocks'][index]and blob['name']==label,'window')
        need(blob['study']==LOCK and blob['code']==z['files']['readiness.py'],'source')
        validate(blob);data.append(blob)
    return data
def publish(tag):
    items=inspect(tag);files=project(items)
    dest=SITE/('First'if tag=='a'else'Both')
    need(dest.resolve()==dest,'output');dest.mkdir(parents=True,exist_ok=True)
    for f,b in files.items():
        p=dest/f
        if not p.exists():
            with p.open('xb')as h:h.write(b)
        need(read(p)==b,'unmatched output')
    need({f.name for f in dest.iterdir()}==set(files),'extra files')
    print(tag,len(items),len(files),digest(dest/'SHA256SUMS.txt'))
if __name__=='__main__':publish(sys.argv[1])
