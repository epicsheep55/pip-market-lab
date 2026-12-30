"""Offline disclosure QA extending, without altering, the roadmap checks."""
from argparse import ArgumentParser
from datetime import datetime,timezone
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
import json,re

HERE=Path(__file__).resolve().parent
qa=run_path(str(HERE.parent/'roadmap/verify.py'))
digest,evaluate,settle,screen,click=(qa[k]for k in ('digest','evaluate','settle','screen','click'))
TARGETS=((0,34),(13,126),(12,126))
WIDTHS=sorted(set(qa['WIDTHS'])|{342,343,425,426,699,700,701,840,841,999,1000,1001})
READ=(HERE/'measure.js').read_text('utf8')
figures=run_path(str(HERE/'figures.py'))['check']
GOAL='#income-evidence > summary'
STOCK='#stock-progress > summary'

def clean(s):
    return ' '.join((s or '').split())

def measure(b,width):
    state=evaluate(b,READ)
    assert state['viewport']==state['scroll']==width,(width,'viewport',state['scroll'])
    assert not state['errors'],(width,'geometry',state['errors'][:3])
    left,_,right,_=state['bounds']
    assert -.1<=left<right<=width+.1,(width,'panel outside page')
    assert re.search(r'\$\s*40(?:,\s*000|000|[kK])\b',clean(state['copy'])), 'Missing $40,000 context'
    assert clean(state['summary']), 'No name on the disclosure'
    assert len(state['rows'])==3,'Expected three income tracks'
    names=set()
    for i,(r,(n,m)) in enumerate(zip(state['rows'],TARGETS,strict=True)):
        title=clean(r['text'])
        assert title and title not in names,(i,'duplicate or missing title')
        names.add(title)
        assert r['role']=='progressbar'and clean(r['name'])==title,(i,'accessible name')
        assert (r['min'],r['now'],r['max'])==('0',str(n),str(m)),(i,'ARIA values')
        assert re.fullmatch(fr'{n}\s*/\s*{m}',clean(r['fraction'])),(i,'visible fraction',r['fraction'])
        assert clean(r['speech'])==f'{n} of {m}',(i,'spoken fraction',r['speech'])
        width_px=r['frame'][2]-r['frame'][0]
        filled=r['drawn'][2]-r['drawn'][0]
        assert abs(filled-width_px*n/m)<.5,(i,'rendered fraction',filled,width_px*n/m)
        assert abs(r['frame'][0]-r['drawn'][0])<.25,(i,'offset fill')
        r['fill_px']=filled
    for a,bound in re.findall(r'(?<![\d.])(\d+)\s*(?:/|(?:out\s+)?of)\s*(34|126)\b',clean(state['copy']),re.I):
        assert (int(a),int(bound)) in TARGETS,('conflicting figure',a,bound)
    return state

def accessibility(b,rows):
    nodes=b.call('Accessibility.getFullAXTree')['nodes']
    records=[]
    for row,(n,m) in zip(rows,TARGETS,strict=True):
        matching=[x for x in nodes if not x['ignored'] and x['role']['value']=='progressbar' and clean(x['name']['value'])==clean(row['text'])]
        assert len(matching)==1,('accessibility tree missing or ambiguous',row['text'])
        node=matching[0]
        props={p['name']:p['value']['value']for p in node['properties']if p['name']in ('valuemin','valuemax','valuetext')}
        assert node['value']['value']==n and props['valuemin']==0 and props['valuemax']==m,(node.get('value'),props)
        assert props['valuetext'] in ('',f'{n} of {m}'),props
        records.append(dict(name=node['name']['value'],number=n,**props))
    return records

def panels(b,income,stock):
    settle(b)
    actual=evaluate(b,"""const i=$('income-evidence'),s=$('stock-progress');
     return [i.open,s.open,i.matches('details'),s.matches('details'),all('#verified-progress .pu-track').length,
         all('#income-evidence .pu-track').length,all('#income-evidence .pu-track').filter(x=>x.checkVisibility({contentVisibilityAuto:true,opacityProperty:true,visibilityProperty:true})).length]""")
    assert actual==[income,stock,True,True,9,3,3 if income else 0],('disclosure state',actual)

def tab_to_income(b):
    for steps in range(1,61):
        b.key('Tab',9)
        if evaluate(b,"return document.activeElement.matches('#income-evidence > summary')"):
            settle(b)
            assert evaluate(b,"""const s=document.activeElement,r=s.getBoundingClientRect();
                return s.matches(':focus-visible')&&r.width>0&&r.top<innerHeight&&r.bottom>0"""),'keyboard focus off screen'
            return steps
    raise AssertionError('Cannot reach income disclosure with Tab')

def challenge(b,w):
    # Applied only in the generated rehearsal DOM. Never run on a supplied candidate.
    rejected=[]
    for reason,operation in (
        ('visible fraction',"q('.pu-num').innerText='1 / 34'"),
        ('ARIA values',"q('.pu-track').setAttribute('aria-valuenow','1')"),
        ('spoken fraction',"q('.pu-track').setAttribute('aria-valuetext','1 of 34')"),
        ('rendered fraction',"q('.pu-track > span').style.width='25%'"),
        ('conflicting figure',"q('.pu-note').innerText='14 of 126'"),
        ('geometry',"d.style.transform='translateY(-140px)'"),
        ('viewport',"d.style.width='2200px'")):
        saved=evaluate(b,"return $('income-evidence').outerHTML")
        evaluate(b,"const d=$('income-evidence'),q=x=>d.querySelector(x);"+operation)
        try:measure(b,w)
        except AssertionError as exc:
            assert reason in str(exc),(reason,str(exc))
            rejected.append(reason)
        else:raise AssertionError('Undetected '+reason)
        finally:evaluate(b,"$('income-evidence').outerHTML="+json.dumps(saved))
        measure(b,w)
    return rejected

def exercise(b,url,out,w,rehearsal,candidate):
    b.start()
    b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
    b.allowed={url}
    b.viewport(w)
    b.call('Page.navigate',url=url)
    qa['ready'](b,url)
    panels(b,False,False)
    t={'width':w,'images':{},'tab_steps':tab_to_income(b)}
    b.key('Enter',13)
    panels(b,True,False)
    assert evaluate(b,"return document.activeElement.matches('#income-evidence > summary')")
    b.key('Enter',13)
    panels(b,False,False)
    click(b,STOCK,keyboard=True)
    panels(b,False,True)
    click(b,GOAL)
    panels(b,True,True)
    t['both_open']=measure(b,w)
    if not rehearsal:t['historical_evidence']=figures(t['both_open'],TARGETS,candidate)
    t['accessibility']=accessibility(b,t['both_open']['rows'])
    screen(b,out,t,'income','#income-evidence')
    screen(b,out,t,'joint','#stock-progress')
    for px in WIDTHS:
        b.viewport(px)
        measure(b,px)
    b.viewport(w)
    settle(b)
    click(b,GOAL,keyboard=True)
    panels(b,False,True)
    click(b,GOAL,keyboard=True)
    panels(b,True,True)
    assert t['both_open']['copy']==measure(b,w)['copy'],'Copy changed on reopen'
    if rehearsal:t['rejected_mutations']=challenge(b,w)
    click(b,STOCK)
    panels(b,True,False)
    click(b,GOAL)
    panels(b,False,False)
    b.check()
    assert not b.events['Page.windowOpen']and not b.events['Network.loadingFailed']
    assert not any(x['type']in ('assert','error')for x in b.events['Runtime.consoleAPICalled'])
    t.update(external_requests=0,console_errors=0)
    return t

def run(candidate=None,expected=None,self_test=False):
    assert __debug__
    if self_test:
        assert candidate is expected is None
        page=run_path(str(HERE/'fixture.py'))['synthetic']()
    else:
        if not candidate or not re.fullmatch('[a-fA-F0-9]{16,64}',expected or ''):raise ValueError('Supply a local candidate and its SHA-256 or a prefix of at least 16 digits')
        if str(candidate).startswith(('//','\\')) or '://'in str(candidate):raise ValueError('Local path only')
        path=Path(candidate).resolve(strict=True)
        if path.is_dir():path=path/'Roadmap.html'
        assert path.suffix.lower()in('.txt','.html')
        page=path.read_bytes()
    meta,_=qa['static']['report'](page,expected)
    assert meta['same_program'],'Review changes to the original roadmap program before running'
    runs=HERE/'runs'
    runs.mkdir(exist_ok=True)
    mode='rehearsal'if self_test else'candidate'
    out=Path(mkdtemp(dir=runs,prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+mode+'-'+meta['sha256'][:8]+'-'))
    print(out.relative_to(HERE).as_posix(),flush=True)
    report=dict(mode=mode,sha256=meta['sha256'],widths=WIDTHS,targets=TARGETS,tests=[],status='incomplete')
    try:
        with TemporaryDirectory(dir=HERE,prefix='goal-')as temp:
            launch=Path(temp)/'Roadmap.html'
            launch.write_bytes(page)
            for w in (390,1366):
                b=qa['browser'](str(Path(temp)/f'disposable-{w}'))
                try:report['tests'].append(exercise(b,launch.as_uri(),out,w,self_test,meta['sha256']))
                finally:b.close()
                print(w,'passed',flush=True)
        if not self_test:assert path.read_bytes()==page
        report['status']='passed'
    except Exception as error:
        report['error']=str(error)[:400]
        raise
    finally:(out/'Receipt.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')

if __name__=='__main__':
    cli=ArgumentParser()
    choice=cli.add_mutually_exclusive_group(required=True)
    choice.add_argument('--source')
    choice.add_argument('--self-test',action='store_true')
    cli.add_argument('--expected')
    a=cli.parse_args()
    run(a.source,a.expected,a.self_test)
