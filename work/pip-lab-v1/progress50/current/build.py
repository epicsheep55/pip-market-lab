"""Produce or validate the offline research summary and retain separate drafts."""
from pathlib import Path
from datetime import timezone
import sys,re,os
sys.path.insert(0,str(Path(__file__).resolve().parent))
from facts import *
PAGE='Results.html'
PIN='268466369de24407ee2f0c8abd041076c3e50eb21d3a572b43fe075ceab70110'
SOURCE='0535ee61fea2f0e3512130e05c124a34f1f94d9fcbb381953d858eb1287ba71f'
DOCS={'full':'support/README.md','support':'support/Plan.md','mix':'robustness/round7/Review.md',
      'queue':'evidence/round6/Review.md','check':'preflight/README.md','limits':'execution/round2/Review.md',
      'match':'evidence/round8/Review.md','evidence':'evidence/round7/Review.md','robustness':'mix/README.md',
      'execution':'execution/round5/Review.md','costs':'costs/round5/Review.md','ideas':'ideas/round5/Review.md'}
ORIGINAL='7b4127ec89770c581b92c2e4d8c79504841655e0b8a30652880e3a7e67285720'
def existing():
    assert sha(read('current/Evidence.json'))==PIN and sha(read('current/Inputs.json'))==SOURCE
    record=obj('current/Inputs.json')
    assert record['output']==PIN and record['code']==sha(read('current/facts.py'))
    assert all(sha(read(k))==v for k,v in record['sources'].items())
    d=obj('current/Evidence.json')
    assert d['queue']==obj('evidence/round6/Dispatch.json')
    assert d['evidence']['sample']['file']==DOCS['limits']
    for n in DOCS.values():read(n)
    for row in d['queue']:read(row['file'])
    original=obj('evidence/round3/Queue.json')
    assert [(i['done'],i['total'])for i in original]==[(0,100),(6,7),(1,2),(3,4),(2,2)]
    d['criteria']={i['team']:{k:i[k]for k in ('done','total','unit','state','test','result')}for i in original}
    d['bounds']={key:[int(datetime.strptime(label,'%d %b %Y').replace(tzinfo=timezone.utc).timestamp())+i*86400 for i,label in enumerate(dates[1:3])]for key,dates in d['dates'].items()}
    for s in d['methods'].values():
        for key,span in d['bounds'].items():
            assert all(span[0]<=p[0]<span[1] for p in s[key]['settings']['0']['plot'])
    return d
def relative(p,folder):
    r=os.path.relpath(p,folder).replace(os.sep,'/')
    assert ':' not in r and p==p.resolve()==(folder/r).resolve() and p.is_file()
    return r
def render(folder,fixed):
    prior=DEST/'Breakdown.html'
    assert sha(prior.read_bytes())==ORIGINAL
    links={k:relative(P/name,folder)for k,name in DOCS.items()}
    links['archive']=relative(prior,folder)
    raw=lambda n:read('current/'+n).decode('utf8')
    body=json.dumps(dict(fixed,links=links),separators=(',',':'),ensure_ascii=False).replace('<','\\u003c')
    page=raw('view.html').replace('@@CSS@@',raw('screen.css')).replace('@@DATA@@',body).replace('@@JS@@',raw('go.js'))
    assert '@@'not in page and page.count('<script')==2 and "connect-src 'none'" in page
    assert not re.search(r'(?i)(?:https?://|file:/|[a-z]:\\|XMLHttpRequest|fetch\s*\()',page)
    return page.encode()
def run(mode,*pins):
    assert mode in ('preview','release','verify')
    fixed=existing()
    draft,output=[render(folder,fixed)for folder in (HERE,DEST)]
    proof=pack(dict(sources=traces,source=sha(read('current/build.py')),draft=sha(draft),result=sha(output),prior=ORIGINAL))
    signature=[sha(draft),sha(output),sha(proof)]
    if mode!='preview':assert list(pins)==signature
    keep(HERE/('Draft-'+signature[0][:12]+'.html'),draft,mode=='preview')
    keep(HERE/('Record-'+signature[2][:12]+'.json'),proof,mode=='preview')
    if mode!='preview':keep(DEST/PAGE,output,mode=='release')
    print(*signature)
    print(len(traces),'sources',len(output),'bytes')
if __name__=='__main__':run(*sys.argv[1:])
