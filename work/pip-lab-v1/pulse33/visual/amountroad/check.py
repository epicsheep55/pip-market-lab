"""15 bars, six steps, two additional details and three new destinations."""
from argparse import ArgumentParser
from datetime import datetime,timezone
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory,mkdtemp
import json

HERE=Path(__file__).resolve().parent
PULSE=HERE.parents[1]
ORIGIN=PULSE/'operator/roadmap/final4b/Roadmap.html'
PIN='456f887d85e2b75a4c4c27d1307f3858f9be76dcc7ba53bcfb1b5c3656075e8e'
qa=run_path(str(HERE.parent/'roadmap/verify.py'))
digest,click,evaluate,screen,settle,ready,state=(qa[k]for k in ('digest','click','evaluate','screen','settle','ready','state'))
PUBLIC=qa['static']['PUBLIC'].parent/'Pip-Pulse'
FROZEN={'StockLab.html':'b2d3dbae4cf736fd31b2550da99c74057075fc6061337712e8b1ef8b5f24eb4c',
        'MarketClose.html':'749baee5535a0405dfce56854de44184dd8372fffb77e80a5233f50be68a89dc'}
COUNTS=[('Market checks',1,4),('Verified paper sales',0,100),('Alpaca readings',5,6),('Timed intervals',2,3),
        ('Monthly choices',32,32),('Account results',64,64),('$4,000 months',0,4),
        ('Paper connections',2,2),('Parallel tests',10,10),('Earlier Apple samples',20,20),
        ('New stock examples',7,12),('News comparisons',0,3),('Full tests at target',0,34),
        ('Months at target',13,126),('With higher costs',12,126)]
WIDTHS=sorted(set(qa['WIDTHS'])|{342,343,425,426,699,700,701,840,841,999,1000,1001})
DETAILS=('amount-steps','later-stock','stock-progress','income-evidence')
MEASURE="""const rect=r=>{const b=r.getBoundingClientRect();return [b.left,b.top,b.right,b.bottom]};
const tracks=all('[role=progressbar]').map(t=>{
 const p=t.parentElement;
 return [t.getAttribute('aria-label'),t.getAttribute('aria-valuetext'),+t.getAttribute('aria-valuemin'),
    +t.getAttribute('aria-valuenow'),+t.getAttribute('aria-valuemax'),p.querySelector('.pu-name,b').innerText,
    p.querySelector('.pu-num,.pu-val span').innerText,rect(t),rect(t.firstElementChild)];
});
const panels=all('.pu-details').map(e=>[e.id,e.open,rect(e)]);
const bad=all('.pip-update,.pip-update *,h1,header,header a,summary,#nav button,#panel h2').filter(e=>e.getClientRects().length&&
 e.clientWidth>0&&(e.clientWidth+1<e.scrollWidth||e.getBoundingClientRect().left< -1||e.getBoundingClientRect().right>innerWidth+1));
return {width:innerWidth,scroll:document.documentElement.scrollWidth,panels,bad:bad.map(x=>x.innerText.slice(0,40)),tracks}"""

def measure(b,w):
    m=evaluate(b,MEASURE)
    assert m['width']==m['scroll']==w and not m['bad'],(w,m['scroll'],m['bad'])
    assert len(m['tracks'])==15 and {p[0]for p in m['panels']if p[1]}==set(DETAILS)
    blocks=[]
    for key,op,(l,t,r,v) in m['panels']:
        assert l>=0 and r<=w+.1 and t<v and all(v<=other[0]or t>=other[1]for other in blocks),(key,w)
        blocks.append((t,v))
    for row,(label,n,d)in zip(m['tracks'],COUNTS,strict=True):
        assert row[:7]==[label,f'{n} of {d}',0,n,d,label,f'{n} / {d}'],row
        l,t,r,bottom=row[7];f,_,z,_=row[8]
        assert r>l>=0 and bottom>t and abs(f-l)<.1 and abs((z-f)-(r-l)*n/d)<.5,(w,label,row)
    return m

def test(b,out,w,file,peers,model):
    url=file.as_uri()
    b.start(); b.allowed={url,*peers}
    b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
    b.viewport(w);b.call('Page.navigate',url=url);ready(b,url)
    log={'width':w,'images':{},'navigation':[],'links':[]}
    screen(b,out,log,'top')
    assert state(b,0,model,False)['current']==[0]
    for idx in (1,2,3,4,5,0):
        click(b,f'#nav button:nth-child({idx+1})',keyboard=idx%2==0)
        settle(b)
        log['navigation'].append(state(b,idx,model)['heading'])
    for idx in (1,2,3,4,5,0):
        click(b,'#go',keyboard=w==390);settle(b)
        state(b,idx,model)
    assert not evaluate(b,"return all('.pu-details[open]').length")
    for key in DETAILS:
        selector='#'+key+' > summary'
        for via in (True,False,True):
            click(b,selector,keyboard=via);settle(b)
            assert evaluate(b,"return $('"+key+"').open")==via
    log['readout']=measure(b,w)
    log['amounts']=evaluate(b,"return $('amount-steps').innerText")
    log['later']=evaluate(b,"return $('later-stock').innerText")
    screen(b,out,log,'amount','#amount-steps')
    screen(b,out,log,'later','#later-stock')
    for width in WIDTHS:
        b.viewport(width)
        measure(b,width)
    b.viewport(w)
    for index,destination in enumerate(peers):
        link='a[href="../Pip-Pulse/'+destination.split('/')[-1]+'"]'
        selector='#verified-progress > .pu-links '+link
        if not evaluate(b,'return all('+json.dumps(selector)+').length'):selector='[aria-label="Newest stock reports"] '+link
        click(b,selector,keyboard=index%2==0)
        ready(b,destination)
        if destination.endswith('#intraday'):
            assert evaluate(b,"return $('intraday').getBoundingClientRect().top<innerHeight")
        elif destination.endswith('StockLab.html'):
            assert evaluate(b,"return $('choice').options.length===8")
        else:assert evaluate(b,"return $('day').checked")
        qa['common']['step'](b,-1,url)
        assert evaluate(b,"return all('#nav button').length===6")
        log['links'].append(destination.split('/')[-1])
    b.check()
    assert not b.events['Page.windowOpen']and not b.events['Network.loadingFailed']
    assert not any(e['type']in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
    log.update(external_requests=0,console_errors=0)
    return log

def run(source=ORIGIN,expected=PIN):
    assert __debug__
    assert not str(source).startswith(('//','\\'))and '://'not in str(source)
    src=Path(source).resolve(strict=True)
    if src.is_dir():src=src/'Roadmap.html'
    raw=src.read_bytes()
    assert digest(raw)==expected
    meta,model=qa['static']['report'](raw,expected)
    assert meta['same_program']
    root=HERE/'runs';root.mkdir(exist_ok=True)
    out=Path(mkdtemp(dir=root,prefix=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-')+expected[:8]+'-'))
    print(out.relative_to(HERE),flush=True)
    receipt=dict(candidate=meta,siblings=FROZEN,widths=WIDTHS,status='incomplete',tests=[])
    try:
        with TemporaryDirectory(dir=HERE,prefix='local-')as tmp:
            first=Path(tmp)/'Pip-Strategies/Roadmap.html';first.parent.mkdir()
            first.write_bytes(raw)
            peers=[]
            for name,pin in FROZEN.items():
                content=(PUBLIC/name).read_bytes()
                assert digest(content)==pin
                target=Path(tmp)/'Pip-Pulse'/name
                target.parent.mkdir(exist_ok=True);target.write_bytes(content)
                peers.append(target.as_uri())
                if name=='StockLab.html':peers.append(target.as_uri()+'#intraday')
            for w in (390,1366):
                b=qa['browser'](str(Path(tmp)/f'blank-{w}'))
                try:receipt['tests'].append(test(b,out,w,first,peers,model))
                finally:b.close()
                print(w,'pass',flush=True)
        assert src.read_bytes()==raw
        receipt['status']='passed'
    except Exception as error:
        receipt['error']=str(error)[:350]
        raise
    finally:(out/'Receipt.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    return out

if __name__=='__main__':
    args=ArgumentParser()
    args.add_argument('--source',default=ORIGIN)
    args.add_argument('--expected',default=PIN)
    ns=args.parse_args()
    run(ns.source,ns.expected)
