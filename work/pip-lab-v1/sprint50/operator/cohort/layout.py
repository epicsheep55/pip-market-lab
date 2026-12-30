"""Offline browser test of the calendar in an isolated directory with no internet."""
from pathlib import Path
from tempfile import TemporaryDirectory,mkdtemp
from itertools import product
from decimal import Decimal
from hashlib import sha256
import runpy,json,sys,csv

HERE=Path(__file__).resolve().parent
frame=runpy.run_path(str(HERE/'../../../pulse33/visual/dec31bars/check.py'))
v=frame['qa']
sizes=sorted(set(frame['WIDTHS']+[365,366,559,561,949,950,951,1080,1210]))
def measure(b):
    return v['evaluate'](b,"""return {doc:document.documentElement.scrollWidth>innerWidth,
      overflow:all('#calendar,main,section,fieldset,dl,dd,label,#calendar button,.stats strong,.balance,nav,a,small').filter(x=>x.scrollWidth>x.clientWidth+1).map(x=>[x.tagName,x.id,x.className,x.innerText.slice(0,25),x.scrollWidth,x.clientWidth]),
      chosen:all('#calendar button[aria-pressed="true"]').length,focusable:all('#calendar button[tabindex="0"]').length}""")
def test(width,tmp,source,out):
    url=source.as_uri()
    log=dict(width=width,images={},profiles=0,dates=0)
    b=v['browser'](str(tmp/('empty-'+str(width))))
    try:
        b.start()
        b.allowed={url}
        b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
        b.viewport(width)
        b.call('Page.navigate',url=url)
        v['ready'](b,url)
        assert b.evaluate("document.querySelector('#calendar [aria-pressed=true]').dataset.index")=='71'
        assert b.evaluate("document.getElementById('next').disabled")
        v['screen'](b,out,log,'main')
        v['click'](b,'#prev')
        assert b.evaluate("document.querySelector('#calendar [aria-pressed=true]').dataset.index")=='70'
        v['click'](b,'#next')
        assert b.evaluate("document.querySelector('#calendar [aria-pressed=true]').dataset.index")=='71'
        v['click'](b,'#recent',keyboard=True)
        assert b.evaluate("document.activeElement.dataset.index")=='71'
        b.key('ArrowUp',38)
        assert b.evaluate("document.activeElement.dataset.index")=='59'
        b.key('Home',36)
        b.key('ArrowRight',39)
        assert b.evaluate("document.activeElement.dataset.index")=='1'
        b.key('ArrowLeft',37)
        assert b.evaluate("document.activeElement.dataset.index")=='0'
        with (HERE/'Starts.csv').open('r',encoding='ascii',newline='') as f:rows=list(csv.DictReader(f))
        for mode,how,fee in product(['hold','fixed'],['twelve','sixteen'],['base','stress']):
            for control in (mode,how,fee):
                if not b.evaluate("document.getElementById('"+control+"').checked"):
                    v['click'](b,'label[for="'+control+'"]')
            h=12 if how=='twelve' else 16
            expected=[x for x in rows if x['method'].lower()==mode and int(x['horizon'])==h and x['cost'].lower()==fee]
            assert '1 starts ' not in b.evaluate("document.body.innerText").replace('11 starts ','11 start ')
            got=v['evaluate'](b,"""return all('#calendar button').map(x=>{x.click();return [$('ending').innerText,$('span').innerText,x.getAttribute('aria-pressed'),x.className,x.title]})""")
            assert len(got)==len(expected)
            for x,y in zip(expected,got,strict=True):
                val=Decimal(x['ending'])
                assert abs(Decimal(y[0].replace(',','').replace('$',''))-val)<=Decimal('.005001')
                assert y[2]=='true' and y[3]==('hit' if x['meets']=='1' else 'up' if val>40000 else 'loss')
                assert y[0] in y[4]
            log['dates']+=len(got)
            log['profiles']+=1
            for px in sizes:
                b.viewport(px)
                test=measure(b)
                assert not test['doc'] and not test['overflow'] and test['chosen']==test['focusable']==1,(mode,h,fee,px,test)
            b.viewport(width)
        v['screen'](b,out,log,'final','.workspace')
        b.check()
        assert not b.events['Page.windowOpen'] and not b.events['Network.loadingFailed']
        assert not any(e['type'] in ('assert','error')for e in b.events['Runtime.consoleAPICalled'])
        return log
    finally:b.close()
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
    folder=HERE/sys.argv[1]
    blob=(folder/'Starts.html').read_bytes()
    key=sha256(blob).hexdigest()
    assert key==sys.argv[2]
    out=Path(mkdtemp(dir=folder,prefix='layout-'))
    print(out.name,flush=True)
    report=dict(sha256=key,tests=[],widths=sizes,complete=False)
    try:
        with TemporaryDirectory() as d:
            tmp=Path(d)
            dest=tmp/'Starts.html'
            dest.write_bytes(blob)
            for w in (390,1366):
                report['tests'].append(test(w,tmp,dest,out))
        report['complete']=True
    finally:(out/'Result.json').write_text(json.dumps(report,indent=1)+'\n',encoding='ascii')
    print(report['complete'],len(sizes),report['tests'][0]['dates'])
