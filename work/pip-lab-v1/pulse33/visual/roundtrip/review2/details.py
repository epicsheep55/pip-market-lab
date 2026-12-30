"""Retained page only. Expanded quote, attribution and news inspection in disposable offline profiles."""
from base64 import b64decode
from pathlib import Path
from runpy import run_path
from hashlib import sha256
import json

HERE=Path(__file__).resolve().parent
api=run_path(str(HERE.parent/'history_controls.py'))
PAGE=HERE/'Pulse.html'
DIGEST='6982ecd62e4821b1db129004b6381bede07b5f3dbc5e85e4c9b90eb5130f0d44'

def details(b,url,home,data,out,width):
    log={'width':width,'captures':{},'failures':[],'details':{},'tables':[]}
    def grab(selector,name):
        b.evaluate("document.querySelector("+json.dumps(selector)+").scrollIntoView({block:'start',behavior:'instant'})")
        api['settle'](b)
        y=b.evaluate('window.scrollY')
        raw=b64decode(b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,
          clip=dict(x=0,y=y,width=width,height=1380 if width==390 else 1080,scale=1))['data'])
        file=f'{name}-{width}.png'
        (out/file).write_bytes(raw)
        log['captures'][file]=sha256(raw).hexdigest()
    def expand(selector,name,terms):
        el='document.querySelector('+json.dumps(selector)+')'
        assert not b.evaluate(el+'.open')
        b.evaluate(el+".querySelector('summary').focus()")
        b.key('Enter',13)
        api['settle'](b)
        assert b.evaluate(el+'.open')
        text=b.evaluate(el+'.innerText')
        assert all(term in text for term in terms),name
        assert b.evaluate('document.documentElement.scrollWidth===innerWidth')
        log['details'][name]=text
        grab(selector,name)
    def tables(route):
        count=b.evaluate("document.querySelectorAll('#"+route+" .tablebox').length")
        for i in range(count):
            x=f"document.querySelectorAll('#"+route+" .tablebox')[{i}]"
            stats=b.evaluate("(()=>{const t="+x+""";
              t.scrollIntoView({block:'start'});t.focus({preventScroll:true});
              return {title:t.querySelector('tr').innerText,tabbable:document.activeElement===t,
                   width:t.clientWidth,content:t.scrollWidth}})()""")
            if stats['content']>stats['width']:
                b.key('ArrowRight',39)
                scrolled=b.evaluate("new Promise(resolve=>{const t="+x+""";let frames=0;
                    const next=()=>{if(t.scrollLeft>0||++frames===24)resolve(t.scrollLeft>0);
                   else requestAnimationFrame(next)};requestAnimationFrame(next)})""")
                stats['keyboard_scroll']=scrolled
                if not scrolled:log['failures'].append(f'{route} table {i} did not scroll by keyboard')
                assert b.evaluate("(()=>{const t="+x+";t.scrollLeft=t.scrollWidth;return t.scrollLeft+t.clientWidth>=t.scrollWidth-1})()")
                b.evaluate(x+'.scrollLeft=0')
            log['tables'].append(stats)
    b.call('Page.navigate',url=url+'#prices')
    api['ready'](b,url+'#prices')
    expand('#prices details','quotes',['Pass requires','5 seconds or less','0.25%','Gap in bp','AAPL','MSFT','VNQ'])
    quotes=b.evaluate("Array.from(document.querySelectorAll('#prices details tbody tr'),r=>Array.from(r.cells,c=>c.innerText))")
    assert len(quotes)==21 and len({r[0]for r in quotes})==21
    assert [r[0]for r in quotes if r[1]=='Pass']==['AAPL','NVDA','AMZN','GOOGL','MSFT']
    assert sum(r[1]=='Listing review' for r in quotes)==3
    assert sum(int(r[-1])for r in quotes)==8
    assert sum(int(r[-1])>0 for r in quotes if r[1]=='Pass')==4
    grab('#prices article:has(.leaderboards)','movers')
    movers=b.evaluate("Array.from(document.querySelectorAll('.leaderboards tbody tr'),r=>Array.from(r.cells,c=>c.innerText))")
    assert len(movers)==10 and all(float(r[-1].rstrip('%'))>.25 for r in movers)
    log['movers']=movers
    expand('#twse details.license','credit',['Securities and Futures Bureau','Financial Supervisory Commission',
        '2026','Taiwan Stock Exchange','11549','version 2026-12-30','Open Government Data License v1.0',
        'https://data.gov.tw/en/license'])
    tables('prices')
    api['navigate'](b,url+'#news',True)
    expand('#news details','sources',['Alphabet','wire services','Microsoft','Nvidia'])
    tables('news')
    api['navigate'](b,url+'#prices',True)
    assert b.evaluate("Array.from(document.querySelectorAll('#prices details')).every(d=>d.open)")
    for selector in ('#prices details','#twse details'):
        b.evaluate("document.querySelector('"+selector+" summary').focus()")
        b.key('Enter',13)
        assert not b.evaluate("document.querySelector('"+selector+"').open")
    return log

if __name__=='__main__':
    assert sha256(PAGE.read_bytes()).hexdigest()==DIGEST
    raise SystemExit(int(api['run'](PAGE,details,'disclosures')['status']!='passed'))
