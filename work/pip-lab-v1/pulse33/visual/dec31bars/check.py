"""Verify the 31 December study in an isolated copy of the staged Roadmap."""
from argparse import ArgumentParser
from datetime import datetime,timezone
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
import json,re

HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[1]
BASE=run_path(str(HERE.parent/'amountroad/check.py'))
qa=BASE['qa']
digest,click,evaluate,screen,settle,ready,state=(qa[k]for k in ('digest','click','evaluate','screen','settle','ready','state'))
ORIGIN=PULSE/'operator/roadmap/dec31b/Roadmap.html'
WIDTHS=BASE['WIDTHS']
DETAILS=('dec31-study',*BASE['DETAILS'])
PREV=BASE['COUNTS']
PREV=[('Stock examples' if title=='New stock examples' else title,n,d)for title,n,d in PREV]
EXPECTED={
    'top':[PREV[0],PREV[1],PREV[6],('Offline reader tests',75,75)],
    'amount-steps':[],
    'later-stock':PREV[4:6],
    'stock-progress':PREV[2:4]+PREV[7:12],
    'income-evidence':PREV[12:],
    'dec31-study':[('Taiwan closes',0,10),('US readings',0,2),('News pair',0,1),('Fixed stocks',0,4)]}
MEASURE=BASE['MEASURE'].replace('rect(t.firstElementChild)]',"""rect(t.firstElementChild),
    t.closest('details')?.id||'top',p.querySelector('.pu-val b')?.innerText||null,
    t.checkVisibility({opacityProperty:true,visibilityProperty:true}),t.hasAttribute('aria-valuemin'),
    t.hasAttribute('aria-valuenow'),t.hasAttribute('aria-valuemax')]""")
QA_PIN='5841a1b81d7df2abfe8659815c74b9d0ac6bec663f0d52aa12d5fb3d253afcfb'
PREFLIGHT='05b130db78e2f935a2e20af8bae90919e31bd35d79c87f347c83d938f621a348'
PLAN='13e81f93d012e8ea6827894bf32fae86a9b6c9c1a01d30b2de66c51a4a32ec89'

def baseline(source,sha):
    assert digest((HERE.parent/'amountroad/check.py').read_bytes())==QA_PIN
    meta,model=qa['static']['report'](source,sha)
    previous,old_model=qa['static']['report'](BASE['ORIGIN'].read_bytes(),BASE['PIN'])
    assert meta['same_program'] and meta['legacy_delimiter_preserved']
    assert model['steps']==old_model['steps'],'previous six steps changed'
    assert set(previous['links'])<=set(meta['links']),sorted(set(previous['links'])-set(meta['links']))
    pre=(PULSE/'operator/yearend/Preflight.json').read_bytes()
    plan=(PULSE/'operator/yearend/Plan.md').read_bytes()
    assert digest(pre)==PREFLIGHT and digest(plan)==PLAN
    pre=json.loads(pre)
    assert pre['tests']==len(pre['checks'])==75 and pre['fictional_only'] and pre['market_calls']==pre['orders']==0
    assert b'AAPL, AMZN, GOOGL and NVDA'in plan and b'15:00'in plan and b'20:00'in plan
    return meta,model

def measure(b,w,expanded):
    d=evaluate(b,MEASURE)
    assert d['width']==d['scroll']==w and not d['bad'],('overflow',w,d['scroll'],d['bad'])
    assert len(d['tracks'])==20 and len(d['panels'])==5,(w,len(d['tracks']),len(d['panels']))
    assert {p[0]for p in d['panels']}==set(DETAILS)
    previous=[]
    for name,op,(left,top,right,bottom)in d['panels']:
        assert op==expanded and -.1<=left<right<=w+.1 and top<bottom,(name,w)
        assert all(bottom<=t+.1 or top>=u-.1 for t,u in previous),('panel overlap',name,w)
        previous.append((top,bottom))
    for group,expected in EXPECTED.items():
        rows=[t for t in d['tracks']if t[9]==group]
        if group=='top':assert [t[0] for t in rows]==[t[0]for t in expected],rows
        else:assert sorted(t[0]for t in rows)==sorted(t[0]for t in expected),(group,[t[0]for t in rows],expected)
        for label,n,m in expected:
            row=next(t for t in rows if t[0]==label)
            assert row[1:5]==[f'{n} of {m}',0,n,m]and all(row[12:15]),('ARIA',label,row)
            assert row[11]==(expanded or group=='top'),('visibility',w,group,label,row)
            if not expanded and group!='top':continue
            assert row[5:7]==[label,f'{n} / {m}'],('text',w,label,row)
            left,top,right,bottom=row[7];fill,_,end,_=row[8]
            assert -.1<=left<right<=w+.1 and top<bottom and abs(fill-left)<.1,(label,w,row)
            assert abs(end-fill-(right-left)*n/m)<.5,('fill',w,label,row)
            if group=='top':assert row[10]==f'{100*n/m:.0f}%',('percent',label,row[10])
    return d

def exercise(b,out,w,file,peers,model):
    url=file.as_uri()
    b.start()
    b.allowed={url,*peers}
    b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
    b.viewport(w)
    b.call('Page.navigate',url=url)
    ready(b,url)
    log={'width':w,'images':{},'navigation':[],'links':[],'panels':{}}
    screen(b,out,log,'top')
    assert state(b,0,model,False)['current']==[0]
    for px in WIDTHS:
        b.viewport(px)
        measure(b,px,False)
    b.viewport(w)
    for idx in (1,2,3,4,5,0):
        click(b,f'#nav button:nth-child({idx+1})',keyboard=(idx+w)%2==0)
        settle(b)
        log['navigation'].append(state(b,idx,model)['heading'])
    for idx in (1,2,3,4,5,0):
        click(b,'#go',keyboard=w==390);settle(b)
        state(b,idx,model)
    for key in DETAILS:
        selector='#'+key+' > summary'
        for via in (True,False,True):
            click(b,selector,keyboard=via)
            settle(b)
            assert evaluate(b,"return $('"+key+"').open")==via,key
            if via:assert evaluate(b,"return document.activeElement.matches("+json.dumps(selector)+")")
        log['panels'][key]=evaluate(b,"return $('"+key+"').innerText")
        if key=='dec31-study':screen(b,out,log,'study','#dec31-study')
    screen(b,out,log,'history','#stock-progress')
    screen(b,out,log,'all','#verified-progress')
    log['legacy']=evaluate(b,"return all('details:not(.pu-details)').map(x=>x.id)")
    assert len(log['legacy'])==11
    for identifier in log['legacy']:
        target='#'+identifier+' > summary'
        click(b,target,keyboard=True)
        assert evaluate(b,"return $('"+identifier+"').open"),identifier
    assert evaluate(b,"return all('details[open]').length")==16
    log['readout']=measure(b,w,True)
    log['head']=evaluate(b,"return $('verified-progress').querySelector('.pu-grid').innerText")
    log['fine']=evaluate(b,"return $('verified-progress').querySelector('.pu-fine').innerText")
    for px in WIDTHS:
        b.viewport(px)
        measure(b,px,True)
    b.viewport(w)
    for i,target in enumerate(peers):
        tail=target.split('/')[-1]
        selector='[aria-label="Newest stock reports"] a[href="../Pip-Pulse/'+tail+'"]'
        if not evaluate(b,'return all('+json.dumps(selector)+').length'):selector='#verified-progress > .pu-links a[href="../Pip-Pulse/'+tail+'"]'
        click(b,selector,keyboard=i%2==0)
        ready(b,target)
        if tail.endswith('#intraday'):assert evaluate(b,"return $('intraday').getBoundingClientRect().top<innerHeight")
        elif tail=='StockLab.html':assert evaluate(b,"return $('choice').options.length===8")
        else:assert evaluate(b,"return $('day').checked")
        qa['common']['step'](b,-1,url)
        assert evaluate(b,"return all('#nav button').length===6")
        log['links'].append(tail)
    b.check()
    assert not b.events['Page.windowOpen']and not b.events['Network.loadingFailed']
    assert not any(e['type']in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
    log.update(external_requests=0,console_errors=0)
    return log

def run(source,expected):
    assert __debug__
    assert not str(source).startswith(('//','\\'))and '://'not in str(source)
    src=Path(source).resolve(strict=True)
    if src.is_dir():src=src/'Roadmap.html'
    raw=src.read_bytes()
    assert digest(raw)==expected
    root=HERE/'runs';root.mkdir(exist_ok=True)
    out=Path(mkdtemp(dir=root,prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+expected[:8]+'-'))
    print(out.relative_to(HERE),flush=True)
    result=dict(status='incomplete',sha256=expected,tests=[],widths=WIDTHS,preflight=PREFLIGHT)
    try:
        meta,model=baseline(raw,expected)
        result['candidate']=meta
        with TemporaryDirectory(dir=HERE,prefix='reports-')as tmp:
            first=Path(tmp)/'Pip-Strategies/Roadmap.html'
            first.parent.mkdir()
            first.write_bytes(raw)
            peers=[]
            for name,pin in BASE['FROZEN'].items():
                contents=(BASE['PUBLIC']/name).read_bytes()
                assert digest(contents)==pin
                target=Path(tmp)/'Pip-Pulse'/name
                target.parent.mkdir(exist_ok=True);target.write_bytes(contents)
                peers.append(target.as_uri())
                if name=='StockLab.html':peers.append(target.as_uri()+'#intraday')
            for w in (390,1366):
                b=qa['browser'](str(Path(tmp)/f'blank-{w}'))
                try:result['tests'].append(exercise(b,out,w,first,peers,model))
                finally:b.close()
                print(w,'pass',flush=True)
        assert src.read_bytes()==raw
        result['status']='passed'
    except Exception as e:
        result['error']=str(e)[:800]
        raise
    finally:(out/'Receipt.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    return out

if __name__=='__main__':
    cli=ArgumentParser()
    cli.add_argument('--source',default=ORIGIN)
    cli.add_argument('--expected',default='3bde4e8860b817c6314833cfbd5cdc501e16984ea2e2af3281cf0d0d3da28071')
    args=cli.parse_args()
    run(args.source,args.expected)
