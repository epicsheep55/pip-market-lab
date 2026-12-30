"""Separate consistency probe. Browser history can restore controls without firing input."""
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from time import sleep
import json
from base64 import b64decode
from hashlib import sha256

HERE=Path(__file__).resolve().parent
api=run_path(str(HERE/'verify.py'))
Browser,PATH,frame,visit,read,fit=[api[name] for name in ('Browser','PATH','frame','visit','read','fit')]
WIDTHS=(320,350,360,375,390,412,430,531,600,730,768,840,900,1024,1366,1920)


def back(b,key,w):
    history=b.call('Page.getNavigationHistory')
    dest=history['entries'][history['currentIndex']-1]
    assert dest['url']==PATH[key].as_uri()
    b.call('Page.navigateToHistoryEntry',entryId=dest['id'])
    frame(b,key,w)
    sleep(.35)


def probe(w):
    log={'route':[],'width':w,'restored':{}}
    with TemporaryDirectory(dir=HERE,prefix='history-') as folder:
        b=Browser(str(Path(folder)/'blank'))
        try:
            b.start()
            b.allowed={v.as_uri() for v in PATH.values()}
            b.viewport(w)
            b.call('Page.navigate',url=PATH['Stocks'].as_uri())
            frame(b,'Stocks',w)
            api['stock_checks'](b,w)
            visit(b,'Stocks','Holdings',w,True,log)
            api['holdings_checks'](b,w)
            visit(b,'Holdings','Participation',w,False,log)
            api['calculator_checks'](b,w)
            visit(b,'Participation','Stocks',w,True,log)
            for name,controls,count,base,initial,altered,target in [
                    ('Participation',['delay'],'#cash',['2'],'$58.80',['0'],'$63.70'),
                    ('Holdings',['q'],'#count',[''],'9,815 matching securities',['AEA000201011'],'1 matching securities'),
                    ('Stocks',['sales','sector'],'#total',['',''],'11,624',['under','Manufacturing'],'12')]:
                back(b,name,w)
                fields=b.evaluate(json.dumps(controls)+'.map(k=>document.getElementById(k).value)')
                actual=read(b,count)
                expected=initial if fields==base else target if fields==altered else 'Unexpected form combination'
                result={'controls':dict(zip(controls,fields)),'shown':actual,'expected':expected,'matched':actual==expected}
                b.evaluate("window.scrollTo({top:0,behavior:'instant'})")
                fname=f'History-{name}-{w}.png'
                encoded=b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,
                               clip=dict(x=0,y=0,width=w,height=1680 if w==390 else 1100,scale=1))['data']
                data=b64decode(encoded)
                (HERE/fname).write_bytes(data)
                result['screenshot']={fname:sha256(data).hexdigest()}
                # Re-run a normal input event to isolate a restoration issue from math/filter errors.
                control=controls[-1]
                event='change' if name=='Stocks' else 'input'
                api['change'](b,control,fields[-1],event)
                result['after_input']=read(b,count)
                assert result['after_input']==expected,result
                log['restored'][name]=result
                for width in WIDTHS:
                    b.viewport(width)
                    fit(b,width,name)
                b.viewport(w)
            b.check()
            assert not any(e['type'] in ('error','assert') for e in b.events['Runtime.consoleAPICalled'])
        finally:b.close()
    return log


def run():
    api['pinned']()
    results=[probe(w) for w in api['VIEWPORTS']]
    api['pinned']()
    changed=[(x['width'],name) for x in results for name,r in x['restored'].items() if not r['matched']]
    (HERE/'History.json').write_bytes((json.dumps(dict(hashes=api['HASH'],checks=results,
        layout_widths=WIDTHS,inconsistent=changed),indent=2)+'\n').encode('utf8'))
    print('Mismatched history controls and outputs',changed)
    for item in results:
        for key,r in item['restored'].items():
            print(item['width'],key,r['controls'],r['shown'],r['expected'],r['after_input'])
    return 1 if changed else 0


if __name__=='__main__':
    raise SystemExit(run())
