'use strict'
const get=id=>document.getElementById(id)
const d=JSON.parse(get('data').textContent)
const numeric=x=>{
 if(x===null||x===undefined)throw Error('missing number')
 const [a,b='1']=String(x).split('/')
 const n=Number(a)/Number(b)
 if(!Number.isFinite(n))throw Error('bad number')
 return n
}
const pct=x=>100*numeric(x)/d.limit+'%'
const usd=(x,p=4)=>'$'+numeric(x).toLocaleString('en-US',{minimumFractionDigits:p,maximumFractionDigits:p})
const sol=x=>x==null?'No mark':usd(x,2)
const money=x=>usd(numeric(x)/1000000,6)
const cents=x=>{const n=numeric(x)/10000;return Math.abs(n)>0&&Math.abs(n)<0.0001?'<0.0001¢':Math.abs(n).toFixed(4)+'¢'}
const signed=x=>(numeric(x)>0?'+':numeric(x)<0?'−':'')+cents(x)
const group=(parent,val)=>[...get(parent).querySelectorAll('button')].forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.key===String(val))))
const create=(tag,txt,cl='')=>{let n=document.createElement(tag);if(txt!=null)n.textContent=txt;n.className=cl;return n}
const choices={existing:'Assume both accounts already exist.',target:'Assume one new account ties up 0.00076735 SOL.',two:'Assume two new accounts tie up 0.001521825 SOL.'}
const reasons={'no opening mark':'SOL price unavailable at entry','no closing mark':'SOL price unavailable at exit','below minimum':'The entry would be below 42¢',time:'No matched reading 17 minutes later',purchase:'Purchase could not be verified',sale:'Sale could not be verified'}
let selected='two', index=0
function paint(){
 const s=d.coverage[selected],r=s.direct,h=s.bridge
 const priced=r.priced+h.priced, count=r.scheduled+h.scheduled
 group('choices',selected)
 get('assumption').textContent=choices[selected]+' The example also allows 0.00005 SOL in fees each way.'
 get('fit').textContent=s.observed?s.fits+' / '+s.observed:'Unknown'
 get('complete').textContent=s.observed+' of '+s.planned+' opening prices available'
 get('cut').textContent=s.observed?s.cut:'Unknown'
 get('drop').textContent=s.observed?s.below+' below the 42¢ minimum':'No sizes determined'
 get('ups').textContent=priced?(r.favorable+h.favorable)+' / '+priced:'Unknown'
 get('covered').textContent=priced+' of '+count+' routes priced · '+(r.even+h.even)+' broke even'
 const [p,q='1']=d.fixed[selected].threshold.split('/')
 get('threshold').textContent=usd(Number(BigInt(p)*100000n/BigInt(q))/100000,5)
 get('timeline').replaceChildren()
 d.openings.forEach((v,j)=>{
  const a=v.accounts[selected]
  const label=!a?'Missing':a.within?'Fits':a.adjusted?'Smaller':'Too small'
  const title=v.local+', '+label+', '+sol(v.begin)
  const b=create('button')
  b.type='button';b.dataset.key=String(j)
  b.setAttribute('aria-label',title);b.title=title
  b.append(create('span',v.local,'dot '+(!a?'gap':a.within?'yes':a.adjusted?'cut':'low')),create('small',sol(v.begin)))
  b.onclick=()=>{index=j;select()}
  get('timeline').append(b)
 })
 select()
}
function select(){
 const v=d.openings[index],a=v.accounts[selected],size=a?.adjusted
 group('timeline',index)
 get('picked').textContent=v.local+' opening'
 get('mark').textContent=v.begin?'SOL at '+usd(v.begin):'No verified SOL price'
 get('take').textContent=!a?'No verified opening mark. The amount that would fit is unknown.':a.within?
  'The original order fits with '+cents(a.headroom)+' to spare.':size?
  'The original debit exceeded 82¢ by '+cents(a.headroom)+'. The example trims the purchase to '+money(size)+'.':
  'Even a 42¢ purchase would exceed the opening limit.'
 get('bills').hidden=!size
 get('stack').replaceChildren();get('labels').replaceChildren()
 if(size){
   const amounts=[['Purchase',size,'var(--mint)'],['First fee',a.open_fee,'var(--blue)'],['Set aside',a.reserve,'var(--gold)'],['Room left',Math.max(0,numeric(a.headroom)+d.original-size),'#637892']]
   for(const [title,val,color] of amounts){
     const band=create('b'),key=create('i'),label=create('div')
     band.style.background=key.style.background=color
     band.style.width=pct(val)
     label.append(key,create('span',title),create('strong',cents(val)))
     get('stack').append(band);get('labels').append(label)
   }
   get('floor').textContent='The opening cap alone would allow '+money(a.maximum)+' in USDC. Each example stays at or below the original '+money(d.original)+'. A sale needs a separate fee.'
 }
 get('review').textContent=v.local+' → '+v.close+' · 17-minute check'
 const rows=d.rows.filter(r=>r.case===selected&&r.index===v.index)
 const priced=rows.filter(r=>r.state==='complete')
 get('needed').textContent=priced.length?'Break-even sale · '+money(priced[0].outcome.break_even):'No matched proceeds'
 get('pricing').textContent=priced.length?'The change shown is the cash left after both network fees and any deposit still set aside. Each route sells exactly the amount it bought.':'The records do not support a complete sale comparison at this time.'
 get('routes').replaceChildren()
 for(const name of ['JUP','RAY','PYTH']){
    const article=create('article')
    article.append(create('h3',name))
    for (const style of ['direct','bridge']){
      const r=rows.find(r=>r.asset===name&&r.style===style)
      const item=create('div',null,'item'),top=create('div',null,'line')
      const out=r.outcome
      top.append(create('span',style==='direct'?'Direct':'Via SOL'))
      const mark=create('b',out?signed(out.after_deposit):'Unknown',!out?'':out.result==='favorable'?'gain':out.result==='even'?'':'loss')
      top.append(mark);item.append(top)
      const explain=out?'Sale '+money(out.sale)+' · '+signed(out.after_fees)+' before deposits':reasons[r.state]
      item.append(create('small',explain))
      if(!out&&r.detail)item.append(create('small',r.detail))
      article.append(item)
    }
    get('routes').append(article)
 }
 get('example').textContent='Closing SOL price · '+(v.end?usd(v.end):'Missing')+'. '+priced.length+' of 6 complete. A blank price cannot count as a win or a loss.'
}
for(const b of get('choices').querySelectorAll('button')){
 b.onclick=()=>{selected=b.dataset.key;paint()}
}
paint()
