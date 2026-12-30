"""All 201 choices on the historical Apple sensitivity plot. Local reports, offline profiles."""
from argparse import ArgumentParser
from base64 import b64decode
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from time import sleep
import json
import re

HERE=Path(__file__).resolve().parent
api=run_path(str(HERE.parent/'history_controls.py'))
execute,ready,settle,navigate,step=(api[k] for k in ('execute','ready','settle','navigate','step'))
HISTORY=HERE.parents[2]/'operator/paper/history/Result.json'
SOURCE_HASH='a49a8a2b5425717b829bd73afc4bc848f4b0c70797106689d2b3347a0ff1c32d'
ORIGINAL='8b9da8da58643f6d162b6acae304ec1a4f2ed6d1a7c5a5c6e4b119e9ee17d34d'

def money(x):
    """Round to a thousandth of a cent with integer arithmetic."""
    scaled=abs(x)*100000
    n=(2*scaled.numerator+scaled.denominator)//(2*scaled.denominator)
    sign='+' if x>0 else '−' if x<0 else ''
    return f'{sign}{n//1000}.{n%1000:03}¢'

def match_money(actual,value):
    if actual==money(value):return True
    if 0<abs(value)<F(1,100000):
        sign='+' if value>0 else '−'
        return actual.replace(' ','') in (sign+'<0.001¢','<'+sign+'0.001¢')
    return False

def dollars(rows,tenth):
    # $1 buys 1/ask shares. Each side is charged on its own gross amount.
    f=F(tenth,100000)
    return [(F(bid)/F(ask)-1)-f*(1+F(bid)/F(ask)) for day,ask,bid in rows]

def references():
    raw=HISTORY.read_bytes()
    assert sha256(raw).hexdigest()==SOURCE_HASH
    history=json.loads(raw)
    assert history['orders']==0 and history['research_only'] is True and history['feed']=='SIP historical'
    assert history['symbol']=='AAPL' and len(history['pairs'])==history['observations']==20
    rows=[[p['day'],p['entry']['ask'],p['exit']['bid']] for p in history['pairs']]
    assert [v[0] for v in rows]==sorted({v[0]for v in rows})
    assert all(p['state']=='pair' and 0<=p[k]['age_ns']<10**9 for p in history['pairs'] for k in ('entry','exit'))
    for case in history['comparisons']:
        x=dollars(rows,case['rate']*10)
        assert case['positive']==sum(v>0 for v in x)
        assert case['best_day']==rows[x.index(max(x))][0]
        for label,val in [('full_net',sum(x)),('excluding_best',sum(x)-max(x))]:
            assert abs(val-F(case[label]))<=F(1,20000000000)
        assert all(abs(v-F(case['net_by_day'][r[0]]))<=F(1,20000000000)for v,r in zip(x,rows,strict=True))
    assert [v['rate']for v in history['comparisons']]==[0,5,20]
    return rows

# Each point reports the actual SVG coordinates and table text, including native attributes.
READ="""const fields=()=>{const e=$('friction'),r=$('friction-plot'),marks=Array.from(r.querySelectorAll('rect'));
    const rules=Array.from($('history-rows').rows,tr=>Array.from(tr.cells,c=>c.textContent));
    return {bp:e.value,label:$('fee-label').textContent,aria:e.getAttribute('aria-valuetext'),
      positive:$('positive').textContent,sum:$('combined').textContent,cut:$('cut').textContent,
      rows:rules,rects:marks.map(m=>[m.querySelector('title')?.textContent,m.getAttribute('fill'),
           ...['x','y','width','height'].map(k=>+m.getAttribute(k))]),
      dimensions:[r.clientWidth,r.clientHeight,innerWidth,document.documentElement.scrollWidth]};
};"""

def current(b):
    return execute(b,READ+"return fields()")

def geometry(rows,values):
    peak=max(abs(v)for tick in [0,200]for v in dollars(rows,tick))
    return [(float(57*abs(v)/peak),v>0)for v in values]

def verify_state(rows,view,tick=None):
    unit=F(view['bp'])*10
    assert unit.denominator==1 and 0<=unit<=200 and (tick is None or unit==tick)
    tick=int(unit)
    x=dollars(rows,tick)
    label=f'{tick/1000:.3f}%'
    assert view['label']==label and view['aria']==label+' each side',(tick,view['aria'])
    assert view['positive']==f'{sum(v>0 for v in x)} / 20'
    assert match_money(view['sum'],sum(x)) and match_money(view['cut'],sum(x)-max(x))
    w,h,viewport,total=view['dimensions']
    assert w>0 and h>0 and viewport==total
    assert len(view['rows'])==len(view['rects'])==20
    tiny=[]
    for i,((day,ask,bid),value,tr,rect,(length,positive)) in enumerate(zip(
           rows,x,view['rows'],view['rects'],geometry(rows,x),strict=True)):
        assert tr[0]==day and F(tr[1].removeprefix('$'))==F(ask) and F(tr[2].removeprefix('$'))==F(bid)
        assert match_money(tr[3],value),(tick,i,tr[3],money(value))
        title,fill,bx,by,bw,bh=rect
        assert title==day+' · '+tr[3],(tick,i,title,tr)
        assert fill==('#75e6bd' if value>=0 else '#ff9d99')
        assert bw==20 and bx==i*30+5 and 0<=by<=124 and by+bh<=124
        assert abs(length-bh)<1e-6 and abs((62-length if positive else 62)-by)<1e-6,(tick,i,length,bh)
        if value!=0 and tr[3] in ('+0.000¢','−0.000¢'):tiny.append([label,day,tr[3]])
    result={k:view[k]for k in ('bp','label','positive','sum','cut')}
    result['best_day']=rows[x.index(max(x))][0]
    result['render_sha256']=sha256(json.dumps(view,sort_keys=True).encode()).hexdigest()
    return result,tiny

def grab(b,out,log,width,name,selector):
    b.evaluate('document.querySelector('+json.dumps(selector)+").scrollIntoView({block:'start',behavior:'instant'})")
    settle(b)
    y=b.evaluate('scrollY')
    raw=b64decode(b.call('Page.captureScreenshot',format='png',captureBeyondViewport=True,
        clip=dict(x=0,y=y,width=width,height=1350 if width==390 else 990,scale=1))['data'])
    file=f'{name}-{width}.png'
    (out/file).write_bytes(raw)
    log['captures'][file]=sha256(raw).hexdigest()

def run_browser(b,url,home,data,out,width):
    rows=references()
    assert data['apple']==rows
    log={'width':width,'captures':{},'failures':[],'cases':[],'tiny':[],'history':[],'keyboard':[]}
    target=url+'#prices'
    b.call('Page.navigate',url=target)
    ready(b,target)
    limits=execute(b,"return ['min','max','step','value'].map(k=>$('friction').getAttribute(k))")
    assert limits==['0','20','0.1','5'],limits
    info=execute(b,"return $('friction').closest('article').innerText")
    assert 'separate $1' in info and '15 minutes' in info and '80¢' in info
    assert 'without the best' in info.casefold() and '19 remaining' in info
    log['reference_display']=verify_state(rows,current(b),50)[0]
    steps=(('Home',36,0),('ArrowRight',39,1),('End',35,200),('ArrowLeft',37,199))
    execute(b,"$('friction').focus()")
    for key,code,tick in steps:
        b.key(key,code)
        settle(b)
        log['keyboard'].append(verify_state(rows,current(b),tick)[0])
    execute(b,"$('friction').closest('article').querySelector('summary').focus()")
    b.key('Enter',13)
    settle(b)
    assert execute(b,"return $('history-rows').getClientRects().length>0")
    for start in range(0,201,10):
        end=min(201,start+10)
        states=execute(b,READ+f"""const list=[];for(let i={start};i<{end};i++){{
           set('friction',i/10,'input');list.push(fields())
        }}return list;""")
        for tick,view in enumerate(states,start):
            item,tiny=verify_state(rows,view,tick)
            log['cases'].append(item)
            log['tiny'].extend(tiny)
    assert len(log['cases'])==201
    for tick in (0,50,200):
        execute(b,"set('friction',"+str(tick/10)+",'input')")
        settle(b)
        verify_state(rows,current(b),tick)
        grab(b,out,log,width,'cost-'+str(tick//10)+'bp','.fee-test')
    grab(b,out,log,width,'daily','.fee-test details')
    execute(b,"$('friction').closest('article').querySelector('summary').click()")
    for tick in (0,32,33,50,200):
        execute(b,"set('friction',"+str(tick/10)+",'input')")
        settle(b)
        initial=verify_state(rows,current(b),tick)[0]
        navigate(b,home,True)
        step(b,-1,target)
        after=verify_state(rows,current(b))[0]
        step(b,1,home)
        step(b,-1,target)
        again=verify_state(rows,current(b))[0]
        api['API']['reload_document'](b,target)
        reloaded=verify_state(rows,current(b))[0]
        log['history'].append(dict(before=initial,back=after,again=again,reload=reloaded))
    navigate(b,url+'#news',True)
    news=b.evaluate("document.querySelector('#news').innerText")
    assert '17:38 UTC, the entry check' in news
    navigate(b,url+'#teams',True)
    jobs=len(data['jobs'])
    assert execute(b,"return $('paired').textContent")==f'{jobs} / {jobs} matched'
    navigate(b,url+'#overview',True)
    assert execute(b,"return $('workers').innerText")==f'{jobs} matched'
    navigate(b,home,True)
    b.call('Emulation.setScriptExecutionDisabled',value=True)
    b.call('Page.navigate',url=url)
    for _ in range(100):
        if b.evaluate("document.readyState==='complete'&&document.querySelector('noscript')!==null&&location.href==="+repr(url)):break
        sleep(.03)
    else:raise AssertionError('Static report did not load')
    fallback=execute(b,"return [$('workers').innerText,document.querySelector('noscript')?.innerText]")
    assert fallback[0]==f'{jobs} matched' and 'JavaScript' in fallback[1],fallback
    log['fallback']=fallback
    raw=b64decode(b.call('Page.captureScreenshot',format='png')['data'])
    file=f'no-js-{width}.png'
    (out/file).write_bytes(raw)
    log['captures'][file]=sha256(raw).hexdigest()
    return log

def main():
    parser=ArgumentParser()
    parser.add_argument('--source',type=Path,default=HERE/'Pulse.html')
    parser.add_argument('--expected',help='Optional SHA-256 or unique prefix to bind an explicit revision')
    args=parser.parse_args()
    if str(args.source).startswith(('//','\\\\')) or '://' in str(args.source):raise ValueError('Local files only')
    source=(args.source/'Pulse.html' if args.source.is_dir() else args.source).resolve(strict=True)
    assert source.name=='Pulse.html'
    raw=source.read_bytes()
    sha=sha256(raw).hexdigest()
    if source==HERE/'Pulse.html':assert sha==ORIGINAL
    if args.expected:
        assert re.fullmatch('[a-f0-9]{8,64}',args.expected.lower()) and sha.startswith(args.expected.lower()),sha
    assert b'IEX snapshot' in raw and b'Earlier public tests' in raw and b'whole milliseconds' in raw
    receipt=api['run'](source,run_browser,'friction')
    assert receipt['hashes']['Pulse.html']==sha
    assert receipt['status']=='passed'

if __name__=='__main__':
    main()
