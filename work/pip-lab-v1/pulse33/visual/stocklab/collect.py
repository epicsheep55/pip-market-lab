"""Exercise the actual stock lab controls and capture all independently testable facts."""
from pathlib import Path
from runpy import run_path
import json
HERE=Path(__file__).resolve().parent
ui=run_path(str(HERE/'browsercheck.py'))
evaluate,click,settle,screen=(ui[k] for k in ('evaluate','click','settle','screen'))
WIDTHS=[320,340,360,375,379,380,381,390,412,450,480,540,600,640,705,739,740,741,768,820,840,919,920,921,950,1024,1100,1220,1366,1440,1600]
VIEW="""const q=x=>document.querySelector(x),text=id=>$(id).innerText,
 small=e=>e.getBoundingClientRect().width,
 titles=all('#graph circle title').map(x=>x.textContent);
 return {id:$('choice').value,name:text('name'),cost:q('input:checked').value,cost_text:text('case-label'),
  end:text('end'),net:text('change'),tone:$('change').className,note:text('about'),
  explain:text('explain'),facts:all('#facts .stat').map(el=>[el.querySelector('span').innerText,el.querySelector('b').innerText]),
  goal:text('goal'),range:text('range'),summary:text('excluding'),title:text('month-header'),
  graph:$('graph').getAttribute('aria-label'),titles,lines:all('#graph polyline').map(el=>[...el.points].map(p=>[p.x,p.y])),
  cash:parseFloat(q('#graph [x2="500"][x1="0"]').getAttribute('y1')),
  months:all('.month').map(el=>{const track=el.querySelector('.track'),bar=el.querySelector('i');
    return {month:el.querySelector('h3').innerText,change:el.querySelector('b').innerText,
       notes:[...el.querySelectorAll('p')].map(p=>p.innerText),track:small(track),bar:small(bar),
       offset:bar.getBoundingClientRect().left-track.getBoundingClientRect().left};}),
  rows:all('[data-case]').map(el=>{const btn=el.querySelector('button');return [el.dataset.case,
      btn.innerText,btn.getAttribute('aria-pressed'),el.classList.contains('active'),...[...el.querySelectorAll('.output')].map(s=>s.innerText)]})};"""
LAYOUT="""const visible=e=>e.getClientRects().length&&e.clientWidth>0;
const els=all('body,header,main,nav,footer,article,section,.row,.row>span,.compare,.pairs,.month,.stat,.stat b,.legend,.title,.line,.odds,.strip,.graph,select,label,button,summary,h1,h2,h3,details,p,.earn');
const clipped=els.filter(e=>visible(e)&&
 (e.scrollWidth>e.clientWidth+2||e.getBoundingClientRect().left< -1||e.getBoundingClientRect().right>innerWidth+1)).map(e=>e.id||e.className||e.innerText.slice(0,40));
const overlap=[];
for(const parent of all('.row,.earn,.controls,.grid,.pairs,.months,.odds,.title,.heading,.twin')){
 const c=[...parent.children].filter(e=>visible(e)&&getComputedStyle(e).position!=='absolute').map(e=>e.getBoundingClientRect());
 for(let i=0;i<c.length;i++)for(let j=0;j<i;j++)
 if(Math.min(c[i].right,c[j].right)-Math.max(c[i].left,c[j].left)>1&&Math.min(c[i].bottom,c[j].bottom)-Math.max(c[i].top,c[j].top)>1)overlap.push(parent.className);
}
return [innerWidth,document.documentElement.scrollWidth,clipped,overlap];"""
def layout(b,info,w,mode,widths):
    for px in widths:
        b.viewport(px)
        state=evaluate(b,LAYOUT)
        if state!=[px,px,[],[]]:info['issues'].append([mode,px,state])
    b.viewport(w)

def focused(b):
    return evaluate(b,"""const e=document.activeElement, a=e.type==='radio'?e.labels[0]:e;return [e.id||e.innerText.slice(0,26),getComputedStyle(a).outlineStyle,a.matches(':focus-visible')||e.matches(':focus-visible')];""")

def collect(b,out,w):
    log=ui['preview'](b,out,w)
    log.update(widths=WIDTHS,issues=[],states=[],events=[])
    ids=evaluate(b,"return [...$('choice').options].map(o=>o.value)")
    assert len(ids)==len(set(ids))==8 and ids[0]=='defensive'
    for i in range(5):
        b.key('Tab',9)
        log['events'].append(focused(b))
    assert log['events'][-1][0]=='choice',log['events']
    for fee in ('5','20'):
        if fee=='20':
            evaluate(b,"$('low').focus()")
            b.key('ArrowRight',39)
            log['events'].append(focused(b))
            assert evaluate(b,"return $('high').checked")
            evaluate(b,"$('choice').focus()")
            b.key('Home',36)
        for i,key in enumerate(ids):
            if i:b.key('ArrowDown',40)
            v=evaluate(b,VIEW)
            assert (v['id'],v['cost'])==(key,fee),(key,fee,v['id'],v['cost'])
            log['states'].append(v)
            layout(b,log,w,key+fee,WIDTHS if fee=='5' else [320,375,381,390,739,741,921,1024,1366,1600])
            if key=='fixed_ai' and fee=='20':screen(b,out,log,'higher','#compare')
    for i,key in enumerate(ids):
        click(b,f'[data-case="{key}"] button',keyboard=i%2==0)
        selected=evaluate(b,"return [$('choice').value,document.activeElement.id,$('high').checked,$('name').innerText]")
        assert selected[:3]==[key,'choice',True],selected
        assert selected[-1]==next(x['name']for x in log['states'] if x['id']==key)
    for k in ('low','high','low'):
        click(b,f'label[for="{k}"]')
        assert evaluate(b,"return $('"+k+"').checked")
    click(b,'summary',keyboard=True)
    assert evaluate(b,"return document.querySelector('details').open")
    log['details']=evaluate(b,"return document.querySelector('details').innerText")
    log['intraday']=evaluate(b,"""const strip=document.querySelector('.strip');
      return {text:$('intraday').innerText,
        odds:all('.odds div').map(d=>[d.querySelector('span').textContent,d.querySelector('b').innerText]),
        segments:all('.strip i').map(i=>[i.style.width,i.getBoundingClientRect().width]),
        full:strip.getBoundingClientRect().width,signal:document.querySelector('.signal').innerText};""")
    log['a11y']=evaluate(b,"""return {label:$('choice').labels[0].innerText,radios:all('input[type=radio]').map(e=>e.labels[0].innerText),
       radioName:$(document.querySelector('[role=radiogroup]').getAttribute('aria-labelledby')).innerText,
       alt:$('graph').getAttribute('role'),live:$('end').parentElement.getAttribute('role'),
       rows:all('[data-case] button').map(e=>e.innerText),links:all('a').filter(e=>e.getClientRects().length).map(a=>a.innerText)};""")
    screen(b,out,log,'method','details')
    layout(b,log,w,'expanded',WIDTHS)
    click(b,'a[href="#intraday"]',keyboard=True)
    assert evaluate(b,"return location.hash==='#intraday'&&$('intraday').getBoundingClientRect().top<innerHeight")
    return log

if __name__=='__main__':ui['main'](collect)
