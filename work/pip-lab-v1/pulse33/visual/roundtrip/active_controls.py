"""Exercise every selectable chart path and all result pages in an isolated local report."""
from pathlib import Path
from runpy import run_path
from argparse import ArgumentParser
from decimal import Decimal, ROUND_HALF_UP
from itertools import product
from hashlib import sha256
import json

HERE=Path(__file__).resolve().parent
api=run_path(str(HERE/'history_controls.py'))
execute,read,valid,expected,usd,navigate,settle,snap=(api[n] for n in
        ('execute','read','valid','expected','usd','navigate','settle','snap'))

def charts(b,data,log):
    details={}
    for size,starts,costs,rules in [
        ('8',('2020-01','2024-01'),('Base','Spread','Ticket'),('SPY','Pair','IWM','Cap')),
        ('40000',('sectors',),('standard','stress'),('strategy','equal','spy'))]:
        execute(b,'pick("size",'+json.dumps(size)+');')
        for start,fees,rule in product(starts,costs,rules):
            key='/'.join((start,fees,rule))
            end,net,points=expected(data,key)
            info=execute(b,'const [start,costs,rule]='+json.dumps([start,fees,rule])+""";
                if(start!=='sectors')set('start',start);
                set('fees',costs);set('rule',rule);
                const p=$('plot'),label=$('month'),values=[],faults=[];
                const axes=[...p.querySelectorAll('text')].map(el=>{const r=el.getBBox();
                    return [el.textContent,r.x,r.x+r.width,r.y,r.y+r.height]});
                for(let i=0;i<=+label.max;i++){
                    set('month',i,'input');
                    const hover=$('hover').textContent;
                    if(hover!==label.getAttribute('aria-valuetext'))faults.push(i);
                    values.push(hover);
                }
                return {amount:$('last').textContent,net:$('delta').textContent,legend:$('legend').textContent,
                  values,faults,axes,explain:$('chart-explain').textContent,
                  width:p.clientWidth,height:p.clientHeight,overflow:document.documentElement.scrollWidth-innerWidth,
                  series:[...p.querySelectorAll('path.series')].map(path=>path.getAttribute('d').match(/[ML]/g).length)};
            """)
            assert info['amount']==end and info['net']==net and end in info['legend'],key
            assert not info['faults'] and info['values']==points,(key,[(a,b)for a,b in zip(points,info['values'])if a!=b][:3])
            assert info['series']==[len(points)]*2 and info['overflow']==0,key
            if size=='8':assert '80¢' in info['explain'] and ('No purchase' in info['explain'])==(rule=='Cap')
            if any(x<-.5 or x2>info['width']+.5 or y<-.5 or y2>info['height']+.5 for _,x,x2,y,y2 in info['axes']):
                log['failures'].append('Clipped chart text '+key)
            details[key]={'ending':end,'net':net,'months':len(points)-1,
                  'first':points[0],'last':points[-1],'values_sha256':sha256('\n'.join(points).encode('utf8')).hexdigest()}
        execute(b,"$('month').focus();")
        for key_code,n,idx in [('Home',36,0),('ArrowRight',39,1),('End',35,-1)]:
            b.key(key_code,n)
            settle(b)
            state=read(b,'chart')
            assert valid(data,'chart',state) and state['hover']==points[idx],(key_code,state)
    log['models']=details
    log['months']=sum(item['months']for item in details.values())
    log['slider_keys']=6

def tables(b,data,part,log):
    cases={'tw':['all','leaders','common','fund','gap'],'nw':['all','Check dates','Update only','Over 7 days']}
    queries={'tw':['2330','台積電','inexistent#zqxx'],'nw':[' Tsem ','tower','Technology','inexistent#zqxx']}
    cols=execute(b,'return Array.from($("'+part+'-filter").options,o=>o.value)')
    assert set(cases[part])<=set(cols)
    results={}
    for f,q in [(o,'')for o in cases[part]]+[('all',q)for q in queries[part]]:
        controls='const p='+json.dumps(part)+';'
        execute(b,controls+'set(p+"-find",'+json.dumps(q)+',"input");set(p+"-filter",'+json.dumps(f)+');')
        states=execute(b,controls+"""
            const pages=[],steps=()=>Array.from($(p+'-body').rows,r=>r.cells[0].firstChild.textContent);
            for(let i=0;i<300;i++){
              pages.push({query:$(p+'-find').value,filter:$(p+'-filter').value,count:$(p+'-count').textContent,
                  labels:steps(),prev:$(p+'-prev').disabled,next:$(p+'-next').disabled});
              if($(p+'-next').disabled)break;
              $(p+'-next').click();
            }
            if(pages.length>1){$(p+'-prev').click();if($(p+'-count').textContent!==pages[pages.length-2].count)
              throw new Error('Previous not aligned')}
            return pages;
        """)
        assert states and states[-1]['next']
        for i,v in enumerate(states):
            assert valid(data,part,v),(part,f,q,i,v)
            assert v['prev']==(i==0) and v['next']==(i==len(states)-1)
            assert v['count'].replace(',','').startswith(str(1+10*i)+'–') or (i==0 and v['count'].startswith('0 of '))
        results[(f if not q else q)]={'pages':len(states),'first':states[0]['count'],'last':states[-1]['count']}
    execute(b,controls+"""set(p+'-find','','input');set(p+'-filter','all');$(p+'-next').focus();""")
    b.key('Enter',13)
    assert read(b,part)['count'].startswith('11–20')
    execute(b,controls+"$(p+'-prev').focus();")
    b.key('Enter',13)
    assert read(b,part)['count'].startswith('1–10')
    log[part]=results

def comparisons(b,data,log):
    cases=[]
    for index in (0,1):
        execute(b,"$('stress').querySelectorAll('button')["+str(index)+"].focus();")
        b.key('Enter',13)
        settle(b)
        displayed=execute(b,"""return Array.from($('comparison').querySelectorAll('article'),item=>({
          name:item.querySelector('h2').textContent,metrics:Array.from(item.querySelectorAll('strong'),el=>el.textContent),
          caption:item.querySelector('.caption').textContent,source:item.querySelector('a').id}))""")
        assert len(displayed)==len(data['cases'])
        for i,(panel,item) in enumerate(zip(displayed,data['cases'])):
            value,other,fees,avg,risk,method,*extra=item['values'][index]
            assert panel['name']==item['name'] and panel['source']=='source-'+str(i)
            risk='—' if risk is None else str(Decimal(str(risk)).quantize(Decimal('0.1'),rounding=ROUND_HALF_UP))+'%'
            metrics=panel['metrics']
            assert metrics[:2]==[usd(value),usd(other)] and metrics[3:]==[usd(avg,True),risk],(item['name'],metrics)
            assert usd(fees) in panel['caption'] and method in panel['caption']
            supplied=Decimal(metrics[2].replace('−','-').replace('$','').replace(',',''))
            calculated=Decimal(str(value))-Decimal(str(other))
            assert abs(supplied-calculated)<=Decimal('.015'),(metrics[2],calculated)
        cases.append(displayed)
    log['simulations']=cases

def check(b,url,home,data,out,width):
    log={'width':width,'failures':[],'captures':{},'tables':{}}
    b.call('Page.navigate',url=url+'#overview')
    api['ready'](b,url+'#overview')
    charts(b,data,log)
    log['captures'].update(snap(b,out,'sectors',width))
    navigate(b,url+'#prices',False)
    navigate(b,url+'#twse',True)
    assert abs(b.evaluate("document.querySelector('#twse').getBoundingClientRect().top"))<1
    tables(b,data,'tw',log)
    navigate(b,url+'#news',False)
    tables(b,data,'nw',log)
    navigate(b,url+'#simulations',True)
    comparisons(b,data,log)
    log['captures'].update(snap(b,out,'higher-costs',width))
    navigate(b,url+'#teams',False)
    assert execute(b,"return $('paired').textContent")==f"{len(data['jobs'])} / {len(data['jobs'])} matched"
    navigate(b,url+'#overview',True)
    assert valid(data,'chart',read(b,'chart'))
    return log

if __name__=='__main__':
    parser=ArgumentParser()
    parser.add_argument('--source',default=HERE/'eec861ee/Pulse.html')
    raise SystemExit(int(api['run'](parser.parse_args().source,check,'active-controls')['status']!='passed'))
