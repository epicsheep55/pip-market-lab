"""Offline, script-free Review.html inspection. The comparison generator is not imported."""
from argparse import ArgumentParser
from base64 import b64decode,b64encode
from datetime import datetime,timezone
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
import json,re

HERE=Path(__file__).resolve().parent
PUBLIC=HERE.parents[4]/'outputs/Pip-Pulse'
PAPER=HERE.parents[1]/'operator/paper'
HISTORICAL='3c88cd96d4bdb143e9a4b0af7cf391c29886820130c6bd31a513c9f370ec6e1e'
PREVIEW='fa5cfac9412695435de7815e5052cdf8808f28d8be3fb0957118fd34cdc777f5'
PULSE='a450d5b7d898175a34f4d27df3c6bc01c3a0843e3f47208423e4896a6fe8f8a9'
HARNESS=run_path(str(HERE.parent/'roundtrip/verify.py'))
Browser=run_path(str(HERE.parent/'browser.py'))['LocalBrowser']
ready,link,settle,step=(HARNESS[k]for k in ('ready','local_link','settle','step'))
WIDTHS=(320,344,345,360,375,390,415,416,480,540,640,768,820,920,1024,1366,1600)
LABELS={'basis0':'Spread only','basis5':'0.05%','basis20':'0.20%'}
HEADS={'basis0':'Quoted prices only','basis5':'0.05% each way','basis20':'0.20% each way'}

def digest(x):return sha256(x).hexdigest()

class Guard(HTMLParser):
    def __init__(self):
        super().__init__()
        self.style=[];self.collect=False;self.refs=[];self.policies=[]
    def handle_starttag(self,tag,attrs):
        assert tag in set('html head meta title body header main footer section article h1 h2 h3 h4 span i b strong em p a small table thead tbody tr th td ul ol li details summary figure figcaption input label legend fieldset div style br time dl dd dt'.split()),tag
        d=dict(attrs)
        assert len(d)==len(attrs)
        assert set(d)<=set('class href lang name id scope aria-label aria-hidden aria-describedby role http-equiv charset content type checked for datetime colspan rowspan open'.split()),set(d)
        if tag=='style':
            assert self.policies
            self.collect=True
        if tag=='input':assert d['type']=='radio' and d['name']=='cost'
        if tag=='meta' and 'http-equiv'in d:
            assert d['http-equiv'].lower()=='content-security-policy'
            self.policies.append(d['content'])
        if tag=='a':
            ref=d['href']
            assert re.fullmatch(r'Pulse\.html(?:#[a-z]+)?|\.\./\.\./work/pip-lab-v1/pulse33/[A-Za-z0-9_./-]+\.md',ref)
            target=(PUBLIC/ref.split('#')[0]).resolve()
            assert target.is_relative_to(HERE.parents[1]) or target==PUBLIC/'Pulse.html'
            assert target.is_file(),ref
            self.refs.append(ref)
        else:assert 'href'not in d
    def handle_data(self,data):
        if self.collect:self.style.append(data)
    def handle_endtag(self,tag):
        if tag=='style':self.collect=False
    def check(self,raw):
        self.feed(raw.decode('utf8').replace('\r\n','\n'));self.close()
        assert len(self.style)==len(self.policies)==1
        css=self.style[0]
        assert not re.search(r'url\s*\(|@import|image-set|\\|/\*',css,re.I)
        signature=b64encode(sha256(css.encode()).digest()).decode()
        assert self.policies==[f"default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{signature}'"]
        assert {'Pulse.html','Pulse.html#prices'}<=set(self.refs)
        return self.refs

def old_results():
    raw=(PAPER/'continuity/Result.json').read_bytes()
    assert digest(raw)==HISTORICAL
    j=json.loads(raw)
    assert j['research_only']and j['orders']==0
    for file,pin in j['fingerprints'].items():assert digest((PAPER/file).read_bytes())==pin
    return j

def snap(b,path,log,width,name,selector=None):
    if selector:
        b.evaluate("document.querySelector("+json.dumps(selector)+").scrollIntoView({block:'start',behavior:'instant'})")
    else:b.evaluate("scrollTo(0,0)")
    settle(b)
    top=b.evaluate("scrollY")
    h=b.evaluate('document.documentElement.scrollHeight')
    if selector:h=min(h-top,1350 if width<=415 else 930)
    assert 0<h<12000
    raw=b64decode(b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,
              clip=dict(x=0,y=top,width=width,height=h,scale=1))['data'])
    key=f'{name}-{width}.png'
    (path/key).write_bytes(raw)
    log['screens'][key]=digest(raw)

def chosen(b,expected,preview,key=False):
    state=b.evaluate("""(()=>{
        const radio=document.querySelector('input:checked'), d=[...document.querySelectorAll('.cost-view')].filter(x=>x.getClientRects().length);
        if(d.length!==1)return {visible:d.length};
        const p=d[0],t=p.querySelector('.outcomes'),label=radio.labels[0];
        return {id:radio.id,caption:label.innerText,head:p.querySelector('.head').innerText,
           focused:document.activeElement===radio,outline:getComputedStyle(label).outlineStyle,
           legend:document.querySelector('.costs legend').innerText,access:t.getAttribute('aria-label'),
           headers:[...t.tHead.rows[0].cells].map(x=>x.innerText),
           rows:[...t.tBodies[0].rows].map(r=>[...r.cells].map(c=>c.innerText)),
           summary:p.querySelector('.callout').innerText,news:[...p.querySelectorAll('.cell')].map(c=>c.innerText)};
    })()""")
    assert state['id']==expected and state['caption']==LABELS[expected] and state['head']==HEADS[expected],state
    assert state['head'] in state['access'] and 'cost' in state['legend'].lower()
    assert state['headers']==['Ticker','Early','After','Late']
    assert [r[0] for r in state['rows']]==['AAPL','AMZN','GOOGL','NVDA']
    assert all(len(r)==4 and all(cell.strip()for cell in r)for r in state['rows'])
    assert len(state['news'])==3
    if key:assert state['focused']and state['outline']=='solid',state
    if preview:
        assert all(r[1:]==['No data']*3 for r in state['rows'])
        assert 'unknown' in state['summary'] and 'No priced examples' in state['summary']
        assert all('No opening observation' in v for v in state['news'])
    return state

def grid(b,previous):
    state=b.evaluate("""(()=>{
        const t=document.querySelector('.coverage');
        return {title:document.title,heading:document.querySelector('h1').innerText,
            metrics:[...document.querySelectorAll('.metric b')].map(x=>x.innerText),
            times:[...t.tHead.rows[0].cells].map(x=>x.innerText),
            rows:[...t.tBodies[0].rows].map(r=>[r.cells[0].innerText,...[...r.cells].slice(1).map(c=>[c.innerText,c.getAttribute('aria-label')])]),
            scope:[...t.querySelectorAll('th')].every(x=>x.scope===(x.closest('thead')?'col':'row'))};
    })()""")
    times=[v[11:16]for v in previous['observations_utc']]
    tickers=previous['tickers']
    assert state['title']=='Pip · US trading review · December 30' and state['heading']=='Why Pip kept $8 in cash'
    assert state['metrics'][:3]==['25 / 90','5','0 / 10'] and state['scope']
    assert state['times']==['UTC',*times]
    assert sorted(r[0] for r in state['rows'])==tickers['ever_passed']
    for name,*items in state['rows']:
        for (symbol,alt),minute,passes in zip(items,times,tickers['observations'],strict=True):
            assert symbol==('✓'if name in passes else '–'),(name,minute,symbol)
            assert alt==f"{name} at {minute} UTC. "+('Passed' if name in passes else 'Held'),(name,minute,alt)
    return state

def layout(b,widths,log,name):
    for width in widths:
        b.viewport(width)
        d=b.evaluate("""(()=>{
          const clipped=[...document.querySelectorAll('th,td,h1,h2,h3,label,summary,.metric article,header a,footer a')].filter(n=>n.getClientRects().length && n.scrollWidth>n.clientWidth+1 && n.clientWidth>0);
          const overlap=[...document.querySelectorAll('table')].filter(t=>t.getClientRects().length&&t.getBoundingClientRect().right>innerWidth+1);
          return {width:document.documentElement.scrollWidth,overflow:clipped.map(t=>t.innerText.slice(0,48)),tables:overlap.length};
        })()""")
        if d['overflow']or d['tables']or d['width']!=width:log['issues'].append([name,width,d])
    b.viewport(log['width'])
    settle(b)

def scenario(b,folder,out,w,previous,preview,refs):
    review=(folder/'Review.html').as_uri()
    pulse=(folder/'Pulse.html').as_uri()
    targets=[pulse+ref[len('Pulse.html'):]for ref in refs if ref.startswith('Pulse.html')]
    b.allowed={review,*targets}
    b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
    b.viewport(w)
    b.call('Page.navigate',url=review)
    ready(b,review)
    result={'width':w,'issues':[],'screens':{},'radios':{},'navigation':[]}
    result['opening']=grid(b,previous)
    if preview:
        assert b.evaluate("document.body.innerText.toLowerCase().includes('preliminary')&&document.body.innerText.toLowerCase().includes('0 / 6 readings')")
    snap(b,out,result,w,'summary')
    layout(b,WIDTHS,result,'default')
    assert chosen(b,'basis5',preview)
    details=b.evaluate('document.querySelectorAll("summary").length')
    for i in range(details):
        sel=f"document.querySelectorAll('summary')[{i}]"
        b.evaluate(sel+'.focus()');b.key('Enter',13)
        assert b.evaluate(sel+'.parentElement.open')
    if w==390:snap(b,out,result,w,'open')
    b.evaluate("document.querySelector('#basis5').focus()")
    for name,n,expected in [('ArrowLeft',37,'basis0'),('ArrowLeft',37,'basis20'),('ArrowRight',39,'basis0'),('ArrowRight',39,'basis5')]:
        b.key(name,n)
        settle(b)
        result['radios'][expected]=chosen(b,expected,preview,True)
    for expected in ('basis0','basis20','basis5'):
        label="document.querySelector('label[for="+expected+"]')"
        b.evaluate(label+".scrollIntoView({block:'center',behavior:'instant'})")
        settle(b)
        x,y,hit=b.evaluate("(()=>{const a="+label+",r=a.getBoundingClientRect(),x=r.left+r.width/2,y=r.top+r.height/2;return [x,y,document.elementFromPoint(x,y)===a]})()")
        assert hit
        for kind in ('mousePressed','mouseReleased'):b.call('Input.dispatchMouseEvent',type=kind,x=x,y=y,button='left',clickCount=1)
        settle(b)
        chosen(b,expected,preview)
        layout(b,WIDTHS,result,expected)
        snap(b,out,result,w,expected,'.costs')
    result['disclosures']=details
    for i,target in enumerate(targets):
        link(b,target,(i+w)%3!=0)
        section=target.split('#')[-1]if '#'in target else 'overview'
        assert b.evaluate("document.querySelector('nav a[aria-current=page]').hash")==('#'+section)
        step(b,-1,review)
        key=b.evaluate("document.querySelector('input:checked').id")
        chosen(b,key,preview)
        result['navigation'].append(section)
    b.check()
    assert not b.events['Page.windowOpen']and not b.events['Network.loadingFailed']
    assert not any(e['type']in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
    result.update(network_requests=0,console_errors=0)
    return result

def run(source,expected):
    assert __debug__
    if str(source).startswith(('//','\\\\'))or '://'in str(source):raise ValueError('Local only')
    file=Path(source).resolve(strict=True)
    if file.is_dir():file=file/'Review.html'
    assert file.name in ('Preview.html','Review.html')
    raw=file.read_bytes()
    sha=digest(raw)
    if expected:assert re.fullmatch('[0-9a-fA-F]{8,64}',expected)and sha.startswith(expected.lower())
    preview=sha==PREVIEW
    if file.name=='Preview.html':assert preview
    pulse=(PUBLIC/'Pulse.html').read_bytes()
    assert digest(pulse)==PULSE
    refs=Guard().check(raw)
    history=old_results()
    root=HERE/'runs';root.mkdir(exist_ok=True)
    out=Path(mkdtemp(dir=root,prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+sha[:8]+'-'))
    print('Evidence',out.relative_to(HERE).as_posix(),flush=True)
    result={'sha256':sha,'preview':preview,'historical_grid':HISTORICAL,'links':refs,'widths':WIDTHS,'tests':[],'status':'incomplete'}
    try:
        with TemporaryDirectory(dir=HERE,prefix='review-')as folder:
            path=Path(folder)
            (path/'Review.html').write_bytes(raw);(path/'Pulse.html').write_bytes(pulse)
            for width in (390,1366):
                with TemporaryDirectory(dir=HERE,prefix='empty-')as private:
                    b=Browser(str(Path(private)/'temporary'))
                    try:
                        b.start()
                        test=scenario(b,path,out,width,history,preview,refs)
                        result['tests'].append(test)
                        print(width,'issues',test['issues'][:4],flush=True)
                    finally:b.close()
        result['status']='layout warnings' if any(v['issues']for v in result['tests'])else'passed'
        return result
    finally:(out/'Receipt.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')

if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('--source',default=HERE/'Preview.html')
    parser.add_argument('--expected',help='Optional SHA-256 prefix')
    args=parser.parse_args()
    raise SystemExit(int(run(args.source,args.expected)['status']!='passed'))
