'use strict'
const id=x=>document.getElementById(x)
const d=JSON.parse(id('records').textContent)
const list=d.results, totals=d.sets, starts=totals.detail
const clock=k=>{const minutes=(k-19)*20+300;return String(Math.floor(minutes/60)).padStart(2,'0')+':'+String(minutes%60).padStart(2,'0')}
const num=x=>{
 if(x===null||x===undefined)return null
 const [a,b=1]=String(x).split('/')
 const v=Number(a)/Number(b)
 if(!Number.isFinite(v))throw Error('invalid amount')
 return v
}
const money=x=>num(x).toLocaleString('en-US',{maximumFractionDigits:14})
const fmt=(x,suffix='%')=>x==null?'Unavailable':(num(x)>0?'+':num(x)<0?'−':'')+(num(x)!==0&&Math.abs(num(x))<.0005?'<0.0005':Math.abs(num(x)).toFixed(3))+suffix
const style=x=>num(x)>0?'gain':num(x)<0?'loss':''
const el=(tag,t='',cl='')=>{const v=document.createElement(tag);v.textContent=t;v.className=cl;return v}
const short=['15–18 min','55–58 min','235–238 min']
const teams={majors:'Majors',networks:'Networks',scaling:'Scaling',defi:'DeFi',ai:'AI',infrastructure:'Infrastructure',gaming:'Gaming',payments:'Payments',memes:'Meme coins'}
const prices=x=>x.map(num)
const plural=(a,b)=>a+' '+b+(a===1?'':'s')
const stamped=val=>val==null?'Missing':new Date((Number(val)+7200)*1000).toISOString().slice(11,19)
let current=list[0],use=new Set(),selected=starts.find(v=>v.state==='matched')?.start??19
function displayRow(k){
 selected=k
 const s=starts.find(a=>a.start===k),lines=d.picks.filter(r=>r.start===k)
 id('choose').value=String(k)
 id('schedule').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.idx)===k)))
 id('title').textContent=clock(k)+' · '+plural(lines.length,'leader')
 id('status').textContent=use.has(k)?'In the average':s.state==='matched'?'Outside this comparison':s.state==='invalid'?'Invalid team report':s.state==='empty'?'No qualifying coin':'Missing price'
 const box=id('detail');box.replaceChildren()
 if(!lines.length)box.append(el('p',s.invalid_teams?'One or more teams lacked a valid report. No leaders were recorded.':'No team had a passing pick here. This start has no price comparison.'))
 for(const l of lines){
   const card=el('article',null,'ticket'),meta=el('div')
   const limit=l.minimum==null?'Minimum unknown':'Minimum '+money(l.minimum)+' '+l.quote
   const ticker=el('strong',l.base+' / '+l.quote,'name')
   meta.append(ticker,el('span',teams[l.team]+' · '+l.yes+'/12'),el('small','Ask '+money(l.ask)+' at '+stamped(l.time)),el('small',limit))
   card.append(meta)
   const row=l.returns[String(current.allowance_bps)]
   for(const [i,v]of l.egress.entries()){
      const part=el('div')
      part.append(el('span',short[i]),el('strong',row[i]==null?'Missing':fmt(row[i]),style(row[i])),
        el('small',v.bid==null?'No matching price':'Bid '+money(v.bid)+' at '+stamped(v.time)))
      card.append(part)
   }
   box.append(card)
 }
 id('coverage').textContent=plural(s.complete,'leader')+' with all three bids · '+s.empty_teams+' empty teams · '+s.invalid_teams+' invalid team reports. Only complete starts enter the averages.'
}
function render(){
 current=list.find(r=>r.allowance_bps===+id('fee').value)
 const mode=id('window').value,g=current[mode],n=g.starts
 use=new Set(starts.filter(s=>s.state==='matched').filter(s=>mode==='disjoint'?[19,31,43].includes(s.start):mode==='without'?s.start!==current.most_favorable:true).map(s=>s.start))
 const basket=d.picks.filter(r=>use.has(r.start))
 if(use.size!==n)throw Error('wrong starts')
 const same=basket.map(r=>prices(r.returns[String(current.allowance_bps)]))
 const values=prices([g.early,g.hour,g.long])
 const max=Math.max(.001,...values.map(x=>Math.abs(x||0)))
 let lead='There are no matched starts under this selection.'
 if(n){
  const relative=num(g.change)>0?'finished ahead of':num(g.change)<0?'finished behind':'matched'
  const cash=values[2]>0?'finished above cash.':values[2]<0?'finished below cash.':'broke even.'
  lead='The four-hour result '+relative+' the earliest exit on average. After the selected deduction, the longer hold '+cash
 }
 id('intro').textContent=lead
 id('delta').textContent=n?fmt(g.change,' pp')+' · Late minus early':'No comparison'
 id('graphs').replaceChildren()
 for(const [j,x]of values.entries()){
   const block=el('div',null,'horizon'),info=el('div'),bar=el('div',null,'ruler')
   info.append(el('b',short[j]),el('span',n?g.positive_starts[j]+' of '+n+' starts positive':'No priced starts'))
   if(n){
     const fill=el('b','',style(x)),wide=48*Math.abs(x)/max
     fill.style.left=(x<0?50-wide:50)+'%';fill.style.width=wide+'%';bar.append(fill)
   }
   bar.setAttribute('aria-hidden','true');block.append(info,bar,el('strong',n?fmt(x):'—',style(x)))
   id('graphs').append(block)
 }
 const gap=totals.starts.unpriced||0,fail=totals.starts.invalid||0,voids=totals.starts.empty||0
 id('note').textContent='The center line is cash. The bars share one scale in this view. Changes are in percentage points. Across all 31 starts, '+voids+' had no leader, '+fail+' had invalid team data and '+gap+' more lacked a later price.'
 id('used').textContent=n+' / '+(mode==='disjoint'?3:31)
 id('use').textContent=mode==='without'&&current.most_favorable?'Without '+clock(current.most_favorable)+' · '+plural(basket.length,'pick'):plural(basket.length,'pick')+' in this comparison'
 id('bounce').textContent=same.length?same.filter(([x,,z])=>x<0&&z>0).length+' / '+same.length:'—'
 id('fade').textContent=same.length?same.filter(([x,,z])=>x>0&&z<0).length+' / '+same.length:'—'
 id('fits').textContent=totals.leaders?(totals.minima.possible||0)+' / '+totals.leaders:'—'
 id('gate').textContent='All original picks · '+(totals.minima.unknown||0)+' unknown'
 id('schedule').replaceChildren()
 for(const x of starts){
   const t=x.start, r=current.by_start[t]
   const delta=r?num(r[2])-num(r[0]):null
   const symbol=r?(delta>0?'+':delta<0?'−':'='):x.state==='empty'?'·':'?'
   const b=el('button',symbol,(use.has(t)?'':'omitted ')+style(delta))
   const desc=clock(t)+' · '+(r?fmt(delta,' pp'):x.state)
   b.type='button';b.title=desc;b.setAttribute('aria-label',desc);b.dataset.idx=String(t)
   b.onclick=()=>displayRow(t)
   id('schedule').append(b)
 }
 id('hint').textContent='Each button compares the longer hold with the early sale at one start. Dashed buttons stay outside the selected average. You can still inspect them.'
 displayRow(selected)
}
for(const x of starts){
 const op=el('option',clock(x.start)+' · '+x.start)
 op.value=String(x.start)
 id('choose').append(op)
}
id('choose').onchange=()=>displayRow(Number(id('choose').value))
id('fee').onchange=render
id('window').onchange=render
render()
