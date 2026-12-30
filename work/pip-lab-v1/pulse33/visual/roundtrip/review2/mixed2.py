"""Check route changes across more than one altered form, plus the static headline."""
from pathlib import Path
from runpy import run_path
from base64 import b64decode
from hashlib import sha256

HERE=Path(__file__).resolve().parent
details=run_path(str(HERE/'details2.py'))
api=details['api']
execute,read,valid,go,settle,back=(api[k]for k in ('execute','read','valid','navigate','settle','step'))
def check(b,url,home,data,out,width):
    report={'width':width,'captures':{},'visits':[],'failures':[]}
    def record(name):
        section=execute(b,"return document.querySelector('nav a[aria-current=page]').hash")
        assert section=='#'+name
        part={'overview':'chart','news':'nw','prices':'tw'}[name]
        values=read(b,part)
        if not valid(data,part,values):report['failures'].append([name,len(report['visits'])])
        report['visits'].append({'section':name,'values':values})
    start=url+'#overview'
    b.call('Page.navigate',url=start)
    api['ready'](b,start)
    execute(b,"set('start','2024-01');set('rule','Pair');set('fees','Ticket');set('month','15','input')")
    record('overview')
    go(b,url+'#news',True)
    execute(b,"set('nw-find','TSEM','input');set('nw-filter','Check dates')")
    record('news')
    go(b,url+'#prices',True)
    execute(b,"set('tw-find','台積電','input');set('tw-filter','leaders')")
    record('prices')
    go(b,start,True)
    execute(b,"pick('size','40000');set('fees','stress');set('rule','equal');set('month',126,'input')")
    record('overview')
    go(b,url+'#news',True)
    execute(b,"set('nw-filter','all');set('nw-find','Apple','input');$('nw-next').click()")
    record('news')
    go(b,home,True)
    for delta,names in [(-1,['news','overview','prices','news','overview']),(1,['news','prices','overview','news'])]:
        for name in names:
            back(b,delta,url+'#'+name)
            record(name)
    back(b,1,home)
    b.call('Emulation.setScriptExecutionDisabled',value=True)
    b.call('Page.navigate',url=url)
    from time import sleep
    for _ in range(100):
        if b.evaluate("document.readyState==='complete'&&document.querySelector('noscript')!==null&&location.href==="+repr(url)):break
        sleep(.03)
    else:raise AssertionError('Static page did not load')
    assert b.evaluate('navigator.onLine===false')
    b.check()
    visible=execute(b,"return [$('workers').innerText,document.querySelector('noscript')?.innerText]")
    assert visible[0]=='8 matched' and len(data['jobs'])==9 and 'JavaScript' in visible[1],visible
    report['fallback']={'visible':visible[0],'packet':9,'warning':'Outdated count before JavaScript initialization'}
    file=f'fallback-{width}.png'
    raw=b64decode(b.call('Page.captureScreenshot',format='png')['data'])
    (out/file).write_bytes(raw)
    report['captures'][file]=sha256(raw).hexdigest()
    return report

if __name__=='__main__':
    assert sha256(details['PAGE'].read_bytes()).hexdigest()==details['DIGEST']
    raise SystemExit(int(api['run'](details['PAGE'],check,'mixed')['status']!='passed'))
