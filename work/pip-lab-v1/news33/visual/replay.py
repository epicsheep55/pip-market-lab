"""Repeat restoration tests in local-only Chromium. Writes evidence in this folder only."""
from contextlib import contextmanager
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from hashlib import sha256
from base64 import b64decode
from time import sleep
import json

HERE=Path(__file__).resolve().parent
api=run_path(str(HERE/'checks.py'))
patch=run_path(str(HERE/'append.py'))
Browser,PATH,frame,visit,read,fit,change,activate=[api[k] for k in
        ('Browser','PATH','frame','visit','read','fit','change','activate')]
SOURCE=PATH.copy()
WIDTHS=(320,360,390,412,530,531,680,681,768,840,841,900,1024,1060,1061,1230,1231,1280,1366,1440,1920)
SCENARIOS={
 'Participation':(['delay'],'#cash',['2'],'$58.80',['0'],'$63.70'),
 'Holdings':(['q'],'#count',[''],'9,815 matching securities',['AEA000201011'],'1 matching securities'),
 'Stocks':(['sales','sector'],'#total',['',''],'11,624',['under','Manufacturing'],'12')}


def digest(raw):return sha256(raw).hexdigest()


@contextmanager
def isolated(w,folder):
    PATH.update({k:folder/v.name for k,v in SOURCE.items()})
    try:
        with TemporaryDirectory(dir=HERE,prefix='profile-') as local:
            b=Browser(str(Path(local)/'blank'))
            try:
                b.start()
                b.allowed={v.as_uri() for v in PATH.values()}
                b.viewport(w)
                yield b
                b.check()
                assert not any(e['type'] in ('error','assert') for e in b.events['Runtime.consoleAPICalled'])
                assert not b.events['Page.windowOpen']
            finally:b.close()
    finally:PATH.update(SOURCE)


def settle(b,key,w):
    frame(b,key,w)
    b.evaluate("new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))")
    fit(b,w,key)


def traverse(b,name,w,step):
    previous=b.evaluate("performance.timeOrigin")
    if step:
        history=b.call('Page.getNavigationHistory')
        dest=history['entries'][history['currentIndex']+step]
        assert dest['url']==PATH[name].as_uri()
        b.call('Page.navigateToHistoryEntry',entryId=dest['id'])
    else:
        b.call('Page.reload',ignoreCache=True)
        for _ in range(150):
            try:
                if b.evaluate("performance.timeOrigin")!=previous:break
            except RuntimeError as error:
                if 'context' not in str(error).lower():raise
            sleep(.04)
        else:raise AssertionError('reload did not complete')
    settle(b,name,w)


def compare(b,name):
    keys,label,base,initial,altered,target=SCENARIOS[name]
    state=b.evaluate(json.dumps(keys)+'.map(k=>document.getElementById(k).value)')
    assert state in (base,altered),(name,'Unexpected control combination')
    current=read(b,label)
    expected=initial if state==base else target
    return dict(shown=current,expected=expected,matched=current==expected,restored=state==altered)


def screenshot(b,name,w):
    b.evaluate("scrollTo({top:0,behavior:'instant'})")
    h=(1640 if name!='Participation' else 1370) if w==390 else 1090
    raw=b64decode(b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,
                                clip=dict(x=0,y=0,width=w,height=h,scale=1))['data'])
    fname=f'{name}-{w}.png'
    (HERE/fname).write_bytes(raw)
    return {fname:digest(raw)}


def exercise(w,folder,patched=True):
    evidence={'width':w,'route':[],'checks':{},'screenshots':{}}
    with isolated(w,folder) as b:
        b.call('Page.navigate',url=PATH['Stocks'].as_uri())
        settle(b,'Stocks',w)
        api['stock_checks'](b,w)
        visit(b,'Stocks','Holdings',w,True,evidence)
        settle(b,'Holdings',w)
        api['holdings_checks'](b,w)
        visit(b,'Holdings','Participation',w,False,evidence)
        settle(b,'Participation',w)
        api['calculator_checks'](b,w)
        visit(b,'Participation','Stocks',w,True,evidence)
        for name in ('Participation','Holdings','Stocks'):
            traverse(b,name,w,-1)
            result=compare(b,name)
            assert result['restored'] and result['matched']==patched,(name,w,result)
            evidence['checks']['back_'+name]=result
            if patched:
                evidence['screenshots'].update(screenshot(b,name,w))
                for width in WIDTHS:
                    b.viewport(width)
                    fit(b,width,name)
                b.viewport(w)
        if patched:
            for name in ('Holdings','Participation','Stocks'):
                traverse(b,name,w,1)
                result=compare(b,name)
                assert result['matched'],(name,w,result)
                evidence['checks']['forward_'+name]=result
            for name in ('Participation','Holdings','Stocks'):
                traverse(b,name,w,-1)
                traverse(b,name,w,0)
                result=compare(b,name)
                assert result['matched'],(name,w,result)
                evidence['checks']['reload_'+name]=result
        evidence['external_requests']=0
        evidence['console_errors']=0
    return evidence


def prepare(folder):
    copied={}
    for key,path in SOURCE.items():
        current=path.read_bytes().decode('utf8')
        result=patch['apply'](current)
        # Prove that reversing only the two additions reproduces the exact release bytes.
        inserted='<script>'+patch['script']()+'</script>\n'
        entry=patch['policy_hash'](patch['script']())+' '
        assert result.count(inserted)==result.count(entry)==1
        assert result.replace(inserted,'',1).replace(entry,'',1)==current
        path2=folder/path.name
        path2.write_bytes(result.encode('utf8'))
        copied[key]=digest(path2.read_bytes())
    return copied


def run():
    api['pinned']()
    api['source_totals']()
    with TemporaryDirectory(dir=HERE,prefix='local-pages-') as f:
        pages=prepare(Path(f))
        results=[exercise(w,Path(f)) for w in (390,1366)]
    api['pinned']()
    receipt=dict(release=api['HASH'],staged=pages,checks=results,widths=WIDTHS,
                 inline=patch['policy_hash'](patch['script']()),browser_options='Offline, blank temporary profile')
    (HERE/'Result.json').write_bytes((json.dumps(receipt,indent=2)+'\n').encode('utf8'))
    print('PASS. Two local widths, Back, Forward, reload, exact controls and outputs.')


if __name__=='__main__':
    assert __debug__
    run()
