"""Offline only. Uses a hidden disposable profile with page scripts and all network access disabled."""
from argparse import ArgumentParser
from base64 import b64encode,b64decode
from datetime import datetime,timezone
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
from urllib.parse import urlsplit,unquote
from time import sleep
import json,re

HERE=Path(__file__).resolve().parent
PUBLIC=HERE.parents[4]/'outputs/Pip-Pulse'
LAB=HERE.parents[2]
Browser=run_path(str(HERE.parent/'browser.py'))['LocalBrowser']
data=run_path(str(HERE/'evidence.py'))
WIDTHS=(320,344,360,375,390,412,419,420,421,425,440,480,540,600,640,680,700,709,710,711,720,735,768,820,840,919,920,921,960,1024,1100,1280,1366,1440,1600)
LOCAL={'Pulse.html','Review.html','../Pip-Strategies/Roadmap.html'}
def digest(raw):return sha256(raw).hexdigest()
class Guard(HTMLParser):
    def __init__(self):
        super().__init__(); self.refs=[]; self.remote=0; self.styles=[]; self.css=False; self.csp=[]; self.ids=set(); self.radios=[]
    def handle_starttag(self,tag,attrs):
        assert tag in 'html head meta title style body main header footer nav aside section article h1 h2 h3 h4 h5 p span div b i em small strong u sup sub a table thead tbody tr th td tfoot caption colgroup col dl dt dd ol ul li fieldset input label legend details summary br wbr time figure figcaption hr abbr cite mark address'.split(),tag
        pairs=dict(attrs)
        assert len(pairs)==len(attrs)
        for k,v in pairs.items():
            assert not k.startswith('on') and k not in ('src','srcset','background','ping','action','formaction','srcdoc','xlink:href','poster','autofocus'),(tag,k)
            if k=='href':assert tag=='a'
            if k=='style':self.safe_css(v)
            if k=='id':
                assert v not in self.ids,v
                self.ids.add(v)
        if tag=='style':self.css=True
        if tag=='input':
            assert pairs.get('type')=='radio'
            self.radios.append(pairs['id'])
        if tag=='meta'and 'http-equiv'in pairs:
            h=pairs['http-equiv'].lower()
            if h=='content-security-policy':self.csp.append(pairs['content'])
            else:assert h=='x-dns-prefetch-control'and pairs['content']=='off'
        if tag=='a':
            ref=pairs['href']
            url=urlsplit(ref)
            if url.scheme or url.netloc:
                assert url.scheme=='https'and url.hostname and not url.username and not url.password
                self.remote+=1
            else:
                path=unquote(url.path)
                assert not any(c in path for c in ('\\',':','\n','\r','\0'))and not path.startswith('/')and not url.query
                if path:
                    f=(PUBLIC/path).resolve()
                    assert f.is_relative_to(PUBLIC.parent)or f.is_relative_to(LAB)
                    assert f.is_file()and f.suffix.lower()in ('.html','.json','.md','.txt','.csv'),ref
                else:assert url.fragment
                self.refs.append(ref)
    def handle_data(self,text):
        if self.css:self.styles.append(text)
    def handle_endtag(self,tag):
        if tag=='style':self.css=False
    def safe_css(self,s):
        assert not re.search(r'url\s*\(|@import|image-set|\\|/\*|@font-face',s,re.I),'external or obscured CSS'
    def verify(self,raw):
        self.feed(raw.decode('utf8').replace('\r\n','\n'));self.close()
        assert len(self.csp)==1 and self.styles
        policy={v.strip()for v in self.csp[0].split(';')}
        assert "default-src 'none'"in policy and all(not v.startswith('script-src')or v=="script-src 'none'"for v in policy)
        for css in self.styles:
            self.safe_css(css)
            if 'sha256-'in self.csp[0]:assert 'sha256-'+b64encode(sha256(css.encode()).digest()).decode()in self.csp[0]
        assert self.radios==['day','since']
        assert LOCAL<={urlsplit(x).path for x in self.refs}
        assert self.remote>0
        for ref in self.refs:
            if ref.startswith('#'):assert unquote(ref[1:])in self.ids
        return dict(local=self.refs,external_not_followed=self.remote)

def check(b,mode,width,expect):
    info=b.evaluate("""(()=>{
      const all=s=>[...document.querySelectorAll(s)];
      const visible=n=>n.getClientRects().length>0&&n.checkVisibility({opacityProperty:true,visibilityProperty:true});
      const panels=all('.day-panel,.since-panel').filter(visible);
      const rows=all('tbody tr').filter(visible);
      const control=document.querySelector('input:checked');
      const narrow=all('h1,h2,h3,th,td,caption,label,summary,table,section,fieldset,header,footer,main,article,a').filter(visible)
         .filter(n=>n.clientWidth>0&&(n.scrollWidth>n.clientWidth+1||n.getBoundingClientRect().right>innerWidth+1||n.getBoundingClientRect().left< -1));
      const radio=control?.labels[0];
      return {selected:control?.id,panels:panels.map(n=>n.className),visible:panels.length===1&&rows.every(r=>panels[0].contains(r)),
        width:innerWidth,scroll:document.documentElement.scrollWidth,overflow:narrow.map(x=>x.innerText.slice(0,42)),
        title:document.title,heading:document.querySelector('h1')?.innerText,label:radio?.innerText,
        active:document.activeElement===control,outline:radio?getComputedStyle(radio).outlineStyle:null,
        rows:rows.map(r=>({sym:r.dataset.symbol,text:r.innerText,cells:[...r.cells].map(t=>t.innerText.trim()),
          ticker:(r.querySelector('td b')||r.cells[0]).innerText.trim(),direction:r.querySelector('.change').className}))};
    })()""")
    assert info['heading']and info['title']and info['label'],info
    assert info['selected']==mode and info['visible'] and mode+'-panel'in info['panels'][0].split(),(mode,info['panels'])
    assert width==info['width']==info['scroll']and not info['overflow'],(width,mode,info['scroll'],info['overflow'])
    data['validate'](info['rows'],expect[mode])
    return info

def snap(b,out,test,name,selector=None):
    if selector:
        b.evaluate("document.querySelector("+json.dumps(selector)+").scrollIntoView({block:'start',behavior:'instant'})")
    else:b.evaluate('scrollTo({top:0,behavior:"instant"})')
    b.call('Page.getLayoutMetrics')
    y,h=b.evaluate('[scrollY,document.documentElement.scrollHeight]')
    w=test['width']
    height=min(h-y,1700 if w<600 else 1140)
    raw=b64decode(b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,clip=dict(x=0,y=y,width=w,height=height,scale=1))['data'])
    target=out/f'{name}-{w}.png'
    target.write_bytes(raw)
    test['images'][target.name]=digest(raw)

def exercise(b,out,file,w,expect,rehearsal=False):
    url=file.as_uri()
    b.start()
    b.allowed={url}
    b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
    b.call('Emulation.setScriptExecutionDisabled',value=True)
    b.viewport(w)
    b.call('Page.navigate',url=url)
    for _ in range(100):
        if b.evaluate("document.readyState==='complete'&&location.href==="+json.dumps(url)):break
        sleep(.025)
    else:raise AssertionError('Local page never became ready')
    assert b.evaluate('navigator.onLine===false && !document.scripts.length')
    test={'width':w,'images':{},'states':{}}
    check(b,'day',w,expect)
    if not rehearsal:
        test['hero']=b.evaluate("""(()=>{
          const $=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)];
          return {box:$('.hero .box').innerText,code:$('.ticker .code').innerText,
            moves:all('.ticker strong').map(e=>[e.innerText.replace('−','-'),e.className]),
            funds:all('.funds article').map(e=>[e.querySelector('strong').innerText,e.querySelector('b').innerText,e.querySelector('b').className])}
        })()""")
        data['headline'](test['hero'],expect)
    snap(b,out,test,'top')
    b.evaluate("document.getElementById('day').focus()")
    for mode,button,code in (('since','ArrowRight',39),('day','ArrowLeft',37)):
        b.key(button,code)
        state=check(b,mode,w,expect)
        assert state['active'] and state['outline']=='solid','radio lost visible keyboard focus'
        test['states'][mode]=state
        snap(b,out,test,mode,"."+mode+"-panel")
        for width in WIDTHS:
            b.viewport(width)
            check(b,mode,width,expect)
        b.viewport(w)
    for mode in ('since','day'):
        box=b.evaluate("""(()=>{const label=document.getElementById('"""+mode+"""').labels[0];
            label.scrollIntoView({block:'center',behavior:'instant'});
            const box=label.getBoundingClientRect(),x=box.left+box.width/2,y=box.top+box.height/2;
            return [x,y,label.contains(document.elementFromPoint(x,y))]})()""")
        assert box[2],('covered control',mode)
        for op in ('mousePressed','mouseReleased'):b.call('Input.dispatchMouseEvent',type=op,x=box[0],y=box[1],button='left',clickCount=1)
        check(b,mode,w,expect)
    summary=b.evaluate("['#summary','.summary','.takeaways','.news','main section:last-of-type','footer'].find(x=>document.querySelector(x))")
    snap(b,out,test,'summary',summary)
    b.check()
    assert not b.events['Page.windowOpen']and not b.events['Network.loadingFailed']
    assert not any(e['type']in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
    assert b.evaluate('location.href')==url
    test.update(network_requests=0,console_errors=0)
    return test

def run(source,expected,rehearsal=False):
    assert __debug__
    if rehearsal:
        assert source is expected is None
        source=HERE/'Sorted.txt'
        expected=digest(source.read_bytes())
    assert source and expected and re.fullmatch('[a-fA-F0-9]{16,64}',expected)
    if str(source).startswith(('//','\\'))or '://'in str(source):raise ValueError('local file only')
    file=Path(source).resolve(strict=True)
    if file.is_dir():file=file/'MarketClose.html'
    if not rehearsal:assert file.name=='MarketClose.html'
    raw=file.read_bytes()
    sha=digest(raw)
    assert sha.startswith(expected.lower())
    root=HERE/'runs'; root.mkdir(exist_ok=True)
    mode='rehearsal'if rehearsal else'candidate'
    out=Path(mkdtemp(dir=root,prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+mode+'-'+sha[:8]+'-'))
    print('Evidence',out.relative_to(HERE).as_posix(),flush=True)
    result=dict(mode=mode,sha256=sha,status='incomplete',widths=WIDTHS,tests=[],page_scripts=False)
    try:
        result['links']=Guard().verify(raw)
        expect=data['compute']()
        result['reference']=expect
        result['sources']=data['PINS']
        with TemporaryDirectory(dir=HERE,prefix='market-')as temp:
            path=Path(temp)/'MarketClose.html';path.write_bytes(raw)
            for w in (390,1366):
                b=Browser(str(path.parent/f'blank{w}'))
                try:result['tests'].append(exercise(b,out,path,w,expect,rehearsal))
                finally:b.close()
                print(w,'pass',flush=True)
        assert file.read_bytes()==raw
        result['status']='passed'
    except Exception as exc:
        result['error']=str(exc)[:480]
        raise
    finally:(out/'Receipt.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

if __name__=='__main__':
    cli=ArgumentParser()
    mode=cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--source')
    mode.add_argument('--self-test',action='store_true')
    cli.add_argument('--expected')
    options=cli.parse_args()
    run(options.source,options.expected,options.self_test)
