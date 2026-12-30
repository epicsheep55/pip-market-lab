"""Offline QA for a supplied candidate or the captured original. No changes to public paths."""
from argparse import ArgumentParser
from base64 import b64decode
from datetime import datetime,timezone
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
from urllib.parse import urlsplit,unquote
import json

HERE=Path(__file__).resolve().parent
static=run_path(str(HERE/'inspect_page.py'))
digest=static['digest']
browser=run_path(str(HERE.parent/'browser.py'))['LocalBrowser']
common=run_path(str(HERE.parent/'roundtrip/verify.py'))
ready,settle=common['ready'],common['settle']
click=run_path(str(HERE.parent/'browser_checks.py'))['click']
WIDTHS=(320,344,360,375,390,414,480,560,640,734,735,736,768,920,1024,1280,1366,1600)
SCORE=static['RATIOS']

def evaluate(b,code):
    return b.evaluate("(()=>{const $=id=>document.getElementById(id),all=s=>Array.from(document.querySelectorAll(s));"+code+"})()")

def screen(b,out,log,name,selector=''):
    if selector:
        b.evaluate("document.querySelector("+json.dumps(selector)+").scrollIntoView({block:'start',behavior:'instant'})")
    else:b.evaluate('window.scrollTo({top:0,behavior:"instant"})')
    settle(b)
    w=log['width']
    y=b.evaluate("scrollY")
    h=min(1660 if w<600 else 1090,b.evaluate('document.documentElement.scrollHeight')-y)
    raw=b64decode(b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,
                   clip=dict(x=0,y=y,width=w,height=h,scale=1))['data'])
    file=f'{name}-{w}.png'
    (out/file).write_bytes(raw)
    log['images'][file]=digest(raw)

def state(b,index,model,moved=True):
    info=evaluate(b,"""const buttons=all('#nav button');
        const links=all('a[href]').map(a=>a.getAttribute('href'));
        return {current:buttons.map((a,i)=>a.getAttribute('aria-current')==='step'?i:-1).filter(i=>i>=0),
         steps:buttons.map(x=>{const mini=x.querySelector('.mini'),f=x.querySelector('.mini span');
            return {target:x.getAttribute('aria-controls'),value:x.querySelector('.value')?.innerText,
               text:x.innerText,percent:f?.style.width??null,rendered:f?f.offsetWidth/mini.clientWidth*100:null}}),
         heading:$('headline').textContent,status:$('stage').textContent,owner:$('owner').textContent,
         panelFocus:document.activeElement===$('panel'),hidden:$('track').hidden,
         ratio:$('ratio').textContent,pct:$('pct').textContent,meter:$('bar').value,max:$('bar').max,
         evidence:$('read').getAttribute('href'),jobTitles:all('#jobs li h3').map(x=>x.textContent),
         statuses:all('#jobs li i').map(x=>x.getAttribute('aria-label')),links};
    """)
    assert info['current']==[index] and len(info['steps'])==6
    if moved:assert info['panelFocus'],index
    for j,(btn,r)in enumerate(zip(info['steps'],model['steps'],strict=True)):
        assert btn['target']=='panel' and r['title'] in btn['text'],(j,btn)
        num,den=SCORE[j]
        if den:
            pc=int(num*100/den)
            assert f'{num} / {den}' in btn['value'] and btn['percent']==str(pc)+'%',btn
            assert abs(btn['rendered']-pc)<1.2,btn
        else:assert btn['percent']is None
    row=model['steps'][index]
    assert info['heading']==row['title'] and info['status']==row['near'] and row['who'] in info['owner']
    assert info['evidence']==model['links'][row['link']]
    assert info['jobTitles']==[x[1]for x in row['todo']]
    assert info['statuses']==[{'done':'Done','stop':'Blocked','wait':'Pending'}[x[0]]for x in row['todo']]
    n,d=SCORE[index]
    assert info['hidden']==(d is None)
    if d:
        assert info['max']==100 and info['meter']==n*100/d and info['pct']==str(int(n*100/d))+'%'
        if d>1:assert f'{n} of {d}' in info['ratio']
    return info

def widths(b,log,name):
    for w in WIDTHS:
        b.viewport(w)
        findings=evaluate(b,"""const clipped=all('h1,h2,h3,#nav button,#nav span.value,#ratio,#pct,header a,main a,main button,summary')
          .filter(x=>x.getClientRects().length && x.clientWidth>0 && x.scrollWidth>x.clientWidth+2)
          .map(el=>el.id||el.innerText.slice(0,52));
          return [innerWidth,document.documentElement.scrollWidth,clipped];""")
        if findings!=[w,w,[]]:log['layout'].append([name,w,findings])
    b.viewport(log['width'])
    settle(b)

def exercise(b,model,doc,url,out,width):
    log={'width':width,'steps':[],'images':{},'layout':[],'controls':{},'shortcuts':[]}
    b.viewport(width);b.allowed={url}
    b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
    b.call('Page.navigate',url=url)
    ready(b,url)
    first=state(b,0,model,False)
    screen(b,out,log,'top')
    seen=set(first['links'])
    for i in (1,2,3,4,5,0):
        click(b,'#nav button:nth-child('+str(i+1)+')',keyboard=(i+width)%2==0)
        settle(b)
        report=state(b,i,model)
        seen.update(report.pop('links'))
        log['steps'].append(report)
        widths(b,log,'step'+str(i+1))
        if i in (0,3,5):screen(b,out,log,'step'+str(i+1),'#panel')
    for i in (1,2,3,4,5,0):
        click(b,'#go',keyboard=width==390)
        settle(b)
        report=state(b,i,model)
        seen.update(report['links'])
    details=evaluate(b,"return all('details').filter(x=>!x.hidden).map(x=>x.id)")
    for key in details:
        if not key:continue
        summary=evaluate(b,"const e=$("+json.dumps(key)+");if(!e||e.open||!e.getClientRects().length)return false;e.querySelector('summary').focus();return true;")
        if summary:
            b.key('Enter',13);settle(b)
            assert evaluate(b,"return $("+json.dumps(key)+").open"),key
    log['details']=evaluate(b,"return all('details[open]').map(x=>x.id)")
    widths(b,log,'expanded')
    changes=evaluate(b,"""const stats={};
       for(const input of all('select').filter(x=>x.getClientRects().length)){
          const values=[...input.options].map(o=>o.value),initial=input.value;
          for (const val of [...values,initial]){input.value=val;input.dispatchEvent(new Event('change',{bubbles:true}))}
          stats[input.id]=values.length;
       }
       const presets=all('[data-fee]');
       for (const x of presets){
          x.click();
          if($('allowance').value!==x.dataset.fee || x.getAttribute('aria-pressed')!=='true')throw Error('Fee controls disagree');
       }
       stats.feeButtons=presets.length;
       return stats;""")
    log['controls'].update(changes)
    seen.update(evaluate(b,"return all('a[href]').map(x=>x.getAttribute('href'))"))
    for shortcut,rule,period in [('latest','47','restart'),('showruns','0','full')]:
        click(b,'#'+shortcut,keyboard=True)
        settle(b)
        result=state(b,1,model,False)
        seen.update(result['links'])
        actual=evaluate(b,"return [$('rule').value,$('period').value,document.activeElement.id]")
        assert actual==[rule,period,'rule'],actual
        log['shortcuts'].append(actual)
        if shortcut=='latest':
            pairs=evaluate(b,"""const results=[];
             for(const r of $('rule').options)for(const p of $('period').options){
               $('rule').value=r.value;$('period').value=p.value;
               $('rule').dispatchEvent(new Event('change',{bubbles:true}));
               results.push([r.value,p.value,$('method').getAttribute('href'),$('verdict').textContent.length]);
             }
             return results;""")
            for r,p,a,n in pairs:
                assert a==model['links']['hist'+r]and n
                seen.add(a)
            log['comparison_pairs']=len(pairs)
            log['controls']['rule']=len(set(v[0]for v in pairs))
            log['controls']['period']=len(set(v[1]for v in pairs))
        click(b,'#nav button:first-child',keyboard=True)
        settle(b)
    assert state(b,0,model)['heading']==model['steps'][0]['title']
    for target in seen:
        static['local_target'](target)
    log['destinations']=sorted(seen)
    log['not_assigned']=sorted(set(doc['links'])-seen)
    b.check()
    assert not b.events['Page.windowOpen'] and not b.events['Network.loadingFailed']
    assert not any(e['type']in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
    log.update(network_requests=0,console_errors=0)
    return log

def run(source,expected=None):
    assert __debug__
    if str(source).startswith(('//','\\\\'))or '://' in str(source):raise ValueError('Local candidate only')
    path=Path(source).resolve(strict=True)
    if path.is_dir():path=path/'Roadmap.html'
    assert path.suffix.lower()in ('.html','.txt')
    raw=path.read_bytes()
    doc,model=static['report'](raw,expected)
    assert doc['same_program'],'Inline program differs from the reviewed baseline. Inspect code delta before rendering.'
    root=HERE/'runs';root.mkdir(exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+doc['sha256'][:8]+'-'
    out=Path(mkdtemp(dir=root,prefix=stamp))
    print('Evidence',out.relative_to(HERE).as_posix(),flush=True)
    audit={'candidate':doc,'widths':WIDTHS,'incoming':static['incoming'](),'tests':[],'status':'incomplete'}
    try:
        with TemporaryDirectory(dir=HERE,prefix='files-')as tmp:
            page=Path(tmp)/'Roadmap.html';page.write_bytes(raw)
            for w in (390,1366):
                with TemporaryDirectory(dir=HERE,prefix='isolated-')as profile:
                    b=browser(str(Path(profile)/'blank'))
                    try:
                        b.start()
                        log=exercise(b,model,doc,page.as_uri(),out,w)
                        audit['tests'].append(log)
                        print(w,'layout findings',log['layout'][:3],'unassigned',log['not_assigned'][:8],flush=True)
                    finally:b.close()
        assert path.read_bytes()==raw
        audit['status']='review warnings'if any(t['layout']for t in audit['tests'])else'passed'
        return audit
    finally:(out/'Receipt.json').write_text(json.dumps(audit,indent=2,ensure_ascii=False)+'\n',encoding='utf8')

if __name__=='__main__':
    opt=ArgumentParser()
    opt.add_argument('--source',type=Path,default=static['OLD'])
    opt.add_argument('--expected',help='Optional expected SHA-256 or its prefix')
    args=opt.parse_args()
    raise SystemExit(int(run(args.source,args.expected)['status']!='passed'))
