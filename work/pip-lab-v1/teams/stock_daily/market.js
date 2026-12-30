const $=id=>document.getElementById(id)
const all=evidence.securities
const spy=all.find(s=>s.symbol==='SPY')
const others=all.filter(s=>s!==spy)
const sectors=all.filter(s=>s.tag==='sector')
const legend={all:'All',index:'Index funds',company:'Companies',sector:'Sectors',other:'Other funds'}
const choices=[21,63,252]
const groups=Object.keys(legend).filter(k=>k==='all'||all.some(s=>s.tag===k))
let days=63,group='all',cost='standard'
const show=(id,content)=>{$(id).textContent=content}
const number=new Intl.NumberFormat('en-US',{minimumFractionDigits:2,maximumFractionDigits:2})
const months=new Intl.DateTimeFormat('en-US',{year:'numeric',month:'short',timeZone:'UTC'})
const month=t=>months.format(new Date(t+'-01T00:00:00Z'))
const digits=x=>number.format(Math.abs(Number(x)))
const sign=x=>Math.abs(x)<0.005?'':x<0?'−':'+'
const pct=x=>x===null?'—':sign(x)+digits(x)+'%'
const gap=x=>x===null?'—':sign(x)+digits(x)+' pp'
const cash=(x,signed=false)=>x===null?'—':(signed?sign(x):x<0?'−':'')+'$'+digits(x)
const mood=x=>x===null||Math.abs(x)<0.005?'':x<0?'neg':'pos'
const ratio=(a,n)=>a+' / '+n
const aDay=s=>s.mom[choices.indexOf(days)]
const at=s=>aDay(s)===null?null:Number(aDay(s))
const list=s=>group==='all'||s.tag===group
function el(tag,cl,copy){
 const o=document.createElement(tag)
 if(cl)o.className=cl
 if(copy!==undefined)o.textContent=copy
 return o
}
function buttonState(id,key,value){
 for(const b of $(id).querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset[key]===String(value)))
}
function fill(target,data,unit){
 const q=data.filter(s=>at(s)!==null)
 const passed=q.filter(unit).length
 show(target,ratio(passed,q.length))
 const meter=$(target==='positive'?'up-meter':'beat-meter')
 meter.style.width=(q.length?100*passed/q.length:0)+'%'
}
function aggregate(){
 const value=at(spy)
 show('spy-return',pct(value))
 $('spy-return').className='large '+mood(value)
 show('spy-period','Adjusted change over '+days+' trading sessions')
 show('sector-period',days+' sessions')
 fill('positive',others,s=>at(s)>0)
 fill('beats',value===null?[]:others,s=>at(s)>value)
 const tiles=$('tiles')
 tiles.replaceChildren()
 for(const sec of sectors){
    const cell=el('div','tile '+mood(at(sec)))
    cell.append(el('span','',sec.name),el('strong','',pct(at(sec))))
    tiles.append(cell)
 }
 if(!sectors.length)tiles.append(el('p','small','No sector prices were available.'))
 show('sector-above',ratio(evidence.market.sectors_above_200,evidence.market.required_sectors))
 const flags={matched:'Condition met',cash:'Cash condition',withheld:'Check incomplete'}
 show('matched',flags[evidence.market.status])
 $('matched').className=evidence.market.status
 show('reason',evidence.market.reasons.join('. ')+'. Daily observation only.')
}
function table(){
 const horizon=at(spy)
 const chosen=all.filter(list).sort((x,y)=>{
    if(x===spy||y===spy)return Number(y===spy)-Number(x===spy)
    return (at(y)??-Infinity)-(at(x)??-Infinity)||x.symbol.localeCompare(y.symbol)
 })
 buttonState('horizons','days',days)
 buttonState('groups','group',group)
 show('list-count',chosen.length+' of '+all.length+' listings')
 show('horizon-label',days+' sessions')
 const maximum=Math.max(.001,...all.map(s=>Math.abs(at(s)??0)))
 const table=$('instruments')
 table.replaceChildren()
 for(const s of chosen){
    const tr=el('tr',s===spy?'benchmark':'')
    tr.dataset.ticker=s.symbol
    tr.dataset.group=s.tag
    const left=el('th')
    left.scope='row'
    left.append(el('strong','ticker',s.symbol),el('span','name',s.name))
    const val=at(s)
    const delta=val===null||horizon===null?null:val-horizon
    const bar=el('span','bar')
    bar.setAttribute('aria-hidden','true')
    const arm=el('i',val<0?'down':'')
    arm.style.width=(49*Math.abs(val??0)/maximum)+'%'
    bar.append(arm)
    const price=el('td','move')
    price.append(bar,el('span','return '+mood(val),pct(val)))
    const g=el('td','gap',gap(delta))
    g.dataset.label='vs SPY'
    const trend=el('td','trend')
    trend.dataset.label='200-day mean'
    trend.append(el('span',s.above===true?'up':'',s.above===null?'Unknown':s.above?'Above':'At or below'))
    const draw=el('td','draw',pct(s.draw))
    draw.dataset.label='From high'
    tr.append(left,price,g,trend,draw)
    table.append(tr)
 }
 show('announce',days+' trading sessions. '+chosen.length+' '+legend[group].toLowerCase()+' listings shown.')
}
function results(){
 buttonState('costs','cost',cost)
 const fees={low:'$0.35 and 0.01%',standard:'$1 and 0.05%',stress:'$1 and 0.20%'}
 const names={breadth:'Trend + sectors',trend:'Trend only',passive:'Hold SPY',cash:'Hold cash'}
 const data=evidence.cases[cost]
 const p=data.breadth
 const body=$('cases')
 body.replaceChildren()
 let span=evidence.months?evidence.months+' complete months · '+month(evidence.range[0])+' to '+month(evidence.range[1])+'.':'No complete holding months.'
 if(evidence.pending)span+=' The partial final month is excluded.'
 show('span',span)
 show('cost',fees[cost]+' of trade value per purchase or sale. The goal is an average of $4,000 a month after costs.')
 for(const [strategy,name] of Object.entries(names)){
    const q=data[strategy]
    const row=el('tr',strategy==='breadth'?'benchmark':'')
    row.dataset.strategy=strategy
    const label=el('th','',name)
    label.scope='row'
    row.append(label)
    if(!q){
      const td=el('td','unknown','Comparison withheld')
      td.colSpan=5
      row.append(td)
    }else{
      const props=[
        ['avg','Avg. per month',cash(q.avg,true)],
        ['target','Months ≥ $4k',q.target],
        ['sales','Sales',q.sales],
        ['loss','Worst decline',pct(-q.loss)],
        ['end','Final value',cash(q.end)]
      ]
      for(const [field,title,val] of props){
        const td=el('td',field,val)
        td.dataset.label=title
        row.append(td)
      }
    }
    body.append(row)
 }
 if(!p||!data.trend||!data.passive){
    show('outcome','Complete comparisons were unavailable.')
    show('extra','The original rule requires all nine sector funds and a full history.')
    return
 }
 const vs=Number(p.avg)-Number(data.passive.avg)
 const vsTrend=Number(p.avg)-Number(data.trend.avg)
 const action=vsTrend<0?'reduced the monthly average by ':vsTrend>0?'raised the monthly average by ':'changed the monthly average by '
 show('outcome','Adding sectors '+action+cash(Math.abs(vsTrend))+'. The rule averaged '+cash(Math.abs(vs))+(vs<0?' less':vs>0?' more':' in difference')+' per month than holding SPY.')
 let text='Trend + sectors had '+p.bad+' losing months.'
 if(p.year!==null)text+=' First year '+cash(p.year,true)+'.'
 if(p.next!==null)text+=' Later average '+cash(p.next,true)+' per month.'
 if(data.omit_best)text+=' Skipping its best month in hindsight left '+cash(data.omit_best.avg,true)+' a month.'
 if(p.years)text+=' It gained $48,000 or more in '+p.hits+' of '+p.years+' overlapping years.'
 show('extra',text)
}
for(const k of groups){
 const b=el('button','',legend[k])
 b.dataset.group=k
 $('groups').append(b)
}
for(const root of ['horizons','groups','costs']){
 $(root).addEventListener('click',ev=>{
  const b=ev.target.closest('button')
  if(!b)return
  if(root==='costs'){cost=b.dataset.cost;results();return}
  if(root==='horizons'){days=Number(b.dataset.days);aggregate()}
  if(root==='groups')group=b.dataset.group
  table()
 })
}
show('source-label',evidence.sessions.toLocaleString('en-US')+' US trading sessions from '+evidence.start+' to '+evidence.date+'. Saved history, with no live price updates.')
aggregate()
table()
results()
