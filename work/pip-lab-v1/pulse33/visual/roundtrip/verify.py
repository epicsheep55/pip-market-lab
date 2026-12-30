"""Local five-route Pulse navigation checks. No files outside the test folder are modified."""
from argparse import ArgumentParser
from base64 import b64decode
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
from time import sleep
import json

HERE=Path(__file__).resolve().parent
ROUTES=('overview','prices','news','simulations','teams')
WIDTHS=(320,360,390,412,480,540,680,768,920,921,1024,1200,1366,1600)


def local(file):
    return run_path(str(HERE/file))


def digest(data):
    return sha256(data).hexdigest()


def ready(b,url):
    for _ in range(150):
        try:
            if b.evaluate("document.readyState==='complete'&&location.href==="+json.dumps(url)):break
        except RuntimeError as exc:
            if 'context' not in str(exc).lower() and 'navigat' not in str(exc).lower():raise
        sleep(.04)
    else:raise AssertionError('The expected local route did not open')
    settle(b)
    assert b.evaluate('navigator.onLine===false')
    b.check()


def settle(b):
    b.evaluate("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")


def observations(b,tag,expected):
    info=b.evaluate("""(()=>{
    const visible=element=>!!(element&&element.getClientRects().length&&getComputedStyle(element).visibility==='visible');
    const live=Array.from(document.querySelectorAll('a[href]')).filter(visible);
    const routes=live.filter(a=>a.href.split('#')[0]===location.href.split('#')[0]).map(a=>a.hash.slice(1));
    const active=live.filter(a=>['true','page','location'].includes(a.getAttribute('aria-current'))).map(a=>a.hash.slice(1));
    const main=document.querySelector('main')||document.body;
    const headings=Array.from(main.querySelectorAll('h1,h2,[role=heading]')).filter(visible).map(n=>n.innerText.trim());
    const controls=Array.from(main.querySelectorAll('button,input,select,summary,[role=button]')).filter(visible);
    return {routes,active,headings,content:main.innerText,controls:controls.length,
      bar:live.some(a=>a.href.split('#')[0].endsWith('/Pip.html')&&!a.target)};
    })()""")
    assert set(ROUTES)<=set(info['routes']),(tag,'incomplete route set')
    assert info['bar'],(tag,'no visible Pip return')
    assert info['headings'] and info['content'].strip(),(tag,'empty view')
    if set(info['active']).intersection(ROUTES):
        assert set(info['active']).intersection(ROUTES)=={tag},(tag,'wrong active view')
    if expected is not None:
        assert info['headings'][0]==expected,(tag,'title disagrees with direct entry')
    return info


def route_selector(b,address):
    path=b.evaluate("""(()=>{
        const target="""+json.dumps(address)+""";
        const a=Array.from(document.querySelectorAll('a[href]')).find(x=>x.href===target&&
              !x.target&&x.getClientRects().length&&getComputedStyle(x).visibility==='visible');
        if(!a)return null;
        const p=[];
        for(let el=a;el&&el!==document.body;el=el.parentElement)p.unshift(':nth-child('+(Array.from(el.parentNode.children).indexOf(el)+1)+')');
        return 'body > '+p.join(' > ');
    })()""")
    assert path,'Missing local route'
    return path


def local_link(b,url,keyboard):
    selector=json.dumps(route_selector(b,url))
    if keyboard:
        b.evaluate("document.querySelector("+selector+").focus()")
        assert b.evaluate("document.activeElement.matches("+selector+")")
        b.key('Enter',13)
    else:
        b.evaluate("document.querySelector("+selector+").scrollIntoView({block:'center',behavior:'instant'})")
        settle(b)
        x,y,hit=b.evaluate("""(()=>{
         const a=document.querySelector("""+selector+"""),r=a.getBoundingClientRect();
         const x=r.left+r.width/2,y=r.top+r.height/2;
         return [x,y,a.contains(document.elementFromPoint(x,y))];
        })()""")
        assert hit,'Blocked local action'
        for op in ('mousePressed','mouseReleased'):
            b.call('Input.dispatchMouseEvent',type=op,x=x,y=y,button='left',clickCount=1)
    ready(b,url)


def check_disclosure(b):
    index=b.evaluate("Array.from(document.querySelectorAll('details>summary')).findIndex(x=>x.getClientRects().length>0)")
    if index<0:return 0
    node="document.querySelectorAll('details>summary')["+str(index)+"]"
    b.evaluate(node+'.focus()')
    start=b.evaluate(node+'.parentElement.open')
    b.key('Enter',13)
    assert b.evaluate(node+'.parentElement.open')!=start
    b.key('Enter',13)
    assert b.evaluate(node+'.parentElement.open')==start
    return 1


def geometry(b,requested,tag):
    for w in WIDTHS:
        b.viewport(w)
        dims=b.evaluate("[innerWidth,document.documentElement.scrollWidth]")
        assert dims==[w,w],(tag,'overflow',dims)
    b.viewport(requested)
    settle(b)


def snapshot(b,path,name,w):
    b.evaluate("window.scrollTo({top:0,behavior:'instant'})")
    settle(b)
    h=1600 if w<500 else 1100
    raw=b64decode(b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,
                    clip=dict(x=0,y=0,width=w,height=h,scale=1))['data'])
    fname=f'{name}-{w}.png'
    (path/fname).write_bytes(raw)
    return {fname:digest(raw)}


def step(b,delta,address):
    history=b.call('Page.getNavigationHistory')
    record=history['entries'][history['currentIndex']+delta]
    assert record['url']==address,'History differs from selected route'
    b.call('Page.navigateToHistoryEntry',entryId=record['id'])
    ready(b,address)


def reload_document(b,address):
    origin=b.evaluate("performance.timeOrigin")
    b.call('Page.reload',ignoreCache=True)
    for _ in range(150):
        try:
            if b.evaluate('performance.timeOrigin')!=origin:break
        except RuntimeError as e:
            if 'context' not in str(e).lower():raise
        sleep(.04)
    else:raise AssertionError('Local reload timeout')
    ready(b,address)


def navigate(b,folder,destination,width,fixture):
    portal=(folder/'Pip.html').as_uri()
    main=(folder/'Pulse.html').as_uri()
    addresses={key:main+'#'+key for key in ROUTES}
    b.allowed={portal,main,*addresses.values()}
    result=dict(width=width,routes={},captures={},back=0,forward=0,disclosures=0)
    b.viewport(width)
    first={}
    visible={}
    for name,url in addresses.items():
        b.call('Page.navigate',url=url)
        ready(b,url)
        reload_document(b,url)
        geometry(b,width,name)
        item=observations(b,name,None)
        first[name]=item['headings'][0]
        visible[name]=item['content']
        result['routes'][name]={'title':first[name],'controls':item['controls'],'current':name in item['active'],
                       'visible_text_sha256':digest(item['content'].encode('utf8'))}
        result['disclosures']+=check_disclosure(b)
        if not fixture:result['captures'].update(snapshot(b,destination,name,width))
    assert len({r['visible_text_sha256'] for r in result['routes'].values()})==5,'Duplicate route content'
    b.call('Page.navigate',url=addresses['overview'])
    ready(b,addresses['overview'])
    for name in ROUTES[1:]:
        local_link(b,addresses[name],width>500)
        observations(b,name,first[name])
    for delta,sequence in ((-1,reversed(ROUTES[:-1])),(1,ROUTES[1:])):
        for name in sequence:
            step(b,delta,addresses[name])
            observations(b,name,first[name])
            result['back' if delta==-1 else 'forward']+=1
    result['route_controls']='fixture' if fixture else 'awaiting operator-specific review'
    return_url=b.evaluate("""Array.from(document.querySelectorAll('a[href]')).find(x=>
      x.href.split('#')[0].endsWith('/Pip.html')&&!x.target&&x.getClientRects().length)?.href""")
    assert return_url and return_url.split('#')[0]==portal
    b.allowed.add(return_url)
    local_link(b,return_url,width<500)
    assert b.evaluate("document.querySelector('.pulse-link')?.textContent==='Prices & simulations'")
    local_link(b,main,True)
    observations(b,'overview',first['overview'])
    result['returned']=True
    b.check()
    assert not b.events['Page.windowOpen'] and not b.events['Network.loadingFailed']
    assert not any(e['type'] in ('error','assert') for e in b.events['Runtime.consoleAPICalled'])
    result.update(external_requests=0,console_errors=0)
    return result,visible


def run(source=None):
    assert __debug__
    fixture=source is None
    copies=local('../wrap.py')['pages']()
    if fixture:
        page=local('fixture.py')['document']()
        root=None
    else:
        if str(source).startswith(('\\\\','//')) or '://' in str(source):raise ValueError('Local reports only')
        resolved=Path(source).resolve(strict=True)
        root=resolved if resolved.is_dir() else None
        file=root/'Pulse.html' if root else resolved
        assert file.name=='Pulse.html' and not file.is_symlink()
        page=file.read_bytes()
    static=local('critic/verify.py')['run'](page)
    Browser=local('../browser.py')['LocalBrowser']
    all_pages={**copies,'Pulse.html':page}
    audit={'mode':'fixture' if fixture else 'operator','widths':WIDTHS,'tests':[],
           'checks':static,'hashes':{name:digest(raw) for name,raw in all_pages.items()}}
    out=HERE/'runs'
    out.mkdir(exist_ok=True)
    prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+audit['mode']+'-'
    destination=Path(mkdtemp(dir=out,prefix=prefix))
    print('Evidence',destination.relative_to(HERE).as_posix(),flush=True)
    try:
        with TemporaryDirectory(dir=HERE,prefix='fields-') as tmp:
            folder=root or Path(tmp)
            if not root:
                for name,raw in all_pages.items():(folder/name).write_bytes(raw)
            assert all((folder/k).read_bytes()==raw for k,raw in all_pages.items())
            for width in (390,1366):
                with TemporaryDirectory(dir=HERE,prefix='offline-') as tmp_profile:
                    browser=Browser(str(Path(tmp_profile)/'blank'))
                    try:
                        browser.start()
                        browser.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
                        report,visible=navigate(browser,folder,destination,width,fixture)
                        audit['tests'].append(report)
                        if not fixture:
                            # Only the public report text shown on entry. Do not capture form inputs or a user profile.
                            (destination/f'Visible-{width}.json').write_bytes((json.dumps(visible,indent=2,ensure_ascii=False)+'\n').encode('utf8'))
                            local('precision/verify.py')['check_views'](visible)
                            report['notice_checks']='passed initial wording and offline evidence checks'
                        print(width,'PASS. Five direct routes and reloads, four Back and four Forward, local return.',flush=True)
                    finally:browser.close()
            assert all((folder/k).read_bytes()==raw for k,raw in all_pages.items())
        audit['status']='passed'
    except Exception as error:
        audit['status']='failed'
        audit['error_type']=type(error).__name__
        raise
    finally:(destination/'Receipt.json').write_bytes((json.dumps(audit,indent=2)+'\n').encode('utf8'))
    return audit


if __name__=='__main__':
    parser=ArgumentParser(description='Offline five-route QA. Explicit source required for a real report.')
    choice=parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--self-test',action='store_true',help='Use a temporary routing fixture, no market data.')
    choice.add_argument('--source',type=Path,help='An operator-supplied Pulse.html file or local five-page directory.')
    run(parser.parse_args().source)
