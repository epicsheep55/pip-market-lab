"""Browser inspection of local pages only, with an isolated empty profile."""
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from base64 import b64decode
import json,time,hashlib
H=Path(__file__).resolve().parent
Browser=run_path(str(H.parents[2]/'relay128/visual/screen.py'))['LocalBrowser']
def opens(p,checks):
    with TemporaryDirectory(dir=H,prefix='no-network-',ignore_cleanup_errors=True) as tm:
        b=Browser(str(Path(tm)/'profile'))
        try:
            cid=b.call('Target.createTarget',url='about:blank')['targetId']
            b.session=b.call('Target.attachToTarget',targetId=cid,flatten=True)['sessionId']
            for k in ('Network','Runtime','Page','Accessibility'):b.call(k+'.enable')
            b.call("Network.emulateNetworkConditions",offline=True,latency=0,downloadThroughput=0,uploadThroughput=0)
            b.call('Page.navigate',url=p.as_uri())
            for n in range(150):
                if b.evaluate("document.readyState==='complete' && location.href.startsWith('file:')"):break
                time.sleep(.04)
            checked=checks(b)
            urls={r['request']['url']for r in b.events["Network.requestWillBeSent"]}
            assert urls=={p.as_uri()} and not b.events["Runtime.exceptionThrown"],(urls,len(b.events["Runtime.exceptionThrown"]))
            return checked
        finally:b.close()
def main(b):
    report=[]
    for width in [320,360,390,412,568,740,785,790,791,815,860,900,1024,1280,1440,1920]:
        b.call('Emulation.setDeviceMetricsOverride',width=width,height=860,deviceScaleFactor=1,mobile=width<=790)
        def check(condition):
            x=b.evaluate(condition)
            assert x,(width,condition)
        check("""document.documentElement.scrollWidth===innerWidth&&document.querySelectorAll('tbody tr').length===18&&document.querySelector('#count').textContent.includes('9,815')""")
        check("""Array.from(document.querySelectorAll('input,button,a,td')).every(e=>e.getBoundingClientRect().left>=-.1&&e.getBoundingClientRect().right<=innerWidth+.1&&e.scrollWidth<=e.clientWidth+1)""")
        for name,n in [('US','1,615'),('IL','129'),('dispute','205'),('both','2,063')]:
            check("(()=>{document.querySelector('[data-scope="+name+"]').click();return document.getElementById('count').textContent.startsWith('"+n+" ')})()")
        if width in (390,1280):
            png=b64decode(b.call("Page.captureScreenshot",format="png")["data"])
            (H/('View'+str(width)+'.png')).write_bytes(png)
        check("""(()=>{const c=s=>document.getElementById(s);c('next').click();if(!c('page').textContent.startsWith('Page 2 '))return false;c('back').click();c('clear').click();c('q').value='NO_MATCH_@Z1288';c('q').dispatchEvent(new Event('input'));if(c('empty').hidden||c('rows').children.length)return false;c('clear').click();c('country').value='IL';c('country').dispatchEvent(new Event('change'));if(!c('count').textContent.startsWith('129 '))return false;c('clear').click();return c('rows').children.length===18})()""")
        report.append(width)
    return dict(widths=report,roles=['US','IL','country','conflict','joint','empty','reset','paging'],external=0)
if __name__=='__main__':
    p=H/'Holdings.html'
    result=opens(p,main)
    result['sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
    (H/'Layout.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print('PASS',result)
