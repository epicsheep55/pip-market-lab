"""Can an offline keyboard user reach Pulse even before the report scripts run?"""
from pathlib import Path
from tempfile import TemporaryDirectory
from runpy import run_path
from time import sleep
import json

HERE=Path(__file__).resolve().parent
tools=run_path(str(HERE/'browser_checks.py'))


def ready(b,uri):
    for _ in range(150):
        try:
            if b.evaluate("document.readyState==='complete'&&location.href==="+json.dumps(uri)):return
        except RuntimeError as e:
            if 'context' not in str(e).lower() and 'navigat' not in str(e).lower():raise
        sleep(.04)
    raise AssertionError('Document did not open')


def run():
    pages=tools['load']('wrap.py')['pages']()
    offline=tools['load']('browser.py')['offline']
    results=[]
    with TemporaryDirectory(dir=HERE,prefix='keyboard-') as folder:
        root=Path(folder)
        destination=root/'Pulse.html'
        destination.write_bytes(tools['FIXTURE'])
        for name,raw in pages.items():(root/name).write_bytes(raw)
        for enabled in (True,False):
            with offline() as b:
                b.allowed={x.as_uri() for x in root.glob('*.html')}
                b.call('Network.setBlockedURLs',urls=['http:*','https:*','ftp:*','ws:*','wss:*'])
                b.call('Emulation.setScriptExecutionDisabled',value=not enabled)
                for width in (320,1366):
                    b.viewport(width)
                    for name in pages:
                        address=(root/name).as_uri()
                        b.call('Page.navigate',url=address)
                        ready(b,address)
                        for n in range(1,16):
                            b.key('Tab',9)
                            if b.evaluate("document.activeElement.matches('a.pulse-link')"):break
                        else:raise AssertionError(('Unreachable by Tab',name,enabled,width))
                        metrics=b.evaluate("""(()=>{
                            const a=document.activeElement,r=a.getBoundingClientRect(),s=getComputedStyle(a);
                            return [a.href,s.outlineStyle,s.outlineWidth,r.top>=0&&r.bottom<=innerHeight&&
                              a.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2))];
                        })()""")
                        assert metrics==[destination.as_uri(),'solid','3px',True],(name,enabled,width,metrics[1:])
                        tree=b.call('Accessibility.getFullAXTree')['nodes']
                        links=[x for x in tree if x.get('role',{}).get('value')=='link' and x.get('name',{}).get('value')=='Prices & simulations']
                        assert len(links)==1,name
                        b.key('Enter',13)
                        ready(b,destination.as_uri())
                        results.append(dict(page=name,tab_presses=n,scripts=enabled,width=width))
                b.check()
    receipt=dict(sha256={n:tools['digest'](v) for n,v in pages.items()},destination='fixture',
                 visible_focus=True,tests=results)
    (HERE/'Keyboard.json').write_bytes((json.dumps(receipt,indent=2)+'\n').encode())
    print('Verified',len(results),'ordinary Tab and Enter journeys.')


if __name__=='__main__':
    assert __debug__
    run()
