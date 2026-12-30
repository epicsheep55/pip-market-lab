'use strict'
// Executed in the isolated browser, with no external or page-global dependencies.
function layout(options={}) {
 const issues=[],observations=[],edge=1.001,root=document.documentElement
 let textCount=0,controlCount=0,blockCount=0
 const width=root.clientWidth
 const style=new WeakMap(),rect=new WeakMap()
 function css(n){if(!style.has(n))style.set(n,getComputedStyle(n));return style.get(n)}
 function bounds(n){if(!rect.has(n))rect.set(n,n.getBoundingClientRect());return rect.get(n)}
 const label=n=>[n.tagName,n.id&&'#'+n.id,n.classList.length&&'.'+[...n.classList].slice(0,3).join('.'),n.dataset.ticker].filter(Boolean).join('')
 const flag=(why,n)=>{const issue=why+' '+label(n);if(!issues.includes(issue))issues.push(issue)}
 const shown=n=>{const box=bounds(n);return box.width>0&&box.height>0&&css(n).visibility==='visible'&&css(n).display!=='none'}
 const concealed=n=>{for(let a=n;a;a=a.parentElement)if(css(a).opacity==='0'||css(a).display==='none'||css(a).visibility==='hidden')return true;return false}
 if(root.scrollWidth>width+1||document.body.scrollWidth>width+1)flag('horizontal overflow',root)
 const seen=new Set()
 for(const node of document.querySelectorAll('[id]')){
  if(seen.has(node.id))flag('duplicate id',node)
  seen.add(node.id)
 }
 const hiddenTitle=n=>{
  const h=n.closest('thead')
  return h&&h.querySelector('th[scope="col"]')&&h.offsetWidth===1&&h.offsetHeight===1&&
      css(h).position==='absolute'&&css(h).clipPath==='inset(50%)'&&css(h).overflow==='hidden'
 }
 const excluded=n=>hiddenTitle(n)||n.closest('script,style,svg,noscript,template,.sr-only,.sr,.visually-hidden,[hidden]')||
          (n.closest('#skip')&&document.activeElement!==n.closest('#skip'))
 for(const el of document.body.querySelectorAll('*')){
  if(excluded(el)||!shown(el))continue
  const box=bounds(el),s=css(el)
  if(el.matches('button,summary,a[href],[tabindex="0"],input,select')){
   controlCount++
   if(concealed(el))flag('invisible control',el)
   if(box.width+edge<24||box.height+edge<24){
    if(el.tagName==='A'&&s.display==='inline')observations.push('inline anchor')
    else flag('small control',el)
   }
   if(box.left < -edge || box.right > width + edge)flag('control outside page',el)
   if(!el.getAttribute('aria-label')&&!el.getAttribute('aria-labelledby')&&!el.innerText.trim())flag('empty control',el)
  }
  if(el.matches('header,footer,main,nav,h1,h2,h3,h4,section,article,aside,table,td,th,button,time,output,p,dt,dd,summary')){
   blockCount++
   if(box.left < -edge || box.right > width + edge)flag('block outside page',el)
   if(el.clientWidth>0&&el.scrollWidth>el.clientWidth+1&&s.overflowX!=='visible')flag('overflowing block',el)
   if(el.clientHeight>0&&el.scrollHeight>el.clientHeight+1&&s.overflowY!=='visible')flag('overflowing block height',el)
  }
  for(const c of el.childNodes){
   if(c.nodeType!==Node.TEXT_NODE||!c.textContent.trim())continue
   const range=new Range()
   const a=c.textContent.search(/\S/),b=c.textContent.trimEnd().length
   range.setStart(c,a);range.setEnd(c,b)
   for(const r of range.getClientRects()){
    if(!r.width||!r.height)continue
    textCount++
    if(r.left < -edge || r.right > width+edge)flag('text outside page',el)
    if(concealed(el))flag('invisible text',el)
    for(let n=el;n&&n!==document.body;n=n.parentElement){
     const s=css(n)
     if(s.overflowX==='visible'&&s.overflowY==='visible'&&!n.matches('td,th,button'))continue
     const parent=bounds(n)
     if((s.overflowX!=='visible'||n.matches('td,th,button'))&&(parent.left-r.left>edge||r.right-parent.right>edge))flag('width clips text inside '+label(n),el)
     if(s.overflowY!=='visible'&&(parent.top-r.top>edge||r.bottom-parent.bottom>edge))flag('height clips text inside '+label(n),el)
    }
   }
  }
 }
 const essentials = options.fixture? ['h1']:['h1','#as-of','main','#spy-return','#beats','#positive','#sector-above','#matched']
 for(const sel of essentials){
  const node=document.querySelector(sel)
  if(!node)issues.push('missing '+sel)
  else if(!shown(node)||concealed(node)||!node.innerText.trim())flag('unreadable '+sel,node)
 }
 if(!options.fixture){
  const labels={gap:'vs SPY',trend:'200-day mean',draw:'From high',avg:'Avg. per month',target:'Months ≥ $4k',sales:'Sales',loss:'Worst decline',end:'Final value'}
  for(const table of document.querySelectorAll('table')){
   const head=table.querySelector('thead')
   if(!head||!hiddenTitle(head))continue
   if(width>800)issues.push('hidden desktop headings')
   for(const td of table.querySelectorAll('tbody td')){
    if(td.classList.contains('move')){
      if(!shown(td.querySelector('.return')))issues.push('missing mobile return')
      continue
    }
    const expected=labels[td.classList[0]],pseudo=getComputedStyle(td,'::before')
    if(!expected||td.dataset.label!==expected||pseudo.display==='none'||pseudo.content!=='"'+expected+'"'||
        pseudo.visibility!=='visible'||pseudo.opacity==='0')flag('mobile label absent',td)
   }
  }
  const title=document.querySelector('h1'),date=document.getElementById('as-of')
  if(title&&bounds(title).top>=innerHeight)flag('headline below first screen',title)
  if(date&&bounds(date).top>=innerHeight)flag('date below first screen',date)
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT)
  let prominent=false
  while(walker.nextNode()){
   const c=walker.currentNode,el=c.parentElement
   if(excluded(el)||!/\bhistorical\b/i.test(c.textContent)||!shown(el)||concealed(el))continue
   if(bounds(el).top < innerHeight)prominent=true
  }
  if(!prominent)issues.push('historical scope missing above fold')
  if(document.querySelector('form,iframe,object,embed,script[src],audio,video,canvas,textarea,[contenteditable]'))issues.push('unexpected component')
 }
 return {width,height:innerHeight,scrollWidth:root.scrollWidth,scrollHeight:root.scrollHeight,textCount,controlCount,blockCount,issues,observations:[...new Set(observations)]}
}

function controls() {
 return Array.from(document.querySelectorAll('a[href],button,summary,[tabindex="0"]'))
   .filter(e=>e.getClientRects().length&&!e.disabled&&getComputedStyle(e).visibility==='visible')
   .map(e=>({
    tag:e.tagName,id:e.id,text:e.textContent.trim(),href:e.getAttribute('href'),
    days:e.dataset.days,group:e.dataset.group,cost:e.dataset.cost,pressed:e.getAttribute('aria-pressed')
   }))
}

function focus() {
 const e=document.activeElement,r=e.getBoundingClientRect(),cs=getComputedStyle(e)
 return {tag:e.tagName,id:e.id,href:e.getAttribute('href'),days:e.dataset.days,group:e.dataset.group,cost:e.dataset.cost,
   ring:(cs.outlineStyle!=='none'&&parseFloat(cs.outlineWidth)>0)||cs.boxShadow!=='none',
   hitscreen: r.bottom>0&&r.top<innerHeight&&r.left>=-1&&r.right<=innerWidth+1}
}

module.exports={layout,controls,focus}
