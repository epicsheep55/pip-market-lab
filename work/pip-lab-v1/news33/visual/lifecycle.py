"""Supplementary tests for queued frames, uncommitted controls and cached pages."""
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from hashlib import sha256
import json

HERE=Path(__file__).resolve().parent
local=run_path(str(HERE/'replay.py'))
isolated,settle,PATH,activate,change,read,patch=[local[k] for k in
                ('isolated','settle','PATH','activate','change','read','patch')]


def event(action,persisted=False):
    return "window.dispatchEvent(new PageTransitionEvent("+json.dumps(action)+",{persisted:"+json.dumps(persisted)+"}));"


def finish(b,command):
    b.evaluate("(()=>{"+command+"})()")
    b.evaluate("new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))")


def restore(b,values):
    # Set a fixed public test choice without triggering the control's normal input listener.
    setup='for(const [field,value] of Object.entries('+json.dumps(values)+'))document.getElementById(field).value=value;'
    finish(b,event('pageshow')+setup)


def test(folder,version,width):
    results={'version':version,'width':width}
    suspended=event('pageshow')+event('pagehide',True)+event('pageshow',True)
    with isolated(width,folder) as b:
        def load(name):
            b.call('Page.navigate',url=PATH[name].as_uri())
            settle(b,name,width)
        load('Stocks')
        activate(b,'[data-region="IL"]')
        restore(b,dict(country='TW',size='50',page='99'))
        assert read(b,'#range')=='501–537 of 537 listings' and b.evaluate("document.querySelector('#page').value")=='11'
        restore(b,dict(search='bank',page='109'))
        assert read(b,'#range')=='1–7 of 7 listings'
        activate(b,'#clear')
        restore(b,dict(kind='common',sector='Manufacturing',page='2'))
        assert read(b,'#range')=='51–100 of 1,190 listings'
        assert read(b,'#other')=='859' and read(b,'#unpriced')=='331'
        finish(b,event('pageshow',True))
        assert read(b,'#range')=='51–100 of 1,190 listings'
        results['clamped_stock_page']=11
        load('Holdings')
        activate(b,'[data-scope="both"]')
        restore(b,dict(country='IL'))
        assert read(b,'#count')=='14 matching securities'
        restore(b,dict(country='US'))
        assert read(b,'#count')=='538 matching securities'
        activate(b,'#next')
        assert read(b,'#page')=='Page 2 of 30'
        finish(b,event('pageshow',True))
        assert read(b,'#page')=='Page 2 of 30'
        finish(b,suspended)
        results['cached_holdings_page']=read(b,'#page')
        assert results['cached_holdings_page']==('Page 1 of 30' if version==1 else 'Page 2 of 30')
        load('Participation')
        restore(b,dict(stop='5',delay='2'))
        assert read(b,'#cash')=='$11.76' and read(b,'#net')=='$38.74'
        restore(b,dict(stop='1'))
        assert read(b,'#cash')=='$0.00' and read(b,'#net')=='$50.50'
        restore(b,dict(stop='none',sales=''))
        assert b.evaluate("!document.querySelector('#error').hidden&&document.querySelector('#test').disabled")
        assert read(b,'#cash')=='—'
        restore(b,dict(sales='300'))
        assert read(b,'#cash')=='$58.80'
        home="document.getElementById('plot').dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}));"
        finish(b,event('pageshow')+home)
        results['interrupted_month']=read(b,'#period')
        assert results['interrupted_month']==('Month 12' if version==1 else 'Month 1')
        finish(b,home+suspended)
        results['cached_month']=read(b,'#period')
        assert results['cached_month']==('Month 12' if version==1 else 'Month 1')
        if version==2:
            finish(b,"document.querySelector('a[href=\"#compare\"]').click();")
            assert b.evaluate("location.hash==='#compare'")
            assert read(b,'#period')=='Month 1'
            finish(b,"history.back();")
            settle(b,'Participation',width)
            assert read(b,'#period')=='Month 1'
        results.update(invalid_input='withheld',partial_stop='11.76',matched_july_IL=14,matched_july_US=538)
    return results


def run():
    local['api']['pinned']()
    recorded=[]
    for version in (1,2):
        with TemporaryDirectory(dir=HERE,prefix='lifecycle-') as f:
            file=HERE/'v1/history.js' if version==1 else HERE/'history.js'
            js=file.read_text(encoding='utf8').strip()
            for path in local['SOURCE'].values():
                source=path.read_bytes().decode('utf8')
                page=patch['apply'](source)
                if version==1:
                    page=page.replace(patch['policy_hash'](patch['script']()),patch['policy_hash'](js)).replace(patch['script'](),js)
                (Path(f)/path.name).write_bytes(page.encode('utf8'))
            for width in (390,1366):
                checked=test(Path(f),version,width)
                checked['js_sha256']=sha256(js.encode('utf8')).hexdigest()
                recorded.append(checked)
    local['api']['pinned']()
    (HERE/'Lifecycle.json').write_bytes((json.dumps(recorded,indent=2)+'\n').encode('utf8'))
    print('Preserved v1 failures. Verified four lifecycle sequences at phone and desktop widths.')


if __name__=='__main__':
    assert __debug__
    run()
