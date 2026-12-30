"""Expanded stock section and progressbar checks using the existing offline harness."""
from argparse import ArgumentParser
from datetime import datetime,timezone
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
import json

HERE=Path(__file__).resolve().parent
qa=run_path(str(HERE/'verify.py'))
static=qa['static']
digest=static['digest']
evaluate,click,ready,screen,settle=(qa[k]for k in ['evaluate','click','ready','screen','settle'])
FIRST='4e9ad2426e7195e03b41267ef7b0924bbb6a03fe6d8efe22915aa13682760e0d'
NAMES=['Market checks','Verified paper sales','Alpaca readings','Timed intervals','Paper connections',
       'Parallel tests','Earlier Apple samples','New stock examples','News comparisons']
MAX=[4,100,6,3,2,10,20,12,3]
PULSE='a450d5b7d898175a34f4d27df3c6bc01c3a0843e3f47208423e4896a6fe8f8a9'

def inspect(b,w,expected):
    data=evaluate(b,"""const group=$('verified-progress');
     const rects=all('#verified-progress [role="progressbar"]').map(bar=>{
       const frame=bar.getBoundingClientRect(),fill=bar.firstElementChild.getBoundingClientRect(),p=bar.parentElement;
       const fraction=p.querySelector('.pu-num,.pu-val span').textContent;
       const title=p.querySelector('.pu-name,b').textContent;
       const percent=p.querySelector('.pu-val b')?.textContent;
       return {title,fraction,percent,min:+bar.getAttribute('aria-valuemin'),max:+bar.getAttribute('aria-valuemax'),
        now:+bar.getAttribute('aria-valuenow'),label:bar.getAttribute('aria-label'),speech:bar.getAttribute('aria-valuetext'),
        width:frame.width,filled:fill.width,visible:!!bar.getClientRects().length&&frame.width>0,
        left:frame.left,right:frame.right,top:frame.top,bottom:frame.bottom};
     });
     const clipped=[group,...group.querySelectorAll('*')].filter(n=>n.clientWidth>0&&n.getClientRects().length&&n.scrollWidth>n.clientWidth+1)
         .map(n=>n.className||n.nodeName);
     return {viewport:innerWidth,scroll:document.documentElement.scrollWidth,clipped,rects,
        summary:group.querySelector('summary').innerText,note:group.querySelector('.pu-note').innerText,
        fine:group.querySelector('.pu-fine').innerText};
    """)
    assert data['viewport']==data['scroll']==w and not data['clipped'],(w,data['clipped'],data['scroll'])
    rects=data['rects']
    assert len(rects)==9
    for i,(r,name,n,m)in enumerate(zip(rects,NAMES,expected,MAX,strict=True)):
        assert r['visible']and r['left']>=0 and r['right']<=w+.1,(w,name)
        assert r['label']==r['title']==name and r['speech']==f'{n} of {m}' and r['fraction']==f'{n} / {m}',r
        assert r['min']==0 and r['max']==m and r['now']==n and 0<=n<=m,r
        assert abs(r['width']*n/m-r['filled'])<.5,r
        if i<4:assert r['percent']==str(round(n*100/m))+'%',r
        for other in rects[:i]:
            assert min(r['right'],other['right'])<=max(r['left'],other['left'])+.1 or min(r['bottom'],other['bottom'])<=max(r['top'],other['top'])+.1
    return data

def run(source,expected,values):
    assert __debug__
    if str(source).startswith(('//','\\\\')) or '://'in str(source):raise ValueError
    src=Path(source).resolve(strict=True)
    if src.is_dir():src=src/'Roadmap.html'
    page=src.read_bytes()
    meta,_=static['report'](page,expected)
    assert meta['same_program']
    if values is None:
        assert meta['sha256']==FIRST,'Supply --counts readings intervals examples news for a new candidate'
        values=[3,1,4,0]
    readings,intervals,examples,news=values
    numbers=[1,0,readings,intervals,2,10,20,examples,news]
    peer=(static['PUBLIC'].parent/'Pip-Pulse/Pulse.html').read_bytes()
    assert digest(peer)==PULSE
    out=Path(mkdtemp(dir=HERE/'runs',prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+meta['sha256'][:8]+'-bars-'))
    print('Evidence',out.relative_to(HERE).as_posix(),flush=True)
    audit={'sha256':meta['sha256'],'counts':numbers,'widths':qa['WIDTHS'],'tests':[],'status':'incomplete'}
    try:
        with TemporaryDirectory(dir=HERE,prefix='bars-')as tmp:
            local=Path(tmp)/'Pip-Strategies/Roadmap.html'
            pulse=Path(tmp)/'Pip-Pulse/Pulse.html'
            for location,raw in [(local,page),(pulse,peer)]:
                location.parent.mkdir()
                location.write_bytes(raw)
            url=local.as_uri()
            sibling=pulse.as_uri()+'#prices'
            for w in (390,1366):
                t={'width':w,'images':{}}
                with TemporaryDirectory(dir=HERE,prefix='blank-')as temp:
                    b=qa['browser'](str(Path(temp)/'isolated'))
                    try:
                        b.start()
                        b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
                        b.allowed={url,sibling,pulse.as_uri()}
                        b.viewport(w)
                        b.call('Page.navigate',url=url)
                        ready(b,url)
                        assert not evaluate(b,"return $('stock-progress').open")
                        assert evaluate(b,"return all('#verified-progress .pu-grid [role=progressbar]').length")==4
                        for keyboard in (True,False,True):
                            click(b,'#stock-progress > summary',keyboard=keyboard)
                            settle(b)
                            assert evaluate(b,"return $('stock-progress').open")==keyboard
                        t['values']=inspect(b,w,numbers)
                        screen(b,out,t,'open','#verified-progress')
                        screen(b,out,t,'detail','#stock-progress')
                        for px in qa['WIDTHS']:
                            b.viewport(px)
                            inspect(b,px,numbers)
                        b.viewport(w)
                        qa['common']['local_link'](b,sibling,w==390)
                        assert evaluate(b,"return !$('prices').hidden")
                        qa['common']['step'](b,-1,url)
                        assert evaluate(b,"return $('nav').querySelectorAll('button').length")==6
                        b.check()
                        assert not b.events['Page.windowOpen']and not b.events['Network.loadingFailed']
                        assert not any(e['type']in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
                        t.update(external_requests=0,console_errors=0,prices_link=True,back=True)
                        audit['tests'].append(t)
                        print(w,'pass',numbers,flush=True)
                    finally:b.close()
        audit['status']='passed'
    finally:(out/'Receipt.json').write_text(json.dumps(audit,indent=2,ensure_ascii=False)+'\n',encoding='utf8')

if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('--source',default=HERE/'First-4e9ad242.txt')
    parser.add_argument('--expected')
    parser.add_argument('--counts',type=int,nargs=4,metavar=('READINGS','INTERVALS','EXAMPLES','NEWS'))
    a=parser.parse_args()
    run(a.source,a.expected,a.counts)
