"""Package the already recorded observations for reading or replay. Never fetch data."""
from verify_shared import *
import sys,base64,random
sys.path.insert(0,str(ROOT.parent/'attribution'))
from report_balances import write,checksums,pack
OUT=ROOT.parents[3]/'outputs/Pip-Leap/Shared'
UI=ROOT.parents[2]/'pip-marks/dashboard/web'

def render(z,test=False):
    css= safe(ROOT.parent/'weekly'/'reader.css').decode()+'\n'+safe(ROOT/'shared.css').decode()
    css=css.replace('__FONT__',base64.b64encode(safe(UI/'manrope.woff2')).decode())
    links='<a href="Timeline.csv">Timeline ↓</a><a href="Totals.csv">All cases ↓</a><a href="Plan.md">Study</a><a href="Guide.md">Guide</a><a href="Shared-kit.zip">Replay files ↓</a>'
    html=safe(ROOT/'shared.html').decode()
    for key,val in [('CSS',css),('JS',safe(ROOT/'shared.js').decode()),('DATA',dump(z).decode().replace('<','\\u003c')),
           ('STATUS','Synthetic test'if test else 'Public alerts · no orders'),('LINKS',''if test else links),
           ('FOOT','Examples only'if test else 'Dec 27–28, 2026 · No cash moved')]:
        mark='__'+key+'__'
        need(html.count(mark)==1,key)
        html=html.replace(mark,val)
    need(not any(x in html for x in ('https:','http:','fetch(','WebSocket','XMLHttpRequest')),'external')
    return html.encode()

def materials(inputs):
    z=evidence(inputs)
    out=export(z)
    for k in ('Plan.md','Protocol.json','Arithmetic.json','Guide.md'):out[k]=safe(ROOT/k)
    kit=dict(out)
    for k in ('pot.py','test_pot.py','recount_pot.py','verify_shared.py'):kit[k]=safe(ROOT/k)
    for k,blob in inputs.items():kit[f'snapshot-{k}.json']=blob
    kit['Checksums.txt']=checksums(kit)
    out['Manrope-license.txt']=safe(UI/'manrope-LICENSE.txt')
    out['Shared.html']=render(z)
    out['Shared-kit.zip']=pack(kit)
    out['SHA256SUMS.txt']=checksums(out)
    return out,z
def build(which,mode):
    p=prove(True)
    need(which in ('a','b')and mode in ('stage','publish','verify'),'mode')
    name='First'if which=='a'else 'Both'
    inputs={k:safe(ROOT/f'snapshot-{k}.json')for k in ('a'if which=='a'else 'ab')}
    out,z=materials(inputs)
    write(ROOT/name,out,'preview'if mode=='stage'else 'verify')
    if mode!='stage':
        need(OUT==OUT.resolve(),'directory')
        if mode=='publish':OUT.mkdir(exist_ok=True)
        write(OUT/name,out,mode)
    print(name,mode,digest(out['Summary.json']),z['verified_events'],z['warnings'])
    for x in z['cases']:
        if x['period']==('first'if which=='a'else 'combined') and x['bps']==20:
            print(x['minimum'],x['floor'],x['flags'],x['opened'],x['settled'],x['net'],x['remove_best'])

def fixtures():
    from test_pot import alert,data
    gen=random.Random(3200018)
    def choices():
        return [alert(1200*j,team,gen.choice((10,11,12)),gen.choice((5,1,.7,.01,None)),
                   gen.choice((97,99,100,103)),100)for team in TEAMS for j in range(18)]
    r=choices()
    cases=[data([],True),data(r),data(r,True),data([alert(0,bid=None),alert(10800,'ai',votes=12)]),
           data([alert(0,votes=12,minimum=.001,bid=90),alert(1200,'defi',votes=12,minimum=.8196,bid=10),
           *[alert(2500,team,votes=12,minimum=.001,bid=100)for team in TEAMS]])]
    for j,c in enumerate(cases):
        inputs={k:dump(v)for k,v in c.items()}
        z=evidence(inputs)
        write(ROOT/('fixture'+str(j)),{'Shared.html':render(z,True),'Summary.json':dump(z)},'fixture')
        print(j,z['verified_events'])

if __name__=='__main__':
    if sys.argv[1:]==['test']:fixtures()
    else:build(*sys.argv[1:])
